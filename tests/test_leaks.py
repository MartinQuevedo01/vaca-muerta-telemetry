import pytest

from telemetry.leaks import KM, WAVE_SPEED, locate
from telemetry.monitor import Monitor


def arrivals(km, stations, start=1000.0):
    return {number: start + abs(KM[number] - km) * 1e6 / WAVE_SPEED for number in stations}


# ── La cuenta ───────────────────────────────────────────────

@pytest.mark.parametrize('km', [3.2, 23.0, 63.45, 88.8, 118.0])
def test_ubica_el_origen_exacto_con_llegadas_exactas(km):
    origin = locate(arrivals(km, KM))
    assert origin.km == pytest.approx(km, abs=0.026)
    assert origin.time == pytest.approx(1000, abs=50)


def test_alcanzan_las_dos_estaciones_de_los_costados():
    assert locate(arrivals(63.45, [3, 4])).km == pytest.approx(63.45, abs=0.026)


def test_si_paso_por_una_sola_punta_dice_el_tramo_y_no_un_punto():
    origin = locate(arrivals(60, [4, 5, 6]))  # la onda pasó por Cañadón, pero Meseta no la vio
    assert origin.km - origin.margin < 60 < origin.km + origin.margin
    assert (origin.km - origin.margin, origin.km + origin.margin) == (46, 73)


def test_llegadas_que_no_cierran_no_son_una_onda():
    times = arrivals(63, KM)
    times[5] += 30_000
    assert locate(times) is None
    assert locate({3: 1000.0}) is None


# ── La historia completa ────────────────────────────────────

@pytest.mark.parametrize(('km', 'millimeters'), [(8, 15), (35, 10), (63.4, 12), (90, 25), (112, 15)])
def test_encuentra_la_fuga_en_menos_de_un_minuto(rig, km, millimeters):
    rig.leak(km, millimeters)
    rig.watch(60)
    assert 'LDS.leak' in rig.alarms
    assert abs(rig.found.origin.km - km) <= rig.found.origin.margin < 1


def test_despues_el_balance_dice_cuanto_pierde(rig):
    rig.leak(63.4, 25)
    rig.watch(400)
    assert rig.found.confirmed
    assert rig.found.rate == pytest.approx(rig.field.pipe.leak_flow * 3600, rel=0.1)


def test_una_fuga_chica_la_delata_el_balance_sin_ubicarla(rig):
    rig.leak(60, 6)
    rig.watch(600)
    assert rig.found is None
    rig.watch(3600)
    assert rig.found.confirmed and rig.found.origin is None


def test_con_la_linea_parada_tambien_la_encuentra(rig):
    rig.field.command('stop')
    rig.watch(1200)
    assert rig.found is None
    rig.leak(63.4, 15)
    rig.watch(900)
    assert rig.found.confirmed


def test_se_da_por_cerrada_cuando_deja_de_perder(rig):
    rig.leak(63.4, 15)
    rig.watch(400)
    rig.field.command('repair')
    rig.watch(400)
    assert rig.found is None and 'LDS.leak' not in rig.alarms


def test_una_fuga_durante_un_corte_se_ubica_cuando_vuelve_el_enlace(rig):
    """La estación guarda la hora a la que pasó la onda, así que no importa cuándo se la pregunten."""
    rig.link = False
    rig.leak(63.4, 15)
    rig.watch(300)
    assert rig.found is None
    rig.link = True
    rig.watch(3)
    assert abs(rig.found.origin.km - 63.4) <= rig.found.origin.margin < 1


def test_la_ubica_aunque_el_centro_de_control_se_haya_reiniciado(rig):
    rig.leak(63.4, 15)
    rig.watch(90)
    rig.monitor = Monitor()
    rig.watch(3)
    assert abs(rig.found.origin.km - 63.4) <= rig.found.origin.margin < 1


def test_al_arrancar_no_mira_saltos_viejos(rig):
    rig.leak(63.4, 15)
    rig.watch(900)
    rig.monitor = Monitor()
    rig.watch(3)
    assert rig.found is None


def test_sin_estaciones_en_comun_entre_dos_vueltas_no_se_rompe(rig):
    for half in ((1, 2, 3, 6), (1, 4, 5, 6), (1, 2, 3, 6)):
        frames = {n: frame if n in half else None for n, frame in rig.frames.items()}
        rig.field.advance(1)
        rig.monitor.update(rig.field.now, frames)
    assert rig.found is None


def test_ubica_aunque_falte_una_estacion(rig):
    rig.field.command('fault', station=3, fault='offline')
    rig.watch(30)
    rig.leak(63.4, 15)
    rig.watch(60)
    assert abs(rig.found.origin.km - 63.4) <= rig.found.origin.margin < 1.5


def test_parar_la_bomba_no_hace_olvidar_la_fuga(rig):
    """Es lo primero que hace un operador cuando suena la alarma."""
    rig.leak(63.4, 15)
    rig.watch(40)
    rig.field.command('stop')
    for _ in range(1200):
        rig.watch(1)
        assert abs(rig.found.origin.km - 63.4) < 1
    assert rig.found.confirmed


def test_la_fuga_puede_cambiar_de_lugar(rig):
    rig.leak(63.4, 15)
    rig.watch(300)
    rig.leak(20, 15)
    rig.watch(300)
    assert abs(rig.found.origin.km - 20) <= rig.found.origin.margin < 1


# ── Lo que no es una fuga ───────────────────────────────────

STUCK = {'station': 3, 'fault': 'frozen'}
CUT = {'station': 4, 'fault': 'broken'}
STORIES = {
    'parar y arrancar': [('stop', {}), ('run', {})],
    'cerrar y abrir la terminal': [('valve', {'opening': 0}), ('valve', {'opening': 1})],
    'estrangular la terminal': [('valve', {'opening': 0.5}), ('valve', {'opening': 1})],
    'cerrar la terminal hasta que salte la protección': [('valve', {'opening': 0}), None, ('run', {})],
    'sensor clavado': [('fault', STUCK), ('fault', {**STUCK, 'on': False})],
    'cable cortado': [('fault', CUT), ('fault', {**CUT, 'on': False})],
}


@pytest.mark.parametrize('story', STORIES)
def test_una_maniobra_o_una_falla_no_es_una_fuga(rig, story):
    for order in STORIES[story]:
        if order:
            rig.field.command(order[0], **order[1])
        for _ in range(900):
            rig.watch(1)
            assert rig.found is None


def test_bajar_la_bomba_no_es_una_fuga(make_rig):
    rig = make_rig(5)
    for speed in (0.8, 1.0):
        rig.field.pump_target = speed
        for _ in range(900):
            rig.watch(1)
            assert rig.found is None
