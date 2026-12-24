// Arma la demo en dist/: el mismo tablero y el mismo Python, para servirlos como archivos sueltos.
import { execFileSync } from 'node:child_process';
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = path => fileURLToPath(new URL(path, import.meta.url));
const dist = here('../dist');

rmSync(dist, { recursive: true, force: true });
cpSync(here('../web'), dist, { recursive: true });
rmSync(`${dist}/server.js`);

mkdirSync(`${dist}/pyodide`);
for (const file of ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']) {
    cpSync(here(`node_modules/pyodide/${file}`), `${dist}/pyodide/${file}`);
}

const modules = ['__init__', 'alarms', 'demo', 'field', 'hydraulics', 'leaks', 'line', 'monitor', 'registers'];
execFileSync('zip', ['-q', '-X', `${dist}/telemetry.zip`, ...modules.map(name => `telemetry/${name}.py`)], { cwd: here('..') });

// La marca que elige la demo en vez del servidor, y lo que muestran las redes al compartir el enlace
const url = 'https://martinquevedo01.github.io/vaca-muerta-telemetry/';
cpSync(here('../docs/portada.png'), `${dist}/portada.png`);
const page = `${dist}/index.html`;
writeFileSync(page, readFileSync(page, 'utf8')
    .replace('<html lang="es">', '<html lang="es" data-demo>')
    .replace('</head>', `    <meta property="og:title" content="¿Dónde está la fuga?">
    <meta property="og:description" content="Un oleoducto simulado de 120 km que encuentra sus propias fugas. Abrile una y mirá.">
    <meta property="og:type" content="website">
    <meta property="og:url" content="${url}">
    <meta property="og:image" content="${url}portada.png">
    <meta name="twitter:card" content="summary_large_image">
</head>`));
