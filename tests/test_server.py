import asyncio
import json
from dataclasses import asdict

import asyncpg
import pytest
from fastapi.testclient import TestClient

from telemetry import settings
from telemetry.field import Field
from telemetry.registers import decode
from telemetry.server import Control, app, clock


class Shelf:
    """Un histórico en memoria, que se puede romper."""

    def __init__(self):
        self.readings, self.entries, self.broken = [], [], False

    async def save(self, readings):
        if self.broken:
            raise asyncpg.CannotConnectNowError('arrancando')
        self.readings += readings

    async def log_alarms(self, entries):
        self.entries += entries

    async def alive(self):
        return not self.broken

    async def trend(self, tag, since, until, points):
        return [[time, value, value, value] for time, name, value in self.readings if name == tag]

    async def alarm_log(self, limit):
        return self.entries[-limit:]


@pytest.fixture
def control():
    app.state.control = Control(Shelf())
    return app.state.control


@pytest.fixture
def client(control):
    return TestClient(app)


def report(control, station=1, **changes):
    """Una lectura, tal como la publica el colector."""
    field = Field(clock() - 1000, seed=1)
    field.advance(1)
    frame = decode(field.rtus[station].read(field.pipe, field.now))
    control.receive(f'{settings.TELEMETRY}/{station}', json.dumps({**asdict(frame), **changes}))


def test_lo_que_llega_por_mqtt_se_ve_en_el_tablero(control, client):
    for station in range(1, 7):
        report(control, station)
    control.monitor.update(clock(), control.frames)
    state = client.get('/api/state').json()
    assert [s['quality'] for s in state['stations']] == ['good'] * 6
    assert state['stations'][0]['flow'] == pytest.approx(600, abs=15)
    assert state['alarms'] == []


def test_una_lectura_atrasada_se_guarda_pero_no_tapa_a_la_nueva(control):
    now = clock()
    report(control, clock=now, pressure=60.0)
    report(control, clock=now - 5000, pressure=50.0)
    assert control.frames[1].pressure == 60
    assert [reading for reading in control.unsaved if reading[1] == 'PT-101'] == [
        (now, 'PT-101', 60.0), (now - 5000, 'PT-101', 50.0)]


@pytest.mark.parametrize('changes', [{'clock': 4_000_000_000_000}, {'clock': 'ayer'}, {'pressure': 'alta'}])
def test_una_lectura_sin_sentido_se_rechaza(control, changes):
    with pytest.raises(ValueError):
        report(control, **changes)
    assert control.frames == {} and control.unsaved == []


async def test_sin_base_no_se_pierden_lecturas(control):
    control.storage.broken = True
    report(control)
    await control.save()
    report(control)
    assert control.storage.readings == []
    control.storage.broken = False
    await control.save()
    assert len(control.storage.readings) == 4 and control.unsaved == []


async def test_un_corte_a_mitad_de_guardar_no_pierde_nada(control):
    report(control)
    save, control.storage.save = control.storage.save, lambda readings: asyncio.Event().wait()
    task = asyncio.create_task(control.save())
    await asyncio.sleep(0)
    task.cancel()
    control.storage.save = save
    await control.save()
    assert [tag for _, tag, _ in control.storage.readings] == ['PT-101', 'FT-101']


async def test_un_tablero_trabado_no_frena_la_vigilancia(control):
    received = []

    class Healthy:
        async def send_text(self, message):
            received.append(message)

    class Stuck:
        async def send_text(self, message):
            await asyncio.Event().wait()

    jobs = control.send_to(Stuck()), control.send_to(Healthy()), control.watch()
    tasks = [asyncio.create_task(job) for job in jobs]
    await asyncio.sleep(2.2)
    for task in tasks:
        task.cancel()
    assert len(received) == 3


def test_reconocer_una_alarma(control, client):
    for second in range(8):
        control.monitor.update(clock() + second * 1000, {})
    assert [alarm['id'] for alarm in client.get('/api/state').json()['alarms']] == ['COL.link']
    assert client.post('/api/alarms/COL.link/ack', json={'who': 'Franco'}).status_code == 204
    assert client.get('/api/state').json()['alarms'][0]['state'] == 'acked'
    assert client.post('/api/alarms/COL.link/ack', json={'who': 'Franco'}).status_code == 404
    assert client.post('/api/alarms/COL.link/ack', json={'who': ''}).status_code == 422


@pytest.mark.parametrize(('body', 'status'), [
    ({'name': 'leak', 'km': 63.4, 'millimeters': 15}, 503),  # bien escrita, pero no hay a quién mandársela
    ({'name': 'leak', 'km': 500, 'millimeters': 15}, 422),
    ({'name': 'explotar'}, 422),
])
def test_ordenes_al_campo(client, body, status):
    assert client.post('/api/field', json=body).status_code == status


def test_tendencias(control, client):
    control.storage.readings = [(clock(), 'PT-101', 60.0)]
    assert client.get('/api/trends/PT-101').json()[0][1:] == [60, 60, 60]
    assert client.get('/api/trends/PT-999').status_code == 422
    assert client.get('/api/trends/PT-101?minutes=0').status_code == 422


def test_salud(control, client):
    control.last_round, control.mqtt = clock(), object()
    assert client.get('/health').status_code == 200
    control.storage.broken = True
    reply = client.get('/health')
    assert (reply.status_code, reply.json()) == (503, {'watching': True, 'mqtt': True, 'database': False})
    control.last_round -= 60_000
    assert not client.get('/health').json()['watching']


def test_la_linea_y_la_pagina(client):
    line = client.get('/api/line').json()
    assert (line['length'], len(line['stations'])) == (120, 6)
    assert 'Ducto Norte' in client.get('/').text
