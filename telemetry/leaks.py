"""Detección de fugas con dos métodos que se complementan.

La onda: al abrirse una fuga, la presión cae de golpe y esa caída viaja en las dos direcciones.
Con la hora a la que llega a cada estación se calcula de dónde salió. Es rápida y dice dónde,
pero no ve las fugas chicas ni las que crecen de a poco.

El balance: lo que entra tiene que salir, o quedar comprimido en el caño. Si falta volumen y
sigue faltando, hay una fuga. Tarda más y no dice dónde, pero dice cuánto.
"""
from collections import deque
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import fmean

from . import line

# La velocidad de la onda según la hoja de datos: 1 % menos que la del caño simulado. En un
# ducto real tampoco se la conoce exacta, y ese error se nota en la ubicación.
WAVE_SPEED = 1138.0
KM = {station.id: station.km for station in line.STATIONS}
ENDS = (line.STATIONS[0], line.STATIONS[-1])
ENDS_MARGIN = 1.5        # km: una onda que sale de acá es la bomba o la válvula
CROSSING = line.LENGTH_KM * 1000 / WAVE_SPEED * 1000  # ms que tarda en recorrer todo el ducto

TOLERANCE = 3.0          # m3/h que se le perdonan al balance: los medidores no son perfectos
LIMIT = 1.5              # m3 que tienen que faltar para dar la alarma
MOVING_LIMIT = 3.0       # m3, mientras la línea se acomoda después de una maniobra
MOVING = 2.5, 60.0       # cambio en dos minutos que cuenta como maniobra: bar en una estación, o m3/h
MANEUVER = 5.0           # m3/h
REST = 5 * 60_000        # ms sin mirar ondas después de una maniobra
RECENT = 5 * 60_000      # ms: los saltos más viejos no se miran al arrancar
CLOSED = 2.0             # m3/h: si falta menos que esto, la fuga ya no está
SETTLING = 3 * 60_000    # ms hasta que el balance muestra bien una fuga nueva
HOUR = 3.6e6             # ms


@dataclass(frozen=True)
class Origin:
    km: float
    margin: float
    time: float     # ms
    arrivals: dict  # {estación: hora a la que pasó la onda}

    @property
    def is_maneuver(self):
        """Salió de la bomba o de la válvula."""
        return min(abs(self.km - station.km) for station in ENDS) < ENDS_MARGIN


def locate(arrivals):
    """De dónde salió una onda, a partir de `{estación: hora de llegada}`. None si no cierra."""
    if len(arrivals) < 2:
        return None
    speed = WAVE_SPEED / 1e6  # km por ms
    points = [(KM[station], time) for station, time in arrivals.items()]
    first, last = min(arrivals), max(arrivals)

    def fit(km):
        starts = [time - abs(km - at) / speed for at, time in points]
        mean = sum(starts) / len(starts)
        return (sum((start - mean) ** 2 for start in starts) / len(starts)) ** 0.5, mean

    # Se prueba cada 50 metros entre las estaciones que la vieron, y queda el punto donde mejor coinciden
    km = min((i / 20 for i in range(round(KM[first] * 20), round(KM[last] * 20) + 1)), key=lambda x: fit(x)[0])
    residual, start = fit(km)
    if residual > 900:
        return None
    for edge, beyond in (first, first - 1), (last, last + 1):
        if abs(km - KM[edge]) < 1 and beyond in KM:
            # Todas quedaron del mismo lado: la onda pasó por la primera, pero venía de más allá
            middle, half = (KM[edge] + KM[beyond]) / 2, abs(KM[edge] - KM[beyond]) / 2
            return Origin(middle, half + 1, start - (half / speed), dict(arrivals))
    nearest = sorted(abs(km - at) for at, _ in points)[:2]
    margin = 0.25 + 0.012 * sum(nearest) / 2 + residual / 1000 * 0.4
    return Origin(km, round(margin, 2), start, dict(arrivals))


class Waves:
    """Junta los saltos que registran las estaciones y busca los que salieron del mismo lugar.

    Una maniobra también manda ondas, pero salen de la bomba o de la válvula. Con la línea
    parada rebotan de una punta a la otra: ahí este método no sirve y queda solo el balance.
    """

    def __init__(self):
        self.seen = {}
        self.drops, self.rises = {}, {}
        self.paused_until = 0

    def update(self, now, frames):
        """El origen de una caída de presión nueva, o uno mejor para la última. None si no hay novedades."""
        news = None
        for station, frame in frames.items():
            if frame is None:
                continue
            if not (frame.pump_on and frame.valve_open):
                self.pause(now)
            if not self._is_new(now, station, frame) or frame.event_time < self.paused_until:
                continue
            arrivals = self.drops if frame.event_change < 0 else self.rises
            arrivals[station] = frame.event_time
            # Se comparan entre sí y no con la hora actual: después de un corte llegan todas juntas
            for old in [s for s, time in arrivals.items() if max(arrivals.values()) - time > 1.3 * CROSSING]:
                del arrivals[old]
            origin = locate(arrivals)
            if arrivals is self.drops:
                news = origin
            if origin and origin.is_maneuver:
                self.pause(now)
        return news

    def _is_new(self, now, station, frame):
        """Al arrancar también cuenta un salto de hace unos minutos: pudo abrirse una fuga sin nadie mirando."""
        before, self.seen[station] = self.seen.get(station), frame.events
        if before is None:
            return frame.events > 0 and now - frame.event_time < RECENT
        return frame.events != before

    def pause(self, now, rest=REST):
        self.paused_until = max(self.paused_until, now + rest)
        self.drops.clear()
        self.rises.clear()

    def paused(self, now):
        return now < self.paused_until


