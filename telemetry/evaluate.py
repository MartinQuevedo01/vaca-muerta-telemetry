"""Mide la detección de fugas: cuánto tarda, a cuánto le erra y cuántas veces avisa de más.

    python -m telemetry.evaluate

Tarda unos diez minutos. Los resultados del README salen de acá.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from random import Random
from statistics import median

from . import line
from .field import Field
from .leaks import LeakDetector
from .registers import decode

HOLES = 6, 8, 10, 12, 15, 25  # mm
HOUR = 3600


class Trial:
    def __init__(self, seed):
        self.field = Field(0, seed=seed)
        self.detector = LeakDetector()
        self.watch(60)

    def watch(self, seconds):
        for _ in range(seconds):
            self.field.advance(1)
            frames = {number: words and decode(words) for number, words in self.field.read().items()}
            leak = self.detector.update(self.field.now, frames)
        return leak


def try_leak(job):
    """Abre una fuga y espera hasta que los dos métodos la vean, o una hora."""
    millimeters, km, seed = job
    trial = Trial(seed)
    trial.field.pipe.open_leak(km, millimeters)
    opened, km = trial.field.now, trial.field.pipe.leak_km
    found = confirmed = origin = None
    for _ in range(HOUR):
        leak = trial.watch(1)
        elapsed = (trial.field.now - opened) / 1000
        if leak:
            found = found or elapsed
            origin = leak.origin or origin
            if leak.confirmed:
                confirmed = elapsed
                break
    return {
        'hole': millimeters, 'flow': trial.field.pipe.leak_flow * HOUR, 'found': found, 'confirmed': confirmed,
        'error': origin and abs(origin.km - km), 'margin': origin and origin.margin,
    }


MANEUVERS = {
    'parada y arranque': lambda f, t: f.stop() if t == 0 else f.run(),
    'cierre de la terminal': lambda f, t: f.throttle(0 if t == 0 else 1),
    'válvula a la mitad': lambda f, t: f.throttle(0.5 if t == 0 else 1),
    'bomba al 80 %': lambda f, t: setattr(f, 'pump_target', 0.8 if t == 0 else 1),
    'sensor clavado': lambda f, t: setattr(f.rtus[3], 'frozen', t == 0),
    'cable cortado': lambda f, t: setattr(f.rtus[4], 'broken', t == 0),
    'estación sin comunicación': lambda f, t: setattr(f.rtus[2], 'offline', t == 0),
}


def try_maneuver(job):
    """Cuántos avisos de fuga hubo durante una maniobra y la hora siguiente. Tendrían que ser cero."""
    name, seed = job
    trial = Trial(seed)
    alerts, before = 0, None
    pause = Random(seed).randrange(200, 1800)
    for second in range(pause + HOUR):
        if second in (0, pause):
            MANEUVERS[name](trial.field, second)
        leak = trial.watch(1)
        alerts += leak is not None and before is None
        before = leak
    return name, alerts


def try_quiet(seed):
    """Una hora de operación normal: 1 si hubo algún aviso."""
    trial = Trial(seed)
    return any([trial.watch(1) for _ in range(HOUR)])


def percentile(values, share):
    return sorted(values)[min(int(len(values) * share), len(values) - 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--leaks', type=int, default=100, help='fugas por cada tamaño de agujero')
    parser.add_argument('--maneuvers', type=int, default=20, help='repeticiones de cada maniobra')
    parser.add_argument('--hours', type=int, default=100, help='horas de operación normal')
    options = parser.parse_args()
    rng = Random(2026)
    jobs = [(hole, rng.uniform(2, 118), rng.random()) for hole in HOLES for _ in range(options.leaks)]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(try_leak, jobs, chunksize=4))
        moves = list(pool.map(try_maneuver, [(name, rng.random()) for name in MANEUVERS
                                             for _ in range(options.maneuvers)], chunksize=2))
        quiet = sum(pool.map(try_quiet, [rng.random() for _ in range(options.hours)], chunksize=2))

    print('| Agujero | Pierde | La encuentra | Primer aviso | La ubica | Error de ubicación | Balance confirma |')
    print('| --- | --- | --- | --- | --- | --- | --- |')
    for hole in HOLES:
        mine = [r for r in results if r['hole'] == hole]
        found = [r['found'] for r in mine if r['found']]
        errors = [r['error'] for r in mine if r['error'] is not None and r['margin'] < 5]
        confirmed = [r['confirmed'] for r in mine if r['confirmed']]
        flow = median(r['flow'] for r in mine)
        share = f'{flow / HOUR / line.NOMINAL_FLOW * 100:.1f}'.replace('.', ',')
        where = f'{median(errors) * 1000:.0f} m (95 %: {percentile(errors, .95) * 1000:.0f} m)' if errors else '—'
        print(f'| {hole} mm | {flow:.0f} m³/h ({share} %) | {len(found) / len(mine):.0%} '
              f'| {clock(median(found))} | {len(errors) / len(mine):.0%} | {where} | {clock(median(confirmed))} |')
    located = [r for r in results if r['error'] is not None]
    print(f'\nDentro del margen que informa: {sum(r["error"] <= r["margin"] for r in located) / len(located):.0%} '
          f'de {len(located)} ubicaciones.')
    print(f'Avisos de más: {sum(alerts for _, alerts in moves)} en {len(moves)} maniobras y fallas, '
          f'{quiet} en {options.hours} horas de operación normal.')


def clock(seconds):
    return f'{seconds:.0f} s' if seconds < 100 else f'{seconds / 60:.0f} min'


if __name__ == '__main__':
    main()
