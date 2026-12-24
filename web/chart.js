// Un gráfico de línea en el tiempo, con la banda entre mínimo y máximo si la hay.
import { number, time } from './text.js';

const css = getComputedStyle(document.documentElement);
const color = name => css.getPropertyValue(`--${name}`).trim();

export class Chart {
    /** `points`: [hora, valor] o [hora, mínimo, promedio, máximo]. */
    constructor(canvas, { digits = 1, unit = '', floor = 1 } = {}) {
        Object.assign(this, { canvas, digits, unit, floor, points: [], limit: null, hover: null });
        this.context = canvas.getContext('2d');
        canvas.addEventListener('pointermove', event => { this.hover = event.offsetX; this.draw(); });
        canvas.addEventListener('pointerleave', () => { this.hover = null; this.draw(); });
        new ResizeObserver(() => this.draw()).observe(canvas);
    }

    set(points, { limit = null, zero = false, minutes }) {
        Object.assign(this, { points, limit, zero, minutes });
        this.draw();
    }

    draw() {
        const { canvas, context: c, points } = this;
        const width = canvas.clientWidth, height = canvas.clientHeight, scale = window.devicePixelRatio || 1;
        if (!width) return;
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
        c.setTransform(scale, 0, 0, scale, 0, 0);
        if (!points.length) return;
        const root = parseFloat(getComputedStyle(document.documentElement).fontSize);
        c.font = `${root * 0.8125}px B612, sans-serif`;
        const middle = p => p.length > 2 ? p[2] : p[1], lowest = p => p[1], highest = p => p.length > 2 ? p[3] : p[1];

        let low = this.zero ? 0 : Math.min(...points.map(lowest)), high = Math.max(...points.map(highest), this.limit?.value ?? -Infinity);
        if (high - low < this.floor) {
            const center = (high + low) / 2;
            [low, high] = this.zero ? [0, this.floor] : [center - this.floor / 2, center + this.floor / 2];
        }
        const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100].find(s => (high - low) / s <= 4) ?? 200;
        low = Math.floor(low / step) * step;
        high = Math.ceil(high / step + 0.15) * step;
        const left = root * 3, bottom = height - root * 1.5, end = points.at(-1)[0];
        const start = Math.max(end - this.minutes * 60000, Math.min(points[0][0], end - 120000));  // sin hueco al arrancar
        const x = t => left + (width - left) * (t - start) / (end - start), y = v => bottom - (bottom - 4) * (v - low) / (high - low);

        c.textBaseline = 'middle';
        c.textAlign = 'right';
        c.lineWidth = 1;
        for (let v = low; v <= high + step / 2; v += step) {
            c.fillStyle = color('soft');
            c.fillText(number(v, step < 1 ? 1 : 0), left - 8, Math.max(y(v), root * 0.5));
            c.strokeStyle = '#a9b3b7';
            c.beginPath();
            c.moveTo(left, y(v));
            c.lineTo(width, y(v));
            c.stroke();
        }
        c.fillStyle = color('soft');
        c.textAlign = 'left';
        c.fillText(time(start), left, height - root * 0.5);
        c.textAlign = 'right';
        c.fillText(time(end), width, height - root * 0.5);

        c.save();
        c.beginPath();
        c.rect(left, 0, width - left, bottom + 2);
        c.clip();
        if (points[0].length > 2) {
            c.beginPath();
            points.forEach(p => c.lineTo(x(p[0]), y(p[3])));
            [...points].reverse().forEach(p => c.lineTo(x(p[0]), y(p[1])));
            c.fillStyle = '#9ca7ab';
            c.fill();
        }
        c.beginPath();
        points.forEach(p => c.lineTo(x(p[0]), y(middle(p))));
        c.lineWidth = 2;
        c.lineJoin = 'round';
        c.strokeStyle = color('ink');
        c.stroke();
        c.restore();

        if (this.limit) {
            c.setLineDash([6, 5]);
            c.strokeStyle = color('ink');
            c.lineWidth = 1;
            c.beginPath();
            c.moveTo(left, y(this.limit.value));
            c.lineTo(width, y(this.limit.value));
            c.stroke();
            c.setLineDash([]);
            c.fillStyle = color('ink');
            c.textAlign = 'left';
            c.textBaseline = 'alphabetic';
            c.fillText(this.limit.label, left + 6, y(this.limit.value) - 5);
        }
        if (this.hover > left) {
            const when = start + (this.hover - left) / (width - left) * (end - start);
            const near = points.reduce((a, b) => Math.abs(b[0] - when) < Math.abs(a[0] - when) ? b : a);
            const label = `${time(near[0])}   ${number(middle(near), this.digits)} ${this.unit}`, size = c.measureText(label).width + 16;
            c.fillStyle = color('ink');
            c.fillRect(x(near[0]) - 0.5, 0, 1, bottom);
            c.beginPath();
            c.arc(x(near[0]), y(middle(near)), 4, 0, 7);
            c.fill();
            const box = Math.min(Math.max(x(near[0]) - size / 2, left), width - size);
            c.fillRect(box, 0, size, root * 1.6);
            c.fillStyle = color('light');
            c.textAlign = 'left';
            c.textBaseline = 'middle';
            c.fillText(label, box + 8, root * 0.82);
        }
    }
}
