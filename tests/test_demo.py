import json

from telemetry.demo import Demo


def test_la_demo_cuenta_la_misma_historia():
    demo = Demo(1_800_000_000_000, seed=3)
    state = json.loads(demo.advance(10))
    assert len(state['rows']) == 10 and len(state['rows'][0]) == 481
    demo.command('{"name": "leak", "km": 63.4, "millimeters": 15}')
    state = json.loads(demo.advance(60))
    assert abs(state['alarms'][0]['km'] - 63.4) < state['alarms'][0]['margin']
    assert demo.acknowledge('LDS.leak', 'demo') and not demo.acknowledge('LDS.leak', 'demo')


def test_mover_la_fuga_la_encuentra_en_el_lugar_nuevo():
    demo = Demo(1_800_000_000_000, seed=3)
    for km in (63.4, 20.0, 104.0):
        demo.command(json.dumps({'name': 'leak', 'km': km, 'millimeters': 15}))
        alarms = [a for a in json.loads(demo.advance(60))['alarms'] if a['state'] == 'unacked' and a['kind'] == 'leak']
        assert abs(alarms[0]['km'] - km) < alarms[0]['margin'] < 1


def test_con_la_terminal_cerrada_no_salta_el_tiempo():
    demo = Demo(1_800_000_000_000, seed=3)
    demo.command('{"name": "valve", "opening": 0}')
    demo.advance(30)
    before = demo.field.now
    demo.command('{"name": "leak", "km": 60, "millimeters": 15}')
    assert demo.field.now == before


def test_la_tendencia_no_pierde_los_picos():
    demo = Demo(1_800_000_000_000, seed=3)
    demo.advance(300)
    points = json.loads(demo.trend('PT-301', 5, 10))
    assert 10 <= len(points) <= 11
    assert all(low <= mean <= high for _, low, mean, high in points)
    assert demo.trend('PT-999', 5, 10) == '[]'
