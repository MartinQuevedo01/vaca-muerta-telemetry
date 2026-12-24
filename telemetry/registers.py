"""Mapa de registros Modbus de cada estación (input registers, 16 bits).

    0      latido: sube en cada muestra
    1      estado: bit 0 bomba en marcha, bit 1 válvula abierta
    2-5    reloj de la estación, en milisegundos UTC
    6      presión, 0-27648 = 0-100 bar
    7      caudal, 0-27648 = 0-1000 m3/h
    8      cuántos saltos de presión registró
    9-12   a qué hora empezó el último, en milisegundos UTC
    13     de cuánto fue, en milésimas de bar, con signo

0-27648 es la escala que usan las entradas analógicas de Siemens para 4-20 mA. Un cable
cortado da 32767. La hora del salto la pone la estación y no el centro de control: el
sondeo tarda, y un segundo de error son casi 600 metros.
"""
from dataclasses import dataclass

COUNT = 14
FULL_SCALE = 27648
BROKEN = 32767
PRESSURE_RANGE = 100.0
FLOW_RANGE = 1000.0


@dataclass(frozen=True)
class Frame:
    """Lo que dice una estación en una lectura. `None` si el instrumento está en falla."""
    beat: int
    pump_on: bool
    valve_open: bool
    clock: int
    pressure: float | None
    flow: float | None
    events: int
    event_time: int
    event_change: float


def to_raw(value, span):
    return min(max(round(value / span * FULL_SCALE), 0), FULL_SCALE)


def from_raw(raw, span):
    return None if raw > FULL_SCALE else raw / FULL_SCALE * span


def _split(number):
    return [number >> shift & 0xFFFF for shift in (48, 32, 16, 0)]


def _join(words):
    number = 0
    for word in words:
        number = number << 16 | word
    return number


def _signed(word):
    return word - 0x10000 if word & 0x8000 else word


def encode(*, beat, pump_on, valve_open, clock, pressure_raw, flow_raw, events, event_time, event_change):
    return [
        beat & 0xFFFF, pump_on | valve_open << 1, *_split(clock), pressure_raw, flow_raw,
        events & 0xFFFF, *_split(event_time), max(min(round(event_change * 1000), 32767), -32768) & 0xFFFF,
    ]


def decode(words):
    if len(words) != COUNT:
        raise ValueError(f'Se esperaban {COUNT} registros y llegaron {len(words)}')
    return Frame(
        beat=words[0], pump_on=bool(words[1] & 1), valve_open=bool(words[1] & 2), clock=_join(words[2:6]),
        pressure=from_raw(words[6], PRESSURE_RANGE), flow=from_raw(words[7], FLOW_RANGE),
        events=words[8], event_time=_join(words[9:13]), event_change=_signed(words[13]) / 1000,
    )