class Balance:
    """Lleva la cuenta de lo que falta: entró, no salió y tampoco está comprimido en el caño."""

    def __init__(self):
        self.last = None
        self.missing = 0.0              # m3 por encima de lo tolerado
        self.available = False
        self.moving_until = 0
        self.steps = deque(maxlen=300)  # (hora, m3 que faltaron en ese paso, horas que duró)
        self.history = deque()          # (hora, presiones, caudales) de los últimos dos minutos

    @staticmethod
    def packed(pressures):
        """m3 de más que entran en el caño por estar a presión. Interpola entre estaciones."""
        known = sorted((KM[station], bar) for station, bar in pressures.items())
        total = 0.0
        for (a, pa), (b, pb) in pairwise(known):
            total += (pa + pb) / 2 * (b - a)
        ends = known[0][0] * known[0][1] + (line.LENGTH_KM - known[-1][0]) * known[-1][1]
        return (total + ends) * 1000 * line.AREA * 1e5 / (line.DENSITY * WAVE_SPEED ** 2)

    def update(self, now, frames):
        flows = [frames.get(station.id) and frames[station.id].flow for station in ENDS]
        pressures = {s: f.pressure for s, f in frames.items() if f and f.pressure is not None}
        self.available = None not in flows and len(pressures) >= 3
        if not self.available:
            self.last = None
            self.history.clear()
            return
        self.history.append((now, pressures, flows))
        while now - self.history[0][0] > 120_000:
            self.history.popleft()
        _, old_pressures, old_flows = self.history[0]
        if (any(abs(bar - old_pressures.get(station, bar)) > MOVING[0] for station, bar in pressures.items())
                or any(abs(new - old) > MOVING[1] for new, old in zip(flows, old_flows))):
            self.moving_until = now + 120_000
        current = (now, flows[0] - flows[1], pressures)
        before, difference, old = self.last or current
        both = pressures.keys() & old.keys()
        if now > before and len(both) >= 3:
            hours = (now - before) / HOUR
            compressed = self.packed({s: pressures[s] for s in both}) - self.packed({s: old[s] for s in both})
            step = (difference + current[1]) / 2 * hours - compressed
            self.steps.append((now, step, hours))
            # Interpolar entre estaciones falla mientras pasa una onda, y se corrige cuando pasó.
            # Por eso, en movimiento, la cuenta puede quedar debajo de cero sin perderse.
            floor = -2 * MOVING_LIMIT if self.moving(now) else 0.0
            self.missing = max(floor, self.missing + step - TOLERANCE * hours)
        self.last = current

    def moving(self, now):
        return now < self.moving_until

    def maneuver(self):
        """Una fuga hace que entre más caudal y salga menos. Si pasa lo contrario, alguien movió algo."""
        if len(self.history) < 30:
            return False
        flows = [flows for _, _, flows in self.history]
        into_before, out_before = map(fmean, zip(*flows[:10]))
        into, out = map(fmean, zip(*flows[-10:]))
        return into < into_before - MANEUVER or out > out_before + MANEUVER

    def limit(self, now):
        return MOVING_LIMIT if self.moving(now) else LIMIT

    def rate(self, seconds):
        """m3/h que faltan, en promedio, en los últimos segundos."""
        if not self.steps:
            return 0.0
        since = self.steps[-1][0] - seconds * 1000
        _, volumes, hours = zip(*(step for step in self.steps if step[0] > since))
        return sum(volumes) / sum(hours)


@dataclass(frozen=True)
class Leak:
    detected: float            # ms
    confirmed: bool = False    # el balance la ve
    origin: Origin | None = None
    rate: float | None = None  # m3/h


class LeakDetector:
    def __init__(self):
        self.waves = Waves()
        self.balance = Balance()
        self.leak = None
        self.closing_since = None

    def update(self, now, frames):
        self.balance.update(now, frames)
        if self.balance.maneuver():
            self.waves.pause(now, rest=30_000)
        origin = self.waves.update(now, frames)
        if origin and origin.is_maneuver:
            if self.leak and not self.leak.confirmed:
                self.leak = None  # llegó otra estación y mostró que era una maniobra
        elif origin and not self.waves.paused(now):
            self.leak = replace(self.leak or Leak(now), origin=origin)
        if self.balance.missing > self.balance.limit(now):
            self.leak = replace(self.leak or Leak(now), confirmed=True)
        if self.leak:
            if self.leak.confirmed:
                self.leak = replace(self.leak, rate=max(self.balance.rate(120), 0))
            self._check_closed(now)
        return self.leak

    def _check_closed(self, now):
        """El volumen que ya se perdió no vuelve: la fuga se da por cerrada cuando deja de faltar más."""
        settled = self.balance.available and not self.balance.moving(now) and now - self.leak.detected > SETTLING
        if not settled or self.balance.rate(120) > CLOSED:
            self.closing_since = None
        elif self.closing_since is None:
            self.closing_since = now
        elif now - self.closing_since > 60_000:
            self.leak = self.closing_since = None
            self.balance.missing = 0.0
