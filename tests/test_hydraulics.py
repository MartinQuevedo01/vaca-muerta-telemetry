"""El modelo del ducto contra fórmulas que se pueden hacer a mano."""
import pytest

from telemetry import line
from telemetry.hydraulics import Pipe


def run(pipe, seconds):
    for _ in range(round(seconds / pipe.dt)):
        pipe.step()


def test_en_regimen_no_se_mueve_nada():
    pipe = Pipe()
    before = list(pipe.h)
    run(pipe, 600)
    assert pipe.h == pytest.approx(before, abs=1e-6)
    assert pipe.flow(0) == pytest.approx(600) and pipe.flow(120) == pytest.approx(600)


def test_la_presion_que_se_pierde_por_rozamiento_es_la_de_darcy_weisbach():
    pipe = Pipe()
    speed = line.NOMINAL_FLOW / line.AREA
    expected = line.friction_factor(line.NOMINAL_FLOW) * 120_000 / line.DIAMETER * speed ** 2 / (2 * line.G)
    assert pipe.h[0] - pipe.h[-1] == pytest.approx(expected)


def test_golpe_de_ariete_de_joukowsky():
    """Cerrar una válvula de golpe sube la presión en densidad × velocidad de la onda × velocidad del crudo."""
    pipe = Pipe()
    speed, before = pipe.q[-1] / line.AREA, pipe.pressure(120)
    pipe.valve = 0
    pipe.step()
    assert pipe.pressure(120) - before == pytest.approx(line.DENSITY * line.WAVE_SPEED * speed / 1e5, rel=1e-3)


@pytest.mark.parametrize('km', [15, 60, 101.5])
def test_la_onda_llega_a_cada_estacion_cuando_corresponde(km):
    pipe = Pipe()
    normal = {s.km: pipe.pressure(s.km) for s in line.STATIONS}
    pipe.open_leak(km, 15)
    arrivals = {}
    while len(arrivals) < len(line.STATIONS):
        pipe.step()
        for at, bar in normal.items():
            if at not in arrivals and pipe.pressure(at) < bar - 0.01:
                arrivals[at] = pipe.time
    for at, seconds in arrivals.items():
        assert seconds == pytest.approx(abs(at - km) * 1000 / line.WAVE_SPEED, abs=2 * pipe.dt)


def test_el_crudo_no_aparece_ni_desaparece():
    """Lo que entra, menos lo que sale y lo que se fuga, es lo que quedó comprimido en el caño."""
    pipe = Pipe()
    pipe.open_leak(60, 25)

    def packed():
        middle = sum((a + b) / 2 for a, b in zip(pipe.h, pipe.h[1:]))
        return middle * pipe.dx * line.G * line.AREA / line.WAVE_SPEED ** 2

    before, total = packed(), 0.0
    for _ in range(round(900 / pipe.dt)):
        pipe.step()
        total += (pipe.q[0] - pipe.q[-1] - pipe.leak_flow) * pipe.dt
    assert packed() - before == pytest.approx(total, rel=0.02)


def test_la_fuga_pierde_segun_la_presion_que_haya():
    high, low = Pipe(), Pipe()
    high.open_leak(5, 15)
    low.open_leak(115, 15)
    run(high, 1)
    run(low, 1)
    ratio = high.leak_flow / low.leak_flow
    assert ratio == pytest.approx((high.pressure(5) / low.pressure(115)) ** 0.5, rel=0.01)


def test_la_valvula_de_retencion_no_deja_volver_el_crudo():
    pipe = Pipe()
    pipe.pump = pipe.valve = 0
    for _ in range(2000):
        pipe.step()
        assert pipe.q[0] >= 0


def test_la_presion_nunca_da_negativa():
    pipe = Pipe()
    pipe.pump = 0  # sin bomba y con la terminal abierta, la línea se vacía de presión
    run(pipe, 900)
    assert min(h - z for h, z in zip(pipe.h, pipe.z)) >= 0


def test_el_tamano_de_paso_no_cambia_el_resultado():
    coarse, fine = Pipe(step=500), Pipe(step=125)
    for pipe in (coarse, fine):
        pipe.open_leak(60, 25)
        run(pipe, 300)
    assert coarse.pressure(47) == pytest.approx(fine.pressure(47), abs=0.05)
