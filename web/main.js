import { Chart } from './chart.js';
import { Profile } from './profile.js';
import { getLanguage, number, parsePost, post, setLanguage, text, time } from './text.js';

const $ = id => document.getElementById(id);
const isDemo = 'demo' in document.documentElement.dataset;
const MINUTES = 10, POINTS = 200;

let source, line, profile, state;
let selected = 3;                  // estación de la tendencia
const missing = [];
const charts = {
    balance: new Chart($('balance'), { unit: 'm³', digits: 2 }),
    trend: new Chart($('trend'), { unit: 'bar', digits: 1, floor: 2 }),
};

const station = id => line.stations.find(s => s.id === id);
const nameOf = tag => station(Number(tag.split('-')[1]?.[0]))?.name;

// ── Qué está pasando, en una frase ──────────────────────────

function reading() {
    const t = text(), hole = state.truth?.leak, first = state.stations[0], last = state.stations.at(-1);
    const leak = state.alarms.find(a => a.kind === 'leak' && a.state !== 'cleared');
    const isOld = hole && leak?.started < hole.since - 5000;  // la alarma es de una fuga anterior
    const unreliable = state.stations.filter(s => s.quality !== 'good').map(s => station(s.id).name);

    if (leak && !isOld) {
        if (state.truth && !hole) return [t.repaired, t.repairedDetail];
        if (leak.km == null) return [t.leakSomewhere(leak.rate), t.leakSomewhereDetail, true];
        const detail = [], isPrecise = leak.margin < 5;
        if (isPrecise) detail.push(t.margin(leak.margin));
        if (hole && leak.raised >= hole.since) {
            detail.push(t.found((leak.raised - hole.since) / 1000, isPrecise ? Math.abs(leak.km - hole.km) : null));
        }
        if (!leak.confirmed) detail.push(t.unconfirmed);
        const rate = leak.confirmed ? leak.rate : null;
        if (isPrecise) return [t.leakAt(leak.km, rate), detail.join(' '), true];
        const [a, b] = [...line.stations].sort((p, q) => Math.abs(p.km - leak.km) - Math.abs(q.km - leak.km)).slice(0, 2)
            .sort((p, q) => p.km - q.km);
        return [t.leakBetween(a.name, b.name, rate), detail.join(' '), true];
    }
    if (hole) {  // en dos minutos la onda ya pasó por todas las estaciones
        const isFaint = state.now - hole.since > 120_000;
        return [t.hidden(hole.millimeters, hole.km), (isFaint ? t.faintDetail : t.hiddenDetail)(hole.flow)];
    }
    if (state.truth?.starting) return [t.starting, t.startingDetail];
    if (state.stopped) return state.truth?.tripped ? [t.tripped, t.trippedDetail] : [t.stopped, t.stoppedDetail];
    if (state.truth?.valve_target < 0.05) return [t.closed, t.closedDetail];
    if (state.balance.moving) return [t.settling(first.flow ?? 0, last.flow ?? 0), t.settlingDetail];
    if (unreliable.length) return [t.fallback(unreliable.join(', '), unreliable.length > 1), t.fallbackDetail];
    return [t.normal(first.flow ?? 0, last.flow ?? 0), t.normalDetail];
}

function put(element, value) {
    if (element.textContent !== value) element.textContent = value;
}

function showReading() {
    const [headline, detail, urgent = false] = reading();
    put($('headline'), headline);
    put($('detail'), detail);
    $('mark').hidden = !urgent;
}

// ── La tabla debajo del perfil ──────────────────────────────

function buildTable() {
    const table = $('readings');
    table.replaceChildren(document.createElement('tbody'));
    for (const row of ['post', 'station', 'elevation', 'pressure', 'flow', 'arrival']) {
        const tr = table.firstChild.insertRow();
        tr.className = row;
        tr.setAttribute('role', 'row');
        const th = tr.appendChild(document.createElement('th'));
        th.scope = 'row';
        th.setAttribute('role', 'rowheader');
        th.dataset.row = row;
        for (const s of line.stations) {
            const td = tr.insertCell();
            td.setAttribute('role', 'cell');
            td.style.setProperty('--at', s.km / line.length);
            td.dataset.station = s.id;
            if (s === line.stations[0]) td.className = 'edge-left';
            if (s === line.stations.at(-1)) td.className = 'edge-right';
            if (row === 'post') td.textContent = post(s.km);
            if (row === 'elevation') td.textContent = s.elevation;
            if (row === 'station') {
                const button = td.appendChild(document.createElement('button'));
                button.type = 'button';
                button.textContent = s.name;
                button.onclick = () => { selected = s.id; labelTrend(); refreshTrend(); };
            }
        }
    }
}

