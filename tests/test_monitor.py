import json

import pytest

from telemetry import line, registers
from telemetry.field import Field


def test_operacion_normal_sin_alarmas(rig):
    rig.watch(1800)
    assert rig.alarms == {}
    state = rig.monitor.snapshot()
    assert [s['quality'] for s in state['stations']] == ['good'] * 6
    assert state['balance']['missing'] < 0.5


def test_el_estado_se_puede_mandar_como_json(rig):
    rig.leak(63.4, 25)
    rig.watch(200)
    alarm = json.loads(json.dumps(rig.monitor.snapshot()))['alarms'][0]
    assert (alarm['kind'], alarm['priority'], alarm['state'], alarm['confirmed']) == ('leak', 1, 'unacked', True)


def test_una_estacion_que_no_contesta(rig):
    rig.field.command('fault', station=2, fault='offline')
    rig.watch(15)
    assert set(rig.alarms) == {'RTU-2.offline'}
    assert rig.monitor.snapshot()['stations'][1]['quality'] == 'offline'
    rig.field.command('fault', station=2, fault='offline', on=False)
    rig.watch(5)
    assert rig.alarms == {}


def test_si_no_contesta_ninguna_es_una_sola_alarma(rig):
    rig.link = False
    rig.watch(60)
    assert set(rig.alarms) == {'COL.link'}
    rig.link = True
    rig.watch(5)
    assert rig.alarms == {}


def test_una_estacion_con_el_reloj_mal_no_sirve(rig):
    """Con la hora equivocada, la llegada de una onda ubicaría la fuga en cualquier lado."""
    rig.field.rtus[2].read = lambda pipe, now: registers.encode(
        beat=1, pump_on=True, valve_open=True, clock=now + 3_600_000, pressure_raw=13_000, flow_raw=0,
        events=0, event_time=0, event_change=0)
    rig.watch(15)
    assert set(rig.alarms) == {'RTU-2.offline'}


@pytest.mark.parametrize(('fault', 'alarm'), [('broken', 'PT-401.broken'), ('frozen', 'PT-401.frozen')])
def test_un_sensor_en_falla_avisa_y_sale_del_balance(rig, fault, alarm):
    rig.field.command('fault', station=4, fault=fault)
    rig.watch(40)
    assert set(rig.alarms) == {alarm}
    assert 4 not in rig.monitor.detector.balance.last[2]


def test_cerrar_la_terminal_sube_la_presion_hasta_que_la_proteccion_para_la_bomba(rig):
    rig.field.command('valve', opening=0)
    rig.watch(120)
    assert 'PT-601.pressure_high' in rig.alarms
    top = 0
    for _ in range(900):
        rig.watch(1)
        pipe = rig.field.pipe
        top = max(top, *((h - z) / line.HEAD_PER_BAR for h, z in zip(pipe.h, pipe.z)))
    assert rig.field.tripped and rig.monitor.stopped
    assert top < line.MAOP


def test_con_la_bomba_parada_no_suenan_los_limites_de_operacion(rig):
    rig.field.command('stop')
    rig.watch(1800)
    assert rig.alarms == {}


def test_la_bomba_espera_a_que_baje_la_presion_para_arrancar():
    field = Field(0, seed=1)
    field.command('valve', opening=0)
    field.advance(900)
    assert field.tripped
    field.command('run')
    field.advance(20)
    assert field.starting and field.pump_target == 0
    field.advance(600)
    assert not field.starting and field.pipe.flow(0) > 300


@pytest.mark.parametrize('order', [
    {'name': 'leak', 'km': 0, 'millimeters': 10}, {'name': 'leak', 'km': 60, 'millimeters': 500},
    {'name': 'fault', 'station': 9, 'fault': 'broken'}, {'name': 'fault', 'station': 1, 'fault': 'rng'},
    {'name': 'valve'}, {'name': 'advance'},
])
def test_ordenes_que_no_se_pueden(order):
    with pytest.raises(ValueError, match='No se puede'):
        Field(0).command(**order)
