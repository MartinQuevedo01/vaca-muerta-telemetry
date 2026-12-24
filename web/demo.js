// El tablero sin servidor: el mismo Python corre en un hilo aparte del navegador.
export function connect(onState) {
    const worker = new Worker('worker.js', { type: 'module' });
    const waiting = new Map();
    let next = 0;
    const ask = (method, ...values) => new Promise((resolve, reject) => {
        waiting.set(++next, { resolve, reject });
        worker.postMessage({ id: next, method, values });
    });
    return new Promise((resolve, reject) => {
        worker.onerror = event => reject(new Error(event.message));
        worker.onmessage = ({ data }) => {
            if (data.state) return onState(data.state, data.rows);
            if (data.line) {
                return resolve({
                    line: data.line,
                    command: body => ask('command', JSON.stringify(body)),
                    acknowledge: alarm => ask('acknowledge', alarm, 'demo'),
                    trend: async (tag, minutes, points) => JSON.parse(await ask('trend', tag, minutes, points)),
                    setSpeed: speed => worker.postMessage({ speed }),
                    pause: paused => worker.postMessage({ paused }),
                });
            }
            const { resolve: done, reject: fail } = waiting.get(data.id);
            waiting.delete(data.id);
            return data.error ? fail(new Error(data.error)) : done(data.value);
        };
    });
}
