// Todo lo que lee una persona, en los dos idiomas. Python manda códigos y números.
const formats = {
    es: digits => new Intl.NumberFormat('es-AR', { minimumFractionDigits: digits, maximumFractionDigits: digits }),
    en: digits => new Intl.NumberFormat('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits }),
};

let language = 'es';
export const setLanguage = value => { language = value; };
export const getLanguage = () => language;
export const number = (value, digits = 0) => formats[language](digits).format(value);
export const time = ms => new Date(ms).toLocaleTimeString('es-AR', { hour12: false });

/** 63.45 → 63+450, como se escriben las progresivas en un plano. */
export function post(km) {
    const meters = Math.round(km * 1000);
    return `${Math.floor(meters / 1000)}+${String(meters % 1000).padStart(3, '0')}`;
}

export function parsePost(text) {
    const match = /^\s*(\d{1,3})\s*\+\s*(\d{1,3})\s*$/.exec(text);
    return match ? Number(match[1]) + Number(match[2].padEnd(3, '0')) / 1000 : Number(text.replace(',', '.'));
}

const distance = {
    es: km => km < 1 ? `${number(Math.round(km * 20) * 50)} metros` : `${number(km, km < 10 ? 1 : 0)} km`,
    en: km => km < 1 ? `${number(Math.round(km * 20) * 50)} meters` : `${number(km, km < 10 ? 1 : 0)} km`,
};
const duration = {
    es: s => s < 100 ? `${Math.round(s)} segundos` : `${Math.round(s / 60)} minutos`,
    en: s => s < 100 ? `${Math.round(s)} seconds` : `${Math.round(s / 60)} minutes`,
};

const es = {
    title: 'Ducto Norte: telemetría y detección de fugas',
    other: 'English',
    loading: 'Cargando el ducto…',
    failed: 'No se pudo cargar el ducto. Actualizá la página.',
    lost: 'Se cortó la conexión con el servidor. Reintentando…',
    speed: 'Velocidad',
    hole: 'Agujero de',
    at: 'en',
    open: 'Abrir fuga',
    repair: 'Reparar fuga',
    fault: 'Dejar',
    cause: 'Provocar',
    fix: 'Arreglar',
    faults: { offline: 'sin comunicación', broken: 'con el sensor cortado', frozen: 'con el sensor clavado' },
    stopPump: 'Parar la bomba',
    startPump: 'Arrancar la bomba',
    closeValve: 'Cerrar la terminal',
    openValve: 'Abrir la terminal',
    caption: 'Arriba, el ducto de punta a punta: la altura de la franja clara es la presión. Abajo, los últimos segundos: cada línea oscura es una caída de presión que viaja por el caño a 1.150 metros por segundo. El sistema no ve este dibujo. Solo conoce lo que miden las seis estaciones, y por la hora a la que la caída llega a cada una calcula de dónde salió.',
    alarms: 'Alarmas',
    noAlarms: 'Ninguna. Lo normal en una sala de control.',
    acknowledge: 'Reconocer',
    acked: 'Reconocida',
    cleared: 'Ya pasó',
    balance: 'Crudo que falta',
    balanceNote: limit => `Entró, no salió y tampoco está comprimido en el caño. La alarma suena a los ${number(limit, 1)} m³.`,
    balanceOff: 'Sin balance: falta la lectura de un caudalímetro.',
    limit: 'Alarma',
    trend: name => `Presión en ${name}`,
    trendNote: 'En bar, los últimos diez minutos. Para ver otra estación, tocá su nombre.',
    about: 'El ducto es ficticio y los datos son simulados.',
    code: 'Cómo funciona y código',
    rows: { post: 'Progresiva', station: 'Estación', elevation: 'Cota, m', pressure: 'Presión, bar', flow: 'Caudal, m³/h', arrival: 'Llegó la onda' },
    quality: { offline: 'no contesta', broken: 'sin señal', frozen: 'clavado' },
    first: 'primero',
    seconds: s => `+${number(s, 1)} s`,
    hint: (km, elevation, bar) => `${post(km)}, cota ${number(elevation)} m, ${number(bar, 1)} bar`,

    normal: (flowIn, flowOut) => `Todo normal: entran ${number(flowIn)} m³/h y salen ${number(flowOut)}`,
    normalDetail: 'Tocá el dibujo para abrirle una fuga al ducto, y mirá si el sistema la encuentra.',
    movingLeak: 'Reparando la fuga anterior…',
    hidden: (size, km) => `Abriste un agujero de ${size} mm en ${post(km)}`,
    hiddenDetail: flow => `Pierde ${number(flow)} m³/h y el centro de control todavía no lo sabe.`,
    faintDetail: flow => `Pierde ${number(flow)} m³/h. La onda fue tan débil que se perdió en el ruido de los sensores. Queda el balance, que con una fuga así puede tardar una hora o no verla.`,
    leakAt: (km, rate) => rate ? `Fuga en ${post(km)}: pierde unos ${number(rate)} m³/h` : `Fuga en la progresiva ${post(km)}`,
    leakBetween: (a, b, rate) => `Fuga entre ${a} y ${b}${rate ? `: pierde unos ${number(rate)} m³/h` : ''}`,
    leakSomewhere: rate => `Falta crudo: hay una fuga de unos ${number(rate)} m³/h`,
    leakSomewhereDetail: 'La delató el balance. Su onda es tan débil que se pierde en el ruido de los sensores, así que no se sabe dónde está.',
    margin: margin => `Con un margen de ${distance.es(margin)}.`,
    found: (seconds, error) => `La encontró en ${duration.es(seconds)}${error == null ? '' : error < 0.05 ? ', justo donde la abriste' : `, a ${distance.es(error)} de donde la abriste`}.`,
    unconfirmed: 'Falta que el balance confirme cuánto pierde.',
    stopped: 'Bomba parada: el ducto quedó lleno y a presión',
    stoppedDetail: 'Con la línea quieta las ondas rebotan de una punta a la otra, así que solo vigila el balance.',
    closed: 'La terminal está cerrada y la bomba sigue empujando',
    closedDetail: 'La presión sube por todo el ducto. Si la cabecera llega a 72 bar, la protección para la bomba sola.',
    tripped: 'La protección paró la bomba: la cabecera llegó a 72 bar',
    trippedDetail: 'Ese corte lo hace el equipo de la estación, sin esperar al centro de control. Para seguir, arrancá la bomba.',
    starting: 'La terminal se abre, y la bomba espera para arrancar',
    startingDetail: 'La presión de la cabecera tiene que bajar de 65 bar. El alivio viaja por el caño y tarda casi dos minutos en llegar.',
    settling: (flowIn, flowOut) => `La línea se acomoda: entran ${number(flowIn)} m³/h y salen ${number(flowOut)}`,
    settlingDetail: 'Después de una maniobra la presión tarda unos minutos en estabilizarse. Mientras tanto, el balance tolera una diferencia más grande.',
    repaired: 'Reparaste la fuga',
    repairedDetail: 'El sistema la da por cerrada cuando el balance deja de perder.',
    fallback: (names, many) => `${names} ${many ? 'no dan' : 'no da'} una lectura confiable`,
    fallbackDetail: 'El sistema dejó de usar ese dato y sigue vigilando con las otras estaciones.',

    alarm: {
        leak: a => a.km == null ? `Fuga de unos ${number(a.rate)} m³/h, sin ubicar` : `Fuga en ${post(a.km)}, con un margen de ${distance.es(a.margin)}`,
        pressure_max: (a, name) => `Presión al límite en ${name}: ${number(a.value, 1)} bar`,
        pressure_high: (a, name) => `Presión alta en ${name}: ${number(a.value, 1)} bar`,
        pressure_low: (a, name) => `Presión baja en ${name}: ${number(a.value, 1)} bar`,
        flow_low: (a, name) => `Caudal bajo en ${name}: ${number(a.value)} m³/h`,
        offline: (a, name) => `${name} no contesta`,
        broken: (a, name) => `Sensor de presión sin señal en ${name}`,
        frozen: (a, name) => `Sensor de presión clavado en ${name}`,
        link: () => 'No llega ningún dato del campo',
    },
};

const en = {
    title: 'Ducto Norte: pipeline telemetry and leak detection',
    other: 'Español',
    loading: 'Loading the pipeline…',
    failed: 'The pipeline could not be loaded. Refresh the page.',
    lost: 'Lost the connection to the server. Retrying…',
    speed: 'Speed',
    hole: 'Hole of',
    at: 'at',
    open: 'Open leak',
    repair: 'Repair leak',
    fault: 'Leave',
    cause: 'Cause it',
    fix: 'Fix',
    faults: { offline: 'offline', broken: 'with a cut sensor', frozen: 'with a stuck sensor' },
    stopPump: 'Stop the pump',
    startPump: 'Start the pump',
    closeValve: 'Close the terminal',
    openValve: 'Open the terminal',
    caption: 'Top: the pipeline from end to end; the height of the light band is the pressure. Bottom: the last few seconds. Each dark line is a pressure drop traveling through the pipe at 1,150 meters per second. The system can’t see this drawing. It only knows what the six stations measure, and from the time the drop reaches each one it works out where it came from.',
    alarms: 'Alarms',
    noAlarms: 'None. Business as usual in a control room.',
    acknowledge: 'Acknowledge',
    acked: 'Acknowledged',
    cleared: 'Cleared',
    balance: 'Missing crude',
    balanceNote: limit => `It came in, didn’t go out, and isn’t packed in the pipe either. The alarm goes off at ${number(limit, 1)} m³.`,
    balanceOff: 'No balance: a flow meter reading is missing.',
    limit: 'Alarm',
    trend: name => `Pressure at ${name}`,
    trendNote: 'In bar, last ten minutes. Pick a station name to see another one.',
    about: 'The pipeline is fictional and the data is simulated.',
    code: 'How it works, and the code',
    rows: { post: 'Chainage', station: 'Station', elevation: 'Elevation, m', pressure: 'Pressure, bar', flow: 'Flow, m³/h', arrival: 'Wave arrived' },
    quality: { offline: 'offline', broken: 'no signal', frozen: 'stuck' },
    first: 'first',
    seconds: s => `+${number(s, 1)} s`,
    hint: (km, elevation, bar) => `${post(km)}, elevation ${number(elevation)} m, ${number(bar, 1)} bar`,

    normal: (flowIn, flowOut) => `All normal: ${number(flowIn)} m³/h in, ${number(flowOut)} out`,
    normalDetail: 'Click the drawing to open a leak in the pipeline, and see if the system finds it.',
    movingLeak: 'Repairing the previous leak…',
    hidden: (size, km) => `You opened a ${size} mm hole at ${post(km)}`,
    hiddenDetail: flow => `It is losing ${number(flow)} m³/h and the control center doesn’t know yet.`,
    faintDetail: flow => `It is losing ${number(flow)} m³/h. The wave was so weak that it got lost in sensor noise. That leaves the balance, which may take an hour with a leak like this, or never see it.`,
    leakAt: (km, rate) => rate ? `Leak at ${post(km)}, losing about ${number(rate)} m³/h` : `Leak at ${post(km)}`,
    leakBetween: (a, b, rate) => `Leak between ${a} and ${b}${rate ? `, losing about ${number(rate)} m³/h` : ''}`,
    leakSomewhere: rate => `Crude is missing: there is a leak of about ${number(rate)} m³/h`,
    leakSomewhereDetail: 'The balance gave it away. Its wave is so weak that it gets lost in sensor noise, so nobody knows where it is.',
    margin: margin => `Give or take ${distance.en(margin)}.`,
    found: (seconds, error) => `Found in ${duration.en(seconds)}${error == null ? '' : error < 0.05 ? ', right where you opened it' : `, ${distance.en(error)} from where you opened it`}.`,
    unconfirmed: 'The balance still has to confirm how much it is losing.',
    stopped: 'Pump stopped: the line is full and under pressure',
    stoppedDetail: 'With the line at rest, waves bounce from end to end, so only the balance is watching.',
    closed: 'The terminal is closed and the pump keeps pushing',
    closedDetail: 'Pressure is rising along the whole line. If it reaches 72 bar at Cabecera, the protection stops the pump on its own.',
    tripped: 'The protection stopped the pump: Cabecera reached 72 bar',
    trippedDetail: 'The station does this by itself, without waiting for the control center. To go on, start the pump.',
    starting: 'The terminal is opening, and the pump is waiting to start',
    startingDetail: 'Pressure at Cabecera has to fall below 65 bar. The relief travels through the pipe and takes almost two minutes to arrive.',
    settling: (flowIn, flowOut) => `The line is settling: ${number(flowIn)} m³/h in, ${number(flowOut)} out`,
    settlingDetail: 'After a maneuver, pressure takes a few minutes to stabilize. Meanwhile, the balance tolerates a larger difference.',
    repaired: 'You repaired the leak',
    repairedDetail: 'The system closes it once the balance stops losing crude.',
    fallback: names => `No reliable reading from ${names}`,
    fallbackDetail: 'The system stopped using that value and keeps watching with the other stations.',

    alarm: {
        leak: a => a.km == null ? `Leak of about ${number(a.rate)} m³/h, not located` : `Leak at ${post(a.km)}, give or take ${distance.en(a.margin)}`,
        pressure_max: (a, name) => `Pressure at its limit at ${name}: ${number(a.value, 1)} bar`,
        pressure_high: (a, name) => `High pressure at ${name}: ${number(a.value, 1)} bar`,
        pressure_low: (a, name) => `Low pressure at ${name}: ${number(a.value, 1)} bar`,
        flow_low: (a, name) => `Low flow at ${name}: ${number(a.value)} m³/h`,
        offline: (a, name) => `${name} is not answering`,
        broken: (a, name) => `No signal from the pressure sensor at ${name}`,
        frozen: (a, name) => `Pressure sensor stuck at ${name}`,
        link: () => 'No data from the field',
    },
};

export const text = () => language === 'es' ? es : en;
