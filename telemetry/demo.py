"""La demo del navegador: el ducto y el centro de control juntos, sin red ni base de datos.

Corre en Pyodide, que es CPython compilado a WebAssembly. Usa los mismos módulos que el
servidor: lo único que cambia es que las lecturas no viajan por Modbus y MQTT.
"""
import json
from collections import deque

from . import line
from .field import Field
from .monitor import Monitor, describe, flow_tag, pressure_tag
from .registers import decode

SCAN = 1.0            # s entre lecturas
HISTORY = 3600        # lecturas que se guardan por instrumento


class Demo:
    def __init__(self, start, seed=None):
        self.field = Field(start, seed)
        self.monitor = Monitor()
        self.trends = {}
        self.elapsed = 0.0
        for _ in range(120):  # que arranque con dos minutos de historia
            self._scan()

    def _scan(self):
        self.field.advance(SCAN)
        frames = {number: words and decode(words) for number, words in self.field.read().items()}
        self.monitor.update(self.field.now, frames)
        self.monitor.alarms.journal.clear()  # acá no hay dónde guardarlo
        for station in line.STATIONS:
            frame = frames[station.id]
            if frame:
                self._record(pressure_tag(station), frame.pressure)
                self._record(flow_tag(station), frame.flow if station.flow_meter else None)

    def _record(self, tag, value):
        if value is not None:
            self.trends.setdefault(tag, deque(maxlen=HISTORY)).append((self.field.now, value))

    def advance(self, seconds):
        """Avanza de a una lectura entera. Lo que sobra queda para la próxima."""
        self.elapsed += seconds
        rows = []
        while self.elapsed >= SCAN:
            self.elapsed -= SCAN
            self._scan()
            rows.append(self.field.truth()['head'])
        return json.dumps({**self.monitor.snapshot(), 'truth': {**self.field.truth(), 'head': None}, 'rows': rows})

    def line(self):
        return json.dumps(describe())

    def trend(self, tag, minutes, points):
        """Igual que el histórico del servidor: mínimo, promedio y máximo por intervalo."""
        readings = [r for r in self.trends.get(tag, ()) if r[0] > self.field.now - minutes * 60_000]
        width = max(minutes * 60_000 / points, 1000)
        buckets = {}
        for time, value in readings:
            buckets.setdefault(time // width, []).append((time, value))
        return json.dumps([[group[0][0], min(v for _, v in group), sum(v for _, v in group) / len(group),
                            max(v for _, v in group)] for group in buckets.values()])

    def command(self, body):
        order = json.loads(body)
        if order['name'] == 'leak':
            self._settle()
        self.field.command(**order)

    def _settle(self):
        """Antes de mover la fuga, repara la anterior y deja pasar unos minutos para que la línea se acomode."""
        monitor, detector = self.monitor, self.monitor.detector
        if not (self.field.leak or detector.leak):
            return
        self.field.command('repair')
        for _ in range(20 * 60):
            busy = detector.leak or detector.waves.paused(monitor.now) or detector.balance.moving(monitor.now)
            if not busy or monitor.stopped or self.field.valve_target < 0.05:
                return
            self._scan()

    def acknowledge(self, alarm, who):
        return self.monitor.acknowledge(alarm, who)
