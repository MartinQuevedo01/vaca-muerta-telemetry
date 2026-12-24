// Abre la demo ya armada en Chrome y le rompe el ducto, antes de publicarla.
import assert from 'node:assert/strict';
import { createReadStream, existsSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const dist = fileURLToPath(new URL('../dist', import.meta.url));
const types = {
    '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
    '.woff2': 'font/woff2', '.wasm': 'application/wasm', '.json': 'application/json',
};

// Se sirve en una subcarpeta, como en GitHub Pages
const server = createServer((request, response) => {
    const path = normalize(new URL(request.url, 'http://x').pathname.replace(/^\/demo\//, '')).replace(/^\.$/, 'index.html');
    if (path.startsWith('..') || !existsSync(join(dist, path))) return response.writeHead(404).end();
    response.writeHead(200, { 'content-type': types[extname(path)] ?? 'application/octet-stream' });
    return createReadStream(join(dist, path)).pipe(response);
}).listen(0, '127.0.0.1');
await new Promise(resolve => server.once('listening', resolve));

const browser = await chromium.launch({ channel: 'chrome', args: ['--no-sandbox'] });
const errors = [];

async function open(options, search = '') {
    const page = await browser.newPage(options);
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => message.type() === 'error' && errors.push(message.text()));
    await page.goto(`http://127.0.0.1:${server.address().port}/demo/${search}`);
    await page.locator('#controls').waitFor({ timeout: 120_000 });
    return page;
}

const headline = (page, pattern, timeout = 60_000) => page.locator('#headline', { hasText: pattern }).waitFor({ timeout });
const kilometers = text => { const [, km, m] = /(\d+)\+(\d+)/.exec(text); return Number(km) + Number(m) / 1000; };

/** Toca el dibujo y espera a que el sistema encuentre la fuga cerca de ahí. */
async function leak(page, share) {
    const box = await page.locator('#profile').boundingBox();
    await page.locator('#profile').click({ position: { x: box.width * share, y: 90 } });
    await headline(page, /^Abriste un agujero/);
    const opened = kilometers(await page.locator('#headline').textContent());
    await headline(page, /^Fuga en/);
    const found = kilometers(await page.locator('#headline').textContent());
    assert.ok(Math.abs(found - opened) < 1, `La abrió en ${opened} y la ubicó en ${found}`);
}

try {
    const page = await open({ viewport: { width: 1366, height: 860 } });
    await headline(page, /^Todo normal/);
    await leak(page, 0.6);
    await leak(page, 0.3);  // la segunda repara la primera
    await page.getByRole('button', { name: 'Reconocer' }).first().click();
    await page.getByText('Reconocida').waitFor();

    await page.getByRole('radio', { name: '60×' }).check({ force: true });
    await page.getByRole('button', { name: 'Reparar fuga' }).click();
    await headline(page, /^Todo normal/);
    await page.getByRole('button', { name: 'Parar la bomba' }).click();
    await headline(page, /^Bomba parada/);
    await page.getByRole('button', { name: 'Arrancar la bomba' }).click();
    await headline(page, /^Todo normal/, 120_000);

    await page.getByRole('button', { name: 'English' }).click();
    await headline(page, /^All normal/);

    const phone = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await leak(phone, 0.5);
    assert.equal(await phone.evaluate(() => document.documentElement.scrollWidth), 390);

    assert.deepEqual(errors, []);
    console.log('La demo funciona.');
} finally {
    await browser.close();
    server.close();
}
