"""El centro de control: escucha MQTT, vigila el ducto, guarda el histórico y atiende el tablero."""
import asyncio
import json
import logging
import signal
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

import aiomqtt
import asyncpg
from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.requests import HTTPConnection
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter

from . import line, settings
from .monitor import STALE, Monitor, describe, flow_tag, pressure_tag
from .registers import Frame
from .storage import Storage

log = logging.getLogger(__name__)
WEB = Path(__file__).parent.parent / 'web'
TAGS = [pressure_tag(s) for s in line.STATIONS] + [flow_tag(s) for s in line.STATIONS if s.flow_meter]
STATIONS = {station.id: station for station in line.STATIONS}
READING = TypeAdapter(Frame)
MEMORY = 100_000  # lecturas que se guardan en memoria si no hay base: algo más de tres horas


def clock():
    return round(time.time() * 1000)


class Control:
    """Lo que el servidor sabe del ducto."""

    def __init__(self, storage):
        self.storage = storage
        self.monitor = Monitor()
        self.frames = {}
        self.truth = None
        self.unsaved = []
        self.mqtt = None
        self.last_round = 0
        self.message = None
        self.changed = asyncio.Event()

    def receive(self, topic, payload):
        if topic == settings.TRUTH:
            self.truth = json.loads(payload)
            return
        station = STATIONS[int(topic.rpartition('/')[2])]
        frame = READING.validate_json(payload)
        if frame.clock > clock() + STALE:
            raise ValueError('El reloj de la estación está adelantado')
        if frame.pressure is not None:
            self.unsaved.append((frame.clock, pressure_tag(station), frame.pressure))
        if station.flow_meter and frame.flow is not None:
            self.unsaved.append((frame.clock, flow_tag(station), frame.flow))
        if station.id not in self.frames or frame.clock >= self.frames[station.id].clock:
            self.frames[station.id] = frame

    def state(self):
        return {**self.monitor.snapshot(), 'truth': self.truth}

    async def listen(self):
        # Con una sesión fija, el bróker guarda lo que llega mientras el servidor se reinicia
        session = {'identifier': 'vmt-server', 'clean_session': False}
        while True:
            try:
                async with aiomqtt.Client(settings.MQTT_HOST, **session) as mqtt:
                    self.mqtt = mqtt
                    await mqtt.subscribe(f'{settings.TELEMETRY}/+', qos=1)
                    await mqtt.subscribe(settings.TRUTH)
                    async for message in mqtt.messages:
                        try:
                            self.receive(str(message.topic), message.payload)
                        except (KeyError, ValueError) as error:
                            log.warning('Mensaje ignorado en %s: %s', message.topic, error)
            except aiomqtt.MqttError as error:
                self.mqtt = None
                log.warning('Sin MQTT: %s', error)
                await asyncio.sleep(2)

    async def watch(self):
        """Una vuelta por segundo: revisa el ducto y avisa a los tableros."""
        while True:
            self.monitor.update(clock(), self.frames)
            self.last_round = self.monitor.now
            self.message = json.dumps(self.state())
            changed, self.changed = self.changed, asyncio.Event()
            changed.set()
            await asyncio.sleep(1)

    async def record(self):
        """Va aparte de la vigilancia, que no puede esperar a la base."""
        while True:
            await self.save()
            await asyncio.sleep(1)

    async def save(self):
        """Nada sale de la lista hasta que está en la base: si falla o se corta por la mitad, se repite."""
        journal = self.monitor.alarms.journal
        try:
            for pending, write in (self.unsaved, self.storage.save), (journal, self.storage.log_alarms):
                batch = pending[:]
                await write(batch)
                del pending[:len(batch)]
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as error:
            log.error('No se pudo guardar: %s', error)
            del self.unsaved[:-MEMORY]

    async def send_to(self, viewer):
        """Cada tablero tiene su tarea: uno lento se saltea estados, y no demora a los demás ni a la vigilancia."""
        while True:
            await self.changed.wait()
            await viewer.send_text(self.message)


@asynccontextmanager
async def lifespan(app):
    storage = await Storage.open(settings.DATABASE_URL, settings.KEEP_DAYS)
    app.state.control = control = Control(storage)
    tasks = [asyncio.create_task(job) for job in (control.listen(), control.watch(), control.record())]
    for task in tasks:
        task.add_done_callback(stop_if_failed)
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await control.save()  # lo que llegó en el último segundo
    await storage.pool.close()


def stop_if_failed(task):
    """Un centro de control que no vigila y no avisa es peor que uno caído: si algo falla, que lo reinicien."""
    if not task.cancelled() and task.exception():
        log.critical('Se cortó la vigilancia', exc_info=task.exception())
        signal.raise_signal(signal.SIGTERM)


def get_control(connection: HTTPConnection):
    return connection.app.state.control


Here = Annotated[Control, Depends(get_control)]
app = FastAPI(title='Telemetría de un ducto', lifespan=lifespan)


@app.get('/api/line')
def get_line():
    """La traza, las estaciones y los límites. No cambia nunca."""
    return describe()


@app.get('/api/state')
async def get_state(control: Here):
    return control.state()


@app.websocket('/api/live')
async def live(socket: WebSocket, control: Here):
    """El estado completo, cada segundo."""
    await socket.accept()
    sending = asyncio.create_task(control.send_to(socket))
    try:
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        sending.cancel()


@app.get('/api/trends/{tag}')
async def get_trend(control: Here, tag: Literal[tuple(TAGS)],
                    minutes: Annotated[int, Query(ge=1, le=60 * 24 * 31)] = 30,
                    points: Annotated[int, Query(ge=10, le=2000)] = 300):
    """Mínimo, promedio y máximo por intervalo."""
    until = datetime.now(UTC)
    return await control.storage.trend(tag, until - timedelta(minutes=minutes), until, points)


class Acknowledgement(BaseModel):
    who: str = Field(min_length=1, max_length=60)


@app.post('/api/alarms/{alarm}/ack', status_code=204)
async def acknowledge(control: Here, alarm: str, body: Acknowledgement):
    if not control.monitor.acknowledge(alarm, body.who):
        raise HTTPException(404, 'Esa alarma ya no está o ya la reconocieron')


@app.get('/api/alarms/log')
async def get_alarm_log(control: Here, limit: Annotated[int, Query(ge=1, le=1000)] = 100):
    return await control.storage.alarm_log(limit)


class Command(BaseModel):
    """Una orden para el campo simulado."""
    name: Literal['leak', 'repair', 'stop', 'run', 'valve', 'fault']
    km: float | None = Field(None, gt=0, lt=line.LENGTH_KM)
    millimeters: float | None = Field(None, gt=0, le=50)
    opening: float | None = Field(None, ge=0, le=1)
    station: int | None = None
    fault: Literal['frozen', 'broken', 'offline'] | None = None
    on: bool = True


@app.post('/api/field', status_code=202)
async def command_field(control: Here, command: Command):
    try:
        if control.mqtt is None:
            raise aiomqtt.MqttError('Sin conexión')
        await control.mqtt.publish(settings.COMMANDS, command.model_dump_json(exclude_none=True), qos=1)
    except aiomqtt.MqttError as error:
        raise HTTPException(503, 'No hay conexión con el campo') from error


@app.get('/health')
async def health(control: Here, response: Response):
    checks = {
        'watching': clock() - control.last_round < 10_000,
        'mqtt': control.mqtt is not None,
        'database': await control.storage.alive(),
    }
    response.status_code = 200 if all(checks.values()) else 503
    return checks


if WEB.is_dir():
    app.mount('/', StaticFiles(directory=WEB, html=True))
