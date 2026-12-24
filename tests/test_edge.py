"""El camino de los datos: Modbus de verdad, y qué pasa cuando no hay a quién mandarle."""
import asyncio
import json
import socket
from functools import partial

import pytest
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusIOException
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from telemetry import collector, registers, simulator
from telemetry.collector import Outbox, poll
from telemetry.field import Field
from telemetry.simulator import answer


@pytest.fixture
def port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture
def field():
    field = Field(1_800_000_000_000, seed=1)
    field.advance(5)
    return field


def modbus_server(field, port):
    """Las seis estaciones, contestando Modbus TCP."""
    empty = [SimData(0, values=[0] * registers.COUNT, datatype=DataType.REGISTERS)]
    devices = [SimDevice(id=n, simdata=empty, action=partial(answer, field, n)) for n in field.rtus]
    return ModbusTcpServer(devices, address=('127.0.0.1', port))


@pytest.fixture
async def stations(field, port):
    server = modbus_server(field, port)
    await server.serve_forever(background=True)
    client = AsyncModbusTcpClient('127.0.0.1', port=port, timeout=2, retries=0, reconnect_delay=0)
    yield field, client
    client.close()
    await server.shutdown()


async def collect(client, seconds):
    outbox = Outbox()
    task = asyncio.create_task(poll(client, outbox))
    await asyncio.sleep(seconds)
    task.cancel()
    return [(topic, json.loads(payload)) for topic, payload in outbox.messages]


async def test_lo_que_mide_la_estacion_llega_por_modbus(stations):
    field, client = stations
    messages = await collect(client, 0.6)
    assert [topic for topic, _ in messages] == [f'vmt/telemetry/{n}' for n in range(1, 7)]
    first, last = messages[0][1], messages[-1][1]
    assert first['pressure'] == pytest.approx(field.pipe.pressure(0), abs=0.3)
    assert last['flow'] == pytest.approx(600, abs=10)
    assert first['clock'] == pytest.approx(field.now, abs=500)


async def test_una_estacion_callada_no_frena_a_las_demas(stations):
    """La pasarela avisa que la radio no contesta."""
    field, client = stations
    field.command('fault', station=3, fault='offline')
    messages = await collect(client, 0.6)
    assert [topic[-1] for topic, _ in messages] == ['1', '2', '4', '5', '6']


async def test_una_estacion_que_se_queda_sin_responder_tampoco(stations, monkeypatch):
    """La pasarela no avisa nada y vence el plazo."""
    _, client = stations
    read = client.read_input_registers

    async def silent(*args, device_id, **options):
        if device_id == 3:
            raise ModbusIOException('Venció el plazo')
        return await read(*args, device_id=device_id, **options)

    monkeypatch.setattr(client, 'read_input_registers', silent)
    assert [topic[-1] for topic, _ in await collect(client, 0.6)] == ['1', '2', '4', '5', '6']


async def test_si_la_maquina_se_suspende_el_campo_sigue_en_hora(monkeypatch):
    field = Field(1_800_000_000_000, seed=1)
    now = 1_800_000_000.0
    monkeypatch.setattr(simulator.time, 'time', lambda: now)
    monkeypatch.setattr(simulator, 'TICK', 0)
    task = asyncio.create_task(simulator.advance(field))
    for seconds in (1, 1, 8 * 3600, 1):
        now += seconds
        await asyncio.sleep(0.05)
        assert field.now == pytest.approx(now * 1000, abs=250)
    task.cancel()
    assert field.pipe.time < 5  # no simuló las ocho horas


async def test_una_estacion_que_contesta_cualquier_cosa_no_frena_a_las_demas(stations, monkeypatch):
    _, client = stations
    read = client.read_input_registers

    async def half(*args, device_id, **options):
        reply = await read(*args, device_id=device_id, **options)
        if device_id == 3:
            reply.registers = reply.registers[:5]
        return reply

    monkeypatch.setattr(client, 'read_input_registers', half)
    assert [topic[-1] for topic, _ in await collect(client, 0.6)] == ['1', '2', '4', '5', '6']


async def test_espera_a_las_estaciones_y_reconecta_solo(field, port, monkeypatch):
    monkeypatch.setattr(collector, 'RETRY', 0.05)
    monkeypatch.setattr(collector, 'PERIOD', 0.05)
    client = AsyncModbusTcpClient('127.0.0.1', port=port, timeout=1, retries=0, reconnect_delay=0)
    outbox = Outbox()
    task = asyncio.create_task(poll(client, outbox))
    for _ in range(2):  # la primera vez todavía no arrancaron; la segunda, se reiniciaron
        await asyncio.sleep(0.2)
        assert not outbox.messages
        server = modbus_server(field, port)
        await server.serve_forever(background=True)
        await asyncio.sleep(0.5)
        assert len(outbox.messages) > 6
        await server.shutdown()
        await asyncio.sleep(0.1)
        outbox.messages.clear()
    task.cancel()


async def test_lo_que_no_se_pudo_mandar_sale_despues_y_en_orden():
    outbox, sent, broken = Outbox(), [], True

    async def send(topic, payload):
        if broken:
            raise ConnectionError
        sent.append(payload)

    for number in range(5):
        outbox.put('t', number)
    with pytest.raises(ConnectionError):
        await outbox.deliver(send)
    assert len(outbox.messages) == 5
    broken = False
    outbox.put('t', 5)
    task = asyncio.create_task(outbox.deliver(send))
    await asyncio.sleep(0.05)
    outbox.put('t', 6)
    await asyncio.sleep(0.05)
    task.cancel()
    assert sent == [0, 1, 2, 3, 4, 5, 6]


async def test_si_el_corte_es_largo_se_pierde_lo_mas_viejo():
    outbox = Outbox(size=3)
    for number in range(5):
        outbox.put('t', number)
    assert [payload for _, payload in outbox.messages] == [2, 3, 4]