const cell = (row, id) => $('readings').querySelector(`.${row} [data-station="${id}"]`);

function showTable() {
    const t = text(), times = state.stations.map(s => s.arrival).filter(Boolean), start = Math.min(...times);
    for (const s of state.stations) {
        const good = s.quality === 'good', pressure = cell('pressure', s.id);
        put(pressure, good ? number(s.pressure, 1) : t.quality[s.quality]);
        pressure.classList.toggle('bad', !good);
        put(cell('flow', s.id), s.flow == null ? '' : number(s.flow));
        put(cell('arrival', s.id), !s.arrival ? '' : s.arrival === start ? t.first : t.seconds((s.arrival - start) / 1000));
    }
}

// ── Alarmas ─────────────────────────────────────────────────

function showAlarms() {
    const t = text(), list = $('alarms');
    $('no-alarms').hidden = state.alarms.length > 0;
    const signature = JSON.stringify([getLanguage(), state.alarms.map(a => [a.id, a.state, a.km, Math.round(a.rate ?? 0)])]);
    if (list.dataset.signature === signature) return;  // no se redibuja si no cambió: se perdería el foco
    list.dataset.signature = signature;
    list.replaceChildren(...state.alarms.map(alarm => {
        const item = document.createElement('li'), mark = document.createElement('span'), what = document.createElement('strong');
        const when = document.createElement('time');
        item.className = alarm.state;
        mark.className = `priority p${alarm.priority}`;
        mark.textContent = alarm.priority;
        what.textContent = t.alarm[alarm.kind](alarm, nameOf(alarm.tag));
        when.textContent = time(alarm.raised) + (alarm.state === 'cleared' ? `, ${t.cleared.toLowerCase()}` : '');
        item.append(mark, what, when);
        if (alarm.state === 'acked') {
            const done = item.appendChild(document.createElement('span'));
            done.className = 'state';
            done.textContent = t.acked;
        } else {
            const button = item.appendChild(document.createElement('button'));
            button.type = 'button';
            button.textContent = t.acknowledge;
            button.onclick = () => source.acknowledge(alarm.id);
        }
        return item;
    }));
}

// ── Gráficos ────────────────────────────────────────────────

function showBalance() {
    const t = text(), { available, limit } = state.balance;
    put($('balance-note'), available ? t.balanceNote(limit) : t.balanceOff);
    if (missing.length && missing.at(-1)[0] >= state.now) return;
    missing.push([state.now, Math.max(state.balance.missing, 0)]);
    while (state.now - missing[0][0] > MINUTES * 60000) missing.shift();
    charts.balance.set(missing, { limit: { value: limit, label: t.limit }, zero: true, minutes: MINUTES });
}

async function refreshTrend() {
    const points = await source.trend(station(selected).pressure_tag, MINUTES, POINTS);
    charts.trend.set(points, { minutes: MINUTES });
}

function labelTrend() {
    put($('trend-title'), text().trend(station(selected).name));
    for (const button of $('readings').querySelectorAll('button')) {
        button.setAttribute('aria-pressed', Number(button.parentNode.dataset.station) === selected);
    }
}

// ── Controles ───────────────────────────────────────────────

function openLeak(place) {
    const km = Math.round(place * 4) / 4;  // el modelo tiene un punto cada 250 metros
    if (!(km > 0 && km < line.length)) return $('place').focus();
    $('place').value = post(km);
    if (state.truth.leak) {
        put($('headline'), text().movingLeak);
        put($('detail'), '');
        $('mark').hidden = true;
    }
    source.command({ name: 'leak', km, millimeters: Number($('size').value) });
}

