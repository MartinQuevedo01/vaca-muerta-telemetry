"""El histórico, contra un PostgreSQL de verdad. Necesita TEST_DATABASE_URL."""
import os
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from telemetry.storage import Storage

URL = os.environ.get('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not URL, reason='Falta TEST_DATABASE_URL')
NOW = datetime.now(UTC).replace(microsecond=0)


@pytest.fixture
async def storage():
    connection = await asyncpg.connect(URL)
    await connection.execute('DROP TABLE IF EXISTS readings, alarm_log CASCADE')
    await connection.close()
    storage = await Storage.open(URL, keep_days=30)
    yield storage
    await storage.pool.close()


def ms(moment):
    return round(moment.timestamp() * 1000)


async def partitions(storage):
    rows = await storage.pool.fetch("SELECT inhrelid::regclass::text AS n FROM pg_inherits "
                                    "WHERE inhparent = 'readings'::regclass ORDER BY 1")
    return [row['n'] for row in rows]


async def test_un_mensaje_repetido_no_duplica_la_lectura(storage):
    for _ in range(2):  # MQTT con QoS 1 puede entregar dos veces
        await storage.save([(ms(NOW), 'PT-101', 60.4), (ms(NOW), 'PT-201', 47.0)])
    assert await storage.pool.fetchval('SELECT count(*) FROM readings') == 2


async def test_la_tendencia_agrupa_sin_perder_el_pico(storage):
    readings = [(ms(NOW - timedelta(seconds=s)), 'PT-101', 60.0) for s in range(1, 600)]
    readings[300] = (readings[300][0], 'PT-101', 75.0)
    await storage.save(readings)
    points = await storage.trend('PT-101', NOW - timedelta(minutes=10), NOW, 10)
    assert len(points) == 10
    assert max(high for *_, high in points) == 75
    assert all(low == 60 for _, low, _, _ in points)
    assert await storage.trend('PT-201', NOW - timedelta(minutes=10), NOW, 10) == []


async def test_una_particion_por_dia_y_las_viejas_se_borran(storage):
    yesterday, last_month = NOW - timedelta(days=1), NOW - timedelta(days=29)
    await storage.save([(ms(last_month), 'PT-101', 1.0), (ms(yesterday), 'PT-101', 2.0)])
    assert await partitions(storage) == [f'readings_{day:%Y%m%d}' for day in (last_month, yesterday)]
    storage.keep_days = 7
    await storage.save([(ms(NOW), 'PT-101', 3.0)])
    assert await partitions(storage) == [f'readings_{day:%Y%m%d}' for day in (yesterday, NOW)]


async def test_un_reloj_mal_no_frena_a_las_demas(storage):
    await storage.save([(0, 'PT-101', 1.0), (2 ** 63, 'PT-201', 2.0), (ms(NOW), 'PT-301', 3.0)])
    assert await storage.pool.fetchval('SELECT array_agg(tag) FROM readings') == ['PT-301']


async def test_sabe_si_la_base_contesta(storage):
    assert await storage.alive()
    await storage.pool.close()
    assert not await storage.alive()


async def test_registro_de_alarmas(storage):
    await storage.log_alarms([(ms(NOW), 'LDS.leak', 'raised', None), (ms(NOW), 'LDS.leak', 'acked', 'Franco')])
    log = await storage.alarm_log(10)
    assert [(entry['event'], entry['detail']) for entry in log] == [('acked', 'Franco'), ('raised', None)]
