// El perfil del ducto: energía y terreno arriba, y abajo la historia de los últimos segundos.
// Esa parte se lee como una sección sísmica: las distancias a lo ancho, el tiempo hacia abajo.
import { number, post, time } from './text.js';

const SECONDS = 110;
const HOLD = 75;              // segundos después de una fuga en que la imagen se queda quieta, para mirarla
const COMPARE = 2;            // segundos entre las dos presiones que se restan
const css = getComputedStyle(document.documentElement);
const color = name => css.getPropertyValue(`--${name}`).trim();

export class Profile {
    constructor(canvas, line) {
        this.canvas = canvas;
        this.context = canvas.getContext('2d');
        this.line = line;
        this.rows = [];       // energía en todo el caño, una fila por segundo; la más nueva primero
        this.latest = null;   // la última fila que llegó
        this.state = null;
        this.held = null;     // la imagen de la última fuga: { now, rows }
        this.hover = null;
        this.gain = 1;
        this.section = document.createElement('canvas');
        this.colors = Object.fromEntries(['ground', 'light', 'rule', 'soft', 'ink', 'alarm-1'].map(n => [n, color(n)]));
        new ResizeObserver(() => this.draw()).observe(canvas);
    }

    push(state, rows) {
        const jump = state.now - this.state?.now > (rows.length + 5) * 1000;  // se cortó, o el tiempo dio un salto
        if (jump) this.rows = [];
        this.state = state;
        for (const row of rows) this.rows.unshift(row);
        this.latest = this.rows[0] ?? this.latest;
        this.rows.length = Math.min(this.rows.length, SECONDS + COMPARE);
        const leak = state.alarms.find(a => a.kind === 'leak' && a.state !== 'cleared');
        if (!leak || leak.started !== this.held?.started && this.held || state.waves_paused) this.held = null;
        if (!this.held && leak?.margin < 5 && !state.waves_paused && state.now - leak.started > HOLD * 1000 && state.now - leak.started < SECONDS * 1000) {
            this.held = { now: state.now, rows: [...this.rows], started: leak.started };
        }
        this.draw();
    }

    measure() {
        const root = parseFloat(getComputedStyle(document.documentElement).fontSize);
        const size = name => parseFloat(css.getPropertyValue(`--${name}`)) * root;
        const width = this.canvas.clientWidth, height = this.canvas.clientHeight;
        return { width, height, left: size('left'), right: width - size('right'), split: Math.round(height * 0.5), root };
    }

    /** Progresiva que corresponde a una posición horizontal, de a 250 metros. */
    kmAt(x) {
        const { left, right } = this.measure();
        const km = (x - left) / (right - left) * this.line.length;
        return Math.min(Math.max(Math.round(km * 4) / 4, 0.25), this.line.length - 0.25);
    }

    at(list, km) {
        return list[Math.round(km / this.line.length * (list.length - 1))];
    }

    pressureAt(km) {
        return (this.at(this.latest, km) - this.at(this.line.ground, km)) / this.line.head_per_bar;
    }

    draw() {
        const { width, height, left, right, split, root } = this.measure();
        if (!width) return;
        const scale = window.devicePixelRatio || 1;
        if (this.canvas.width !== Math.round(width * scale) || this.canvas.height !== Math.round(height * scale)) {
            this.canvas.width = Math.round(width * scale);
            this.canvas.height = Math.round(height * scale);
        }
        const c = this.context;
        c.setTransform(scale, 0, 0, scale, 0, 0);
        c.clearRect(0, 0, width, height);
        const { line, colors, state } = this;
        const x = km => left + (right - left) * km / line.length;
        const small = `${root * 0.8125}px B612, sans-serif`;
        const [low, high] = [250, 1530];
        const y = head => split - (head - low) / (high - low) * (split - root);
        const trace = (list, map) => list.forEach((value, i) => c.lineTo(x(i / (list.length - 1) * line.length), map(value)));

        // La presión es la distancia entre el terreno y la línea de energía
        if (this.latest) {
            c.beginPath();
            trace(this.latest, y);
            for (let i = line.ground.length - 1; i >= 0; i--) c.lineTo(x(i / (line.ground.length - 1) * line.length), y(line.ground[i]));
            c.fillStyle = colors.light;
            c.fill();
        }
        c.setLineDash([6, 5]);
        c.lineWidth = 1;
        c.strokeStyle = colors.soft;
        c.beginPath();
        trace(line.ground.map(z => z + line.maop * line.head_per_bar), y);
        c.stroke();
        c.setLineDash([]);

        this.drawSection(x(0), split, x(line.length) - x(0), height - split);
        c.beginPath();
        c.moveTo(x(0), split);
        trace(line.ground, y);
        c.lineTo(x(line.length), split);
        c.closePath();
        c.fillStyle = '#98a4a8';
        c.fill();
        c.beginPath();
        trace(line.ground, y);
        c.lineWidth = 3;
        c.strokeStyle = colors.ink;
        c.stroke();

        c.lineWidth = 1;
        c.strokeStyle = colors.soft;
        for (const station of line.stations) {
            c.beginPath();
            c.moveTo(x(station.km), this.latest ? y(this.at(this.latest, station.km)) : y(station.elevation));
            c.lineTo(x(station.km), height);
            c.stroke();
        }
        if (this.latest) {
            c.beginPath();
            trace(this.latest, y);
            c.lineWidth = 2.5;
            c.strokeStyle = colors.ink;
            c.stroke();
        }

        c.font = small;
        c.fillStyle = colors.soft;
        c.textBaseline = 'middle';
        if (left > 5 * root) {
            c.textAlign = 'left';
            c.fillText(this.words.energy, 0, y(this.latest?.[0] ?? 1100));
            c.fillText(this.words.ground, 0, y(line.ground[0]));
            c.fillText(this.words.maop(line.maop), 0, y(line.ground[0] + line.maop * line.head_per_bar));
            const now = this.held?.now ?? state?.now ?? 0;
            for (let t = Math.floor(now / 30000) * 30000; now - t < SECONDS * 1000 && now; t -= 30000) {
                const at = split + (now - t) / 1000 / SECONDS * (height - split);
                if (at > split + root && at < height - root * 0.5) c.fillText(time(t), 0, at);
            }
        }

        if (state) this.drawLeak(x, y, split, height, root);
        if (this.hover != null) {
            c.strokeStyle = colors.ink;
            c.lineWidth = 1;
            c.beginPath();
            c.moveTo(x(this.hover), 0);
            c.lineTo(x(this.hover), split);
            c.stroke();
        }
    }

