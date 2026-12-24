import pytest

from telemetry.alarms import ACKED, CLEARED, UNACKED, AlarmList


@pytest.fixture
def alarms():
    return AlarmList()


def ring(alarms, active, start, seconds, kind='pressure_low', tag='PT-301', **more):
    """Sostiene la condición durante unos segundos, con una vuelta por segundo."""
    for second in range(seconds + 1):
        alarms.check((start + second) * 1000, kind, tag, active, **more)


def states(alarms):
    return {alarm.id: alarm.state for alarm in alarms.sorted()}


def test_tiene_que_durar_para_sonar(alarms):
    ring(alarms, True, 0, 2)
    ring(alarms, False, 3, 1)
    ring(alarms, True, 5, 2)
    assert states(alarms) == {}
    ring(alarms, True, 8, 1)
    assert states(alarms) == {'PT-301.pressure_low': UNACKED}
    assert alarms.sorted()[0].raised == 8000


def test_reconocida_y_despues_resuelta_desaparece(alarms):
    ring(alarms, True, 0, 4)
    assert alarms.acknowledge(5000, 'PT-301.pressure_low', 'Franco')
    assert states(alarms) == {'PT-301.pressure_low': ACKED}
    ring(alarms, False, 6, 11)
    assert states(alarms) == {}


def test_si_se_resuelve_sola_espera_que_alguien_la_vea(alarms):
    ring(alarms, True, 0, 4)
    ring(alarms, False, 5, 11)
    assert states(alarms) == {'PT-301.pressure_low': CLEARED}
    assert alarms.acknowledge(20_000, 'PT-301.pressure_low', 'Franco')
    assert states(alarms) == {}


def test_si_vuelve_antes_de_que_la_vean_suena_de_nuevo(alarms):
    ring(alarms, True, 0, 4)
    ring(alarms, False, 5, 11)
    ring(alarms, True, 20, 4)
    assert states(alarms) == {'PT-301.pressure_low': UNACKED}
    assert alarms.sorted()[0].raised == 23_000


def test_no_se_reconoce_lo_que_no_esta(alarms):
    assert not alarms.acknowledge(0, 'PT-301.pressure_low', 'Franco')
    ring(alarms, True, 0, 4)
    alarms.acknowledge(5000, 'PT-301.pressure_low', 'Franco')
    assert not alarms.acknowledge(6000, 'PT-301.pressure_low', 'Franco')


def test_no_saber_no_cambia_nada(alarms):
    ring(alarms, None, 0, 60)
    assert states(alarms) == {}
    ring(alarms, True, 60, 4)
    ring(alarms, None, 65, 60)
    assert states(alarms) == {'PT-301.pressure_low': UNACKED}


def test_primero_lo_que_nadie_vio_y_lo_mas_urgente(alarms):
    alarms.check(1000, 'frozen', 'PT-201', True)
    alarms.check(2000, 'leak', 'LDS', True)
    alarms.check(3000, 'frozen', 'PT-401', True)
    assert list(states(alarms)) == ['LDS.leak', 'PT-401.frozen', 'PT-201.frozen']
    alarms.acknowledge(4000, 'LDS.leak', 'Franco')
    assert list(states(alarms)) == ['PT-401.frozen', 'PT-201.frozen', 'LDS.leak']


def test_todo_queda_en_el_registro(alarms):
    ring(alarms, True, 0, 4, value=21.5)
    alarms.acknowledge(5000, 'PT-301.pressure_low', 'Franco')
    ring(alarms, False, 6, 11)
    assert [(what, detail) for _, _, what, detail in alarms.journal] == [
        ('raised', 21.5), ('acked', 'Franco'), ('cleared', None)]