function showControls() {
    const t = text(), truth = state.truth;
    $('controls').hidden = !truth;
    if (!truth) return;
    put($('open'), truth.leak ? t.repair : t.open);
    put($('cause'), Object.keys(truth.faults).length ? t.fix : t.cause);
    put($('pump'), truth.pump_target > 0.5 || truth.starting ? t.stopPump : t.startPump);
    put($('valve'), truth.valve_target > 0.5 ? t.closeValve : t.openValve);
}

function wireControls() {
    const canvas = $('profile'), hint = $('hint');
    $('leak').onsubmit = event => {
        event.preventDefault();
        if (!state.truth.leak) return openLeak(parsePost($('place').value));
        source.command({ name: 'repair' });
    };
    $('pump').onclick = () => source.command({ name: state.truth.pump_target > 0.5 || state.truth.starting ? 'stop' : 'run' });
    $('valve').onclick = () => source.command({ name: 'valve', opening: state.truth.valve_target > 0.5 ? 0 : 1 });
    $('fault').onsubmit = event => {
        event.preventDefault();
        const faults = Object.entries(state.truth.faults);
        if (!faults.length) source.command({ name: 'fault', station: Number($('fault-station').value), fault: $('fault-kind').value });
        for (const [id, fault] of faults) source.command({ name: 'fault', station: Number(id), fault, on: false });
    };
    const leave = () => { profile.hover = null; hint.hidden = true; profile.draw(); };
    canvas.onclick = event => {
        leave();
        if (state?.truth) openLeak(profile.kmAt(event.offsetX));
    };
    canvas.onpointermove = event => {
        if (!profile.latest || event.pointerType === 'touch') return;
        const km = profile.hover = profile.kmAt(event.offsetX);
        hint.hidden = false;
        put(hint, text().hint(km, profile.at(line.ground, km), profile.pressureAt(km)));
        hint.style.left = `${Math.min(Math.max(event.offsetX - hint.offsetWidth / 2, 0), canvas.clientWidth - hint.offsetWidth)}px`;
        profile.draw();
    };
    canvas.onpointerleave = leave;
    for (const input of document.querySelectorAll('[name=speed]')) input.onchange = () => source.setSpeed(Number(input.value));
}

// ── Idioma ──────────────────────────────────────────────────

function translate(value) {
    setLanguage(value);
    const t = text();
    document.documentElement.lang = value;
    document.title = t.title;
    $('language').textContent = t.other;
    $('language').lang = value === 'es' ? 'en' : 'es';
    for (const element of document.querySelectorAll('[data-text]')) element.textContent = t[element.dataset.text];
    if (!line) return put($('headline'), t.loading);
    for (const th of $('readings').querySelectorAll('th')) th.textContent = t.rows[th.dataset.row];
    $('fault-station').replaceChildren(...line.stations.map(s => new Option(s.name, s.id, false, s.id === 2)));
    $('fault-kind').replaceChildren(...Object.entries(t.faults).map(([key, label]) => new Option(label, key)));
    profile.setLanguage(value);
    labelTrend();
    if (state) show();
}

$('language').onclick = () => {
    const value = getLanguage() === 'es' ? 'en' : 'es';
    history.replaceState(null, '', value === 'es' ? location.pathname : '?lang=en');
    translate(value);
};

// ── Arranque ────────────────────────────────────────────────

function show() {
    put($('clock'), time(state.now));
    showReading();
    showTable();
    showAlarms();
    showBalance();
    showControls();
}

function update(next, rows) {
    state = next;
    if (!profile) return;
    profile.push(state, rows);
    show();
}

translate(new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'es');
try {
    const { connect } = await import(isDemo ? './demo.js' : './server.js');
    source = await connect(update, () => put($('headline'), text().lost));
    line = source.line;
    profile = new Profile($('profile'), line);
    buildTable();
    translate(getLanguage());
    wireControls();
    $('speed').hidden = !source.setSpeed;
    refreshTrend();
    setInterval(refreshTrend, 2000);
} catch (error) {
    console.error(error);
    put($('headline'), text().failed);
}
