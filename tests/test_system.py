"""El sistema entero andando: campo simulado, colector, bróker, servidor y base.

    docker compose up -d --build --wait
    SYSTEM_URL=http://localhost:8000 uv run pytest tests/test_system.py
"""
import asyncio
import json
import os
import subprocess
import time
from datetime import datetime
from itertools import pairwise

import httpx2
import pytest
import websockets

URL = os.environ.get('SYSTEM_URL')
CONTROL = os.environ.get('SYSTEM_CONTROL', 'docker compose {} {}')  # cómo se para y se arranca cada pieza
pytestmark = pytest.mark.skipif(not URL, reason='Falta SYSTEM_URL')


@pytest.fixture
def api():
    with httpx2.Client(base_url=URL, timeout=10) as client:
        yield client


def until(seconds, check):
    """Espera a que se cumpla y devuelve el resultado."""
    limit = time.time() + seconds
    while time.time() < limit:
        try:
            if result := check():
                return result
        except httpx2.TransportError:
            pass  # el servidor todavía no volvió
        time.sleep(0.5)
    pytest.fail(f'No pasó en {seconds} segundos')


def control(order, service):
    subprocess.run(CONTROL.format(order, service), shell=True, check=True)


def longest_silence(api):
    """Cuántos segundos seguidos sin lecturas de Cabecera hubo en el último minuto."""
    now = time.time() * 1000
    points = api.get('/api/trends/PT-101', params={'minutes': 1, 'points': 60}).json()
    return max(b - a for a, b in pairwise([now - 60_000, *(point[0] for point in points), now])) / 1000


def located(api):
    """La alarma de fuga, si ya tiene una ubicación precisa."""
    alarms = api.get('/api/state').json()['alarms']
    return next((alarm for alarm in alarms if alarm['id'] == 'LDS.leak' and (alarm['margin'] or 99) < 1), None)


def test_las_seis_estaciones_llegan_al_tablero(api):
    def everyone():
        state = api.get('/api/state').json()
        return state if all(station['quality'] == 'good' for station in state['stations']) else None

    state = until(60, everyone)
    assert state['truth']['time'] == pytest.approx(time.time() * 1000, abs=5000)
    assert api.get('/health').json() == {'watching': True, 'mqtt': True, 'database': True}


def test_encuentra_la_fuga_y_queda_en_el_registro(api):
    time.sleep(20)  # la estación necesita unos segundos de historia para notar un salto
    assert api.post('/api/field', json={'name': 'leak', 'km': 63.4, 'millimeters': 15}).status_code == 202

    leak = until(60, lambda: located(api))
    assert abs(leak['km'] - 63.4) < leak['margin']
    assert api.post('/api/alarms/LDS.leak/ack', json={'who': 'prueba'}).status_code == 204

    def logged():
        return [(entry['event'], entry['detail']) for entry in api.get('/api/alarms/log').json()
                if entry['alarm'] == 'LDS.leak'][:2] == [('acked', 'prueba'), ('raised', None)]

    until(10, logged)
    assert datetime.fromisoformat(api.get('/api/alarms/log').json()[0]['time']).tzinfo


def test_el_tablero_recibe_el_estado_cada_segundo():
    async def two():
        async with websockets.connect(URL.replace('http', 'ws', 1) + '/api/live') as socket:
            return [json.loads(await socket.recv())['now'] for _ in range(3)]

    first, second, third = asyncio.run(asyncio.wait_for(two(), 10))
    assert second - first == pytest.approx(1000, abs=300) and third - second == pytest.approx(1000, abs=300)


@pytest.mark.parametrize('piece', ['mqtt', 'server'])
def test_un_corte_no_pierde_lecturas_ni_la_fuga(api, piece):
    """Sin bróker, las lecturas las guarda el colector; sin servidor, el bróker."""
    until(90, lambda: longest_silence(api) < 3)
    control('stop', piece)
    time.sleep(20)
    control('start', piece)
    until(30, lambda: longest_silence(api) < 3)
    assert abs(until(30, lambda: located(api))['km'] - 63.4) < 1
