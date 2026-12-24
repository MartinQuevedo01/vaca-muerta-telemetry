import pytest

from telemetry.registers import BROKEN, COUNT, FLOW_RANGE, FULL_SCALE, PRESSURE_RANGE, decode, encode, from_raw, to_raw

VALUES = {
    'beat': 70_000, 'pump_on': True, 'valve_open': False, 'clock': 1_798_110_489_327, 'pressure_raw': to_raw(60.4, 100),
    'flow_raw': to_raw(602, 1000), 'events': 3, 'event_time': 1_798_110_471_005, 'event_change': -0.224,
}


def test_ida_y_vuelta():
    words = encode(**VALUES)
    assert len(words) == COUNT and all(0 <= word <= 0xFFFF for word in words)
    frame = decode(words)
    assert frame.beat == 70_000 - 65_536  # el latido da la vuelta
    assert (frame.pump_on, frame.valve_open) == (True, False)
    assert (frame.clock, frame.event_time) == (VALUES['clock'], VALUES['event_time'])
    assert frame.pressure == pytest.approx(60.4, abs=0.002)
    assert frame.flow == pytest.approx(602, abs=0.02)
    assert (frame.events, frame.event_change) == (3, -0.224)


def test_escala_de_4_a_20_miliamperes():
    assert to_raw(0, PRESSURE_RANGE) == 0
    assert to_raw(PRESSURE_RANGE, PRESSURE_RANGE) == FULL_SCALE == 27648
    assert to_raw(-3, PRESSURE_RANGE) == 0 and to_raw(2000, FLOW_RANGE) == FULL_SCALE  # el instrumento satura
    assert from_raw(13824, PRESSURE_RANGE) == 50


def test_un_cable_cortado_no_es_una_presion():
    assert decode(encode(**{**VALUES, 'pressure_raw': BROKEN})).pressure is None


def test_un_salto_enorme_no_desborda_el_registro():
    assert decode(encode(**{**VALUES, 'event_change': -90.0})).event_change == -32.768


def test_una_respuesta_cortada_se_rechaza():
    with pytest.raises(ValueError, match='14 registros'):
        decode([0] * 9)
