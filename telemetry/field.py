"""El campo simulado: el ducto, sus estaciones y lo que un operador o la mala suerte pueden hacerles."""
from collections import deque
from random import Random
from statistics import fmean

from . import line, registers
from .hydraulics import Pipe

PRESSURE_NOISE = 0.03   # bar
FLOW_NOISE = 0.003      # del valor
CLOCK_ERROR = 90        # ms: lo que le erra el reloj de una estación, más lo que pasa entre dos muestras
STEP = 0.075            # bar: el salto más chico que la estación distingue del ruido


class StepDetector:
    """Avisa cuando la presión pega un salto, y calcula en qué muestra empezó."""

    SHORT, GAP, LONG = 6, 4, 24
    SETTLE = 10  # muestras que espera para ver bien el escalón

    def __init__(self):
        self.samples = deque(maxlen=self.SHORT + self.GAP + self.LONG + self.SETTLE)
        self.waiting = 0
        self.quiet = 0
        self.armed = True

    def add(self, time, value):
        """Devuelve (hora, cambio) cuando termina de medir un salto."""
        samples = self.samples
        samples.append((time, value))
        if len(samples) < samples.maxlen:
            return None
        values = [v for _, v in samples]
        if self.waiting:
            self.waiting -= 1
            return None if self.waiting else self._measure(values)
        now = fmean(values[-self.SHORT:])
        before = fmean(values[-self.SHORT - self.GAP - self.LONG:-self.SHORT - self.GAP])
        jump = abs(now - before)
        if self.armed and jump > STEP:
            self.waiting, self.armed, self.quiet = self.SETTLE, False, 0
        elif not self.armed:  # hasta que la presión no se calma, es el mismo salto
            self.quiet = self.quiet + 1 if jump < STEP / 2 else 0
            self.armed = self.quiet > 60
        return None

    def _measure(self, values):
        """El comienzo del salto es donde más difieren las muestras de antes y las de después."""
        width = 9
        def contrast(i):
            return abs(fmean(values[i:i + width]) - fmean(values[i - width:i]))
        start = max(range(width, len(values) - width + 1), key=contrast)
        change = fmean(values[start:start + width]) - fmean(values[start - width:start])
        return self.samples[start][0], change


class Rtu:
    """La unidad remota de una estación: lee los instrumentos y los deja en sus registros."""

    def __init__(self, station, rng):
        self.station = station
        self.rng = rng
        self.pressure_bias = rng.gauss(0, 0.04)
        self.flow_bias = rng.gauss(0, 0.0008)
        self.clock_error = round(rng.gauss(0, CLOCK_ERROR))
        self.steps = StepDetector()
        self.beat = self.events = self.event_time = 0
        self.event_change = 0.0
        self.pressure_raw = self.flow_raw = 0
        self.frozen = self.broken = self.offline = False

    def sample(self, pipe, now):
        self.beat += 1
        if self.broken:
            self.pressure_raw = registers.BROKEN
        elif not self.frozen:
            pressure = pipe.pressure(self.station.km) + self.pressure_bias + self.rng.gauss(0, PRESSURE_NOISE)
            self.pressure_raw = registers.to_raw(pressure, registers.PRESSURE_RANGE)
        if self.station.flow_meter:
            flow = pipe.flow(self.station.km) * (1 + self.flow_bias + self.rng.gauss(0, FLOW_NOISE))
            self.flow_raw = registers.to_raw(flow, registers.FLOW_RANGE)
        seen = registers.from_raw(self.pressure_raw, registers.PRESSURE_RANGE)
        step = None if seen is None else self.steps.add(now + self.clock_error, seen)
        if step:
            self.events += 1
            self.event_time, self.event_change = step

    def read(self, pipe, now):
        """Lo que contesta por Modbus. `None` si no contesta."""
        if self.offline:
            return None
        return registers.encode(
            beat=self.beat, pump_on=pipe.pump > 0.05, valve_open=pipe.valve > 0.05, clock=now + self.clock_error,
            pressure_raw=self.pressure_raw, flow_raw=self.flow_raw,
            events=self.events, event_time=self.event_time, event_change=self.event_change)