    /** Cuánto cambió la presión en cada punto y en cada segundo: oscuro si bajó, claro si subió. */
    drawSection(x, y, width, height) {
        const c = this.context, rows = this.held?.rows ?? this.rows, count = rows.length - COMPARE;
        c.fillStyle = '#b5bdc0';
        c.fillRect(x, y, width, height);
        if (count < 1) return;
        const cells = rows[0].length;
        const changes = new Float32Array(cells * count);
        let top = 0;
        for (let row = 0; row < count; row++) {
            const now = rows[row], before = rows[row + COMPARE];
            for (let i = 0; i < cells; i++) {
                const change = changes[row * cells + i] = now[i] - before[i];
                if (Math.abs(change) > top) top = Math.abs(change);
            }
        }
        this.gain = Math.max(top, 0.4, this.gain * 0.97);  // el contraste se acomoda de a poco
        this.section.width = cells;
        this.section.height = SECONDS;
        const target = this.section.getContext('2d'), image = target.createImageData(cells, SECONDS);
        const base = [181, 189, 192], drop = [18, 24, 27], rise = [250, 252, 252];
        for (let i = 0; i < cells * SECONDS; i++) {
            const change = i < changes.length ? changes[i] : 0;
            const strength = Math.min(Math.abs(change) / this.gain, 1) ** 0.6, end = change < 0 ? drop : rise;
            for (let k = 0; k < 3; k++) image.data[i * 4 + k] = base[k] + (end[k] - base[k]) * strength;
            image.data[i * 4 + 3] = 255;
        }
        target.putImageData(image, 0, 0);
        c.drawImage(this.section, x, y, width, height);
    }

    drawLeak(x, y, split, height, root) {
        const c = this.context, { line, colors, state } = this;
        const now = this.held?.now ?? state.now;
        const depth = time => split + (now - time) / 1000 / SECONDS * (height - split);
        const alarm = state.alarms.find(a => a.kind === 'leak' && a.state !== 'cleared');
        const arrivals = state.stations.filter(s => s.arrival && s.arrival <= now && depth(s.arrival) < height)
            .map(s => [x(line.stations.find(t => t.id === s.id).km), depth(s.arrival)]);

        const hole = state.truth?.leak;
        if (hole) {
            c.beginPath();
            c.arc(x(hole.km), y(this.at(line.ground, hole.km)), 6, 0, 7);
            c.fillStyle = colors.light;
            c.fill();
            c.lineWidth = 3;
            c.strokeStyle = colors.ink;
            c.stroke();
        }
        if (alarm?.km != null) {
            const [from, to] = [x(Math.max(alarm.km - alarm.margin, 0)), x(Math.min(alarm.km + alarm.margin, line.length))];
            const precise = alarm.margin < 5;
            c.fillStyle = c.strokeStyle = colors['alarm-1'];
            c.globalAlpha = precise ? 1 : 0.35;
            c.fillRect(from, root * 1.5, Math.max(to - from, 3), split - root * 1.5);
            c.globalAlpha = 1;
            const apex = depth(alarm.started);
            if (precise && apex < height) {  // de cada estación, para atrás, hasta donde se juntan
                c.lineWidth = 2;
                for (const [ax, ay] of arrivals) {
                    c.beginPath();
                    c.moveTo(x(alarm.km), apex);
                    c.lineTo(ax, ay);
                    c.stroke();
                }
            }
            if (precise) {
                c.font = `700 ${root}px B612, sans-serif`;
                const label = post(alarm.km), size = c.measureText(label).width + root;
                const at = Math.min(Math.max(x(alarm.km) - size / 2, 0), x(line.length) + root * 1.5 - size);
                c.fillRect(at, 0, size, root * 1.6);
                c.fillStyle = '#fff';
                c.textAlign = 'left';
                c.textBaseline = 'middle';
                c.fillText(label, at + root / 2, root * 0.84);
            }
        }
        for (const [ax, ay] of arrivals) {
            c.beginPath();
            c.arc(ax, ay, 4.5, 0, 7);
            c.fillStyle = alarm?.km != null ? colors['alarm-1'] : colors.ink;
            c.fill();
            c.lineWidth = 1.5;
            c.strokeStyle = colors.light;
            c.stroke();
        }
    }

    setLanguage(language) {
        this.words = language === 'es'
            ? { energy: 'Presión', ground: 'Terreno', maop: bar => `Tope ${number(bar)} bar` }
            : { energy: 'Pressure', ground: 'Ground', maop: bar => `Limit ${number(bar)} bar` };
        this.draw();
    }
}
