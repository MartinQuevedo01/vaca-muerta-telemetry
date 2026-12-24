"""El centro de control: recibe lo que dicen las estaciones y decide qué está pasando.

No sabe de dónde vienen los datos. En el servidor llegan por MQTT y en la demo del navegador,
directo del ducto simulado: es el mismo código.
"""
from dataclasses import asdict

from . import line
from .alarms import AlarmList
from .hydraulics import Pipe
from .leaks import LeakDetector

DEADBAND = 0.5      # bar que tiene que volver la presión para dar por resuelta la alarma
HIGH, LOW = 10, 6   # bar por encima y por debajo de lo normal en cada estación
FLOW_LOW = 450      # m3/h
STALE = 4000        # ms sin noticias para dar por caída a una estación, o de error en su reloj
FROZEN = 20         # lecturas idénticas: un instrumento sano siempre se mueve un poco

NORMAL = {station.id: Pipe().pressure(station.km) for station in line.STATIONS}


def pressure_tag(station):
    return f'PT-{station.id}01'


def flow_tag(station):
    return f'FT-{station.id}01'


def describe():
    """Lo que el tablero necesita saber del ducto y no cambia nunca."""
    return {
        'length': line.LENGTH_KM,
        'maop': line.MAOP,
        'head_per_bar': line.HEAD_PER_BAR,
        'nominal_flow': line.NOMINAL_FLOW * 3600,
        'ground': [round(line.elevation(km / 4), 1) for km in range(round(line.LENGTH_KM * 4) + 1)],
        'stations': [{
            'id': s.id, 'name': s.name, 'km': s.km, 'elevation': round(line.elevation(s.km)),
            'pressure_tag': pressure_tag(s), 'flow_tag': flow_tag(s) if s.flow_meter else None,
        } for s in line.STATIONS],
    }


class Monitor:
    def __init__(self):
        self.now = 0
        self.alarms = AlarmList()
        self.detector = LeakDetector()
        self.frames = {}
        self.same = {}      # cuántas lecturas seguidas dieron el mismo valor
        self.stopped = False

    def update(self, now, frames):
        """`frames`: la última lectura de cada estación, o None si no contesta."""
        self.now = now
        fresh = {number: frame if frame and abs(now - frame.clock) < STALE else None
                 for number, frame in ((station.id, frames.get(station.id)) for station in line.STATIONS)}
        # Si no contesta ninguna, lo que se cortó es el enlace: una alarma, no seis
        link_down = not any(fresh.values())
        self.alarms.check(now, 'link', 'COL', link_down)
        for number, frame in fresh.items():
            self.alarms.check(now, 'offline', f'RTU-{number}', None if link_down else frame is None)
        head = fresh[line.STATIONS[0].id]
        if head:
            self.stopped = not head.pump_on
        for station in line.STATIONS:
            self._check_station(now, station, fresh[station.id])
        self.frames = fresh

        usable = {number: self._trusted(number, frame) for number, frame in fresh.items()}
        leak = self.detector.update(now, usable)
        details = {}
        if leak:
            details = {'km': leak.origin and leak.origin.km, 'margin': leak.origin and leak.origin.margin,
                       'started': leak.origin and leak.origin.time, 'rate': leak.rate, 'confirmed': leak.confirmed}
        self.alarms.check(now, 'leak', 'LDS', leak is not None, **details)

    def _check_station(self, now, station, frame):
        tag, check = pressure_tag(station), self.alarms.check
        if frame is None:
            return  # ya está la alarma de comunicación: no hace falta repetir
        value = frame.pressure
        check(now, 'broken', tag, value is None)
        if value is None:
            return
        old, count = self.same.get(station.id, (None, 0))
        self.same[station.id] = (value, count + 1 if value == old else 0)
        check(now, 'frozen', tag, self.same[station.id][1] >= FROZEN)

        normal = NORMAL[station.id]
        for kind, over in (('pressure_max', value - line.MAOP * 0.95), ('pressure_high', value - normal - HIGH),
                           ('pressure_low', normal - LOW - value)):
            ringing = f'{tag}.{kind}' in self.alarms.alarms
            active = over > (-DEADBAND if ringing else 0)
            # "Lo normal" vale con el crudo en movimiento. Con la bomba parada queda solo el máximo
            check(now, kind, tag, active and (kind == 'pressure_max' or not self.stopped), value)
        if station.flow_meter:
            check(now, 'flow_low', flow_tag(station), frame.flow < FLOW_LOW and not self.stopped, frame.flow)

    def _trusted(self, number, frame):
        """Un valor clavado parece bueno, pero mentiría en el balance."""
        if frame and self.same.get(number, (None, 0))[1] >= FROZEN:
            return type(frame)(**{**asdict(frame), 'pressure': None})
        return frame

    def acknowledge(self, key, who):
        return self.alarms.acknowledge(self.now, key, who)

    def quality(self, station):
        frame = self.frames.get(station.id)
        if frame is None:
            return 'offline'
        if frame.pressure is None:
            return 'broken'
        return 'frozen' if self.same.get(station.id, (None, 0))[1] >= FROZEN else 'good'

    def snapshot(self):
        balance, waves, leak = self.detector.balance, self.detector.waves, self.detector.leak
        arrivals = leak.origin.arrivals if leak and leak.origin else waves.drops
        return {
            'now': self.now,
            'stopped': self.stopped,
            'stations': [{
                'id': station.id,
                'pressure': frame and frame.pressure,
                'flow': frame and frame.flow if station.flow_meter else None,
                'quality': self.quality(station),
                'arrival': arrivals.get(station.id),
            } for station in line.STATIONS for frame in [self.frames.get(station.id)]],
            'balance': {
                'available': balance.available, 'missing': balance.missing, 'limit': balance.limit(self.now),
                'rate': balance.rate(120), 'moving': balance.moving(self.now),
            },
            'waves_paused': waves.paused(self.now),
            'alarms': [{
                'id': alarm.id, 'kind': alarm.kind, 'tag': alarm.tag, 'priority': alarm.priority, 'state': alarm.state,
                'raised': alarm.raised, 'cleared': alarm.cleared, 'value': alarm.value, **alarm.details,
            } for alarm in self.alarms.sorted()],
        }
