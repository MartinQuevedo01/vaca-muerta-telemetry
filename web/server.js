// El tablero conectado al servidor: estado por WebSocket, lo demás por HTTP.
export async function connect(onState, onLost) {
    const line = await (await fetch('api/line')).json();
    const send = (path, body) => fetch(path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    let last = 0;
    function open() {
        const socket = new WebSocket(new URL('api/live', location.href.replace(/^http/, 'ws')));
        socket.onmessage = event => {
            const state = JSON.parse(event.data), head = state.truth?.head;
            onState(state, head && state.truth.time > last ? [head] : []);
            last = state.truth?.time ?? last;
        };
        socket.onclose = () => { onLost(); setTimeout(open, 2000); };
    }
    open();
    return {
        line,
        command: body => send('api/field', body),
        acknowledge: alarm => send(`api/alarms/${encodeURIComponent(alarm)}/ack`, { who: 'tablero' }),
        trend: async (tag, minutes, points) => (await fetch(`api/trends/${tag}?minutes=${minutes}&points=${points}`)).json(),
    };
}