class Field:
    PUMP_RAMP = 20.0   # s
    VALVE_RAMP = 60.0  # s
    TRIP = 72.0        # bar en la cabecera: la protección para la bomba sola, sin esperar al centro de control
    PERMIT = 65.0      # bar: por encima de esto no la deja arrancar

    def __init__(self, start, seed=None):
        rng = Random(seed)
        self.start = start
        self.pipe = Pipe()
        self.rtus = {station.id: Rtu(station, Random(rng.random())) for station in line.STATIONS}
        self.pump_target = self.valve_target = 1.0
        self.starting = self.tripped = False
        self.leak = None
        self.target = 0.0

    @property
    def now(self):
        return self.start + round(self.pipe.time * 1000)

    def advance(self, seconds):
        self.target += seconds
        while self.pipe.time + self.pipe.dt / 2 < self.target:
            pipe = self.pipe
            pipe.pump = _towards(pipe.pump, self.pump_target, pipe.dt / self.PUMP_RAMP)
            pipe.valve = _towards(pipe.valve, self.valve_target, pipe.dt / self.VALVE_RAMP)
            pipe.step()
            if self.starting and pipe.pressure(0) < self.PERMIT:
                self.pump_target, self.starting = 1.0, False
            if self.pump_target and pipe.pressure(0) > self.TRIP:
                self.pump_target, self.tripped = 0.0, True
            for rtu in self.rtus.values():
                rtu.sample(pipe, self.now)

    def read(self):
        return {number: rtu.read(self.pipe, self.now) for number, rtu in self.rtus.items()}

    def stop(self):
        """Parada normal: la terminal cierra junto con la bomba, para que la línea quede llena."""
        self.pump_target = self.valve_target = 0.0
        self.starting = False

    def run(self):
        """Abre la terminal y arranca cuando la presión de la cabecera lo permite."""
        self.valve_target = 1.0
        self.starting, self.tripped = True, False

    def throttle(self, opening):
        self.valve_target = min(max(opening, 0.0), 1.0)

    def command(self, name, *, km=None, millimeters=None, opening=None, station=None, fault=None, on=True):
        """Lo que se le puede hacer al ducto desde el tablero."""
        if name == 'leak' and 0 < km < line.LENGTH_KM and 0 < millimeters <= 50:
            self.pipe.close_leak()
            self.pipe.open_leak(km, millimeters)
            self.leak = {'km': self.pipe.leak_km, 'millimeters': millimeters, 'since': self.now}
        elif name == 'repair':
            self.pipe.close_leak()
            self.leak = None
        elif name == 'stop':
            self.stop()
        elif name == 'run':
            self.run()
        elif name == 'valve' and opening is not None:
            self.throttle(opening)
        elif name == 'fault' and station in self.rtus and fault in ('frozen', 'broken', 'offline'):
            setattr(self.rtus[station], fault, bool(on))
        else:
            raise ValueError(f'No se puede: {name}')

    def truth(self):
        """Lo que pasa de verdad en el caño. Un centro de control real no tiene cómo saberlo."""
        pipe = self.pipe
        return {
            'time': self.now,
            'head': [round(head, 2) for head in pipe.h],
            'pump': pipe.pump,
            'valve': pipe.valve,
            'pump_target': self.pump_target,
            'valve_target': self.valve_target,
            'starting': self.starting,
            'tripped': self.tripped,
            'leak': self.leak and {**self.leak, 'flow': pipe.leak_flow * 3600},
            'faults': {number: fault for number, rtu in self.rtus.items()
                       for fault in ('frozen', 'broken', 'offline') if getattr(rtu, fault)},
        }


def _towards(value, target, step):
    return min(value + step, target) if value < target else max(value - step, target)
