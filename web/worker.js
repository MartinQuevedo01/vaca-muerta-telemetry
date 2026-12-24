// Arranca Python en el navegador y hace avanzar el ducto a la velocidad elegida.
import { loadPyodide } from './pyodide/pyodide.mjs';

const FRAME = 100;  // ms entre actualizaciones de la pantalla
let demo, speed = 10, paused = false, last;

onmessage = ({ data }) => {
    if (data.speed) speed = data.speed;
    if ('paused' in data) paused = data.paused;
    if (!data.method) return;
    try {
        postMessage({ id: data.id, value: demo[data.method](...data.values) });
        if (data.method !== 'trend') show(0);
    } catch (error) {
        postMessage({ id: data.id, error: error.message });
    }
};

function show(seconds) {
    const { rows, ...state } = JSON.parse(demo.advance(seconds));
    postMessage({ state, rows });
}

function tick() {
    const now = performance.now();
    // Si la pestaña estuvo dormida no se recupera el tiempo perdido
    if (!paused) show(Math.min((now - last) / 1000, 0.5) * speed);
    last = now;
    setTimeout(tick, Math.max(FRAME - (performance.now() - now), 10));
}

const python = await loadPyodide({ indexURL: new URL('./pyodide/', import.meta.url).href });
python.unpackArchive(await (await fetch('telemetry.zip')).arrayBuffer(), 'zip');
demo = python.pyimport('telemetry.demo').Demo(Date.now());
postMessage({ line: JSON.parse(demo.line()) });
last = performance.now();
tick();
