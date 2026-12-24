# Telemetría de un ducto

Un oleoducto simulado de 120 km con sensores, alarmas y detección de fugas. Si se abre un agujero de 10 mm o más, el sistema lo nota en unos 20 segundos y dice en qué progresiva está, con un error típico de 100 metros.

**[Probar la demo](https://martinquevedo01.github.io/vaca-muerta-telemetry/)** · [Read this in English](README.en.md)

![Tablero con una fuga ubicada: arriba, el perfil del ducto; abajo, la caída de presión viajando hacia las estaciones](docs/tablero.png)

En la demo tocás el dibujo para abrir una fuga y ves si el sistema la encuentra. También podés parar la bomba, cerrar la terminal o dejar una estación sin comunicación. Corre entera en el navegador, con el mismo código Python que usa el servidor.

## Cómo encuentra una fuga

El sistema no sabe lo que pasa dentro del caño. Solo conoce lo que miden seis estaciones, separadas unos 24 km, y usa dos métodos que se complementan:

- **La onda.** Al abrirse una fuga, la presión cae de golpe y esa caída viaja por el caño en las dos direcciones, a 1.150 metros por segundo. Cada estación anota a qué hora la vio pasar, y con las diferencias se calcula de dónde salió. Es rápido y dice dónde, pero no ve las fugas muy chicas.
- **El balance.** Lo que entra tiene que salir, o quedar comprimido en el caño. Si falta crudo y sigue faltando, hay una fuga. Tarda más y no dice dónde, pero confirma lo que mostró la onda y dice cuánto se pierde.

Parar la bomba o mover una válvula también manda ondas. El sistema las descarta porque salen de una punta del ducto, o porque el caudal cambia al revés que con una fuga.

## Resultados

Este comando abre 600 fugas en lugares al azar, prueba 140 maniobras y fallas de sensores, y simula 100 horas de operación normal. Tarda unos diez minutos:

```bash
uv run python -m telemetry.evaluate
```

| Agujero | Pierde | La encuentra en una hora | Primer aviso | La ubica | Error de ubicación | El balance la confirma |
| --- | --- | --- | --- | --- | --- | --- |
| 6 mm | 5 m³/h (0,9 %) | 77 % | 31 min | 4 % | 200 m | 31 min |
| 8 mm | 10 m³/h (1,6 %) | 100 % | 22 s | 65 % | 100 m | 13 min |
| 10 mm | 15 m³/h (2,5 %) | 100 % | 19 s | 99 % | 100 m | 7 min |
| 12 mm | 21 m³/h (3,6 %) | 100 % | 18 s | 100 % | 50 m | 5 min |
| 15 mm | 34 m³/h (5,6 %) | 100 % | 19 s | 100 % | 50 m | 3 min |
| 25 mm | 89 m³/h (14,8 %) | 100 % | 18 s | 100 % | 100 m | 63 s |

Son medianas. No hubo ningún aviso de más. Con agujeros de 10 mm o más, el 95 % de las fugas quedó ubicado a 400 metros o menos.

Los sensores simulados tienen ruido, desvíos y relojes que no coinciden del todo, pero un ducto real es más difícil: el crudo cambia, la temperatura también y las ondas llegan menos limpias. Allá hay que esperar errores más grandes.

## Arquitectura

```mermaid
flowchart LR
    E["Estaciones<br>(simuladas)"] -- Modbus TCP --> C[Colector]
    C -- MQTT --> B[Mosquitto]
    B -- MQTT --> S["Centro de control<br>(FastAPI)"]
    S --> P[(PostgreSQL)]
    S -- WebSocket --> T[Tablero]
```

| Archivo | Qué hace |
| --- | --- |
| [`hydraulics.py`](telemetry/hydraulics.py) | El ducto: flujo transitorio por el método de las características |
| [`field.py`](telemetry/field.py) | Las estaciones: ruido, fallas, protecciones y el detector de saltos de presión |
| [`registers.py`](telemetry/registers.py) | El mapa de registros Modbus |
| [`simulator.py`](telemetry/simulator.py), [`collector.py`](telemetry/collector.py) | El campo contesta por Modbus, el colector lo sondea y publica por MQTT |
| [`leaks.py`](telemetry/leaks.py) | La detección de fugas |
| [`alarms.py`](telemetry/alarms.py), [`monitor.py`](telemetry/monitor.py) | Las alarmas y la vigilancia, una vuelta por segundo |
| [`server.py`](telemetry/server.py), [`storage.py`](telemetry/storage.py) | La API, el WebSocket y el histórico |
| [`web`](web), [`demo`](demo) | El tablero, sin dependencias, y su versión sin servidor |

Algunas decisiones:

- **La hora de la onda la pone la estación.** El centro de control pregunta una vez por segundo, y equivocarse en un segundo es equivocarse en casi 600 metros.
- **Un corte no pierde lecturas.** Si no hay bróker, las guarda el colector. Si se reinicia el servidor, las guarda el bróker. Si alguna llega dos veces, la clave de la tabla la descarta. Una fuga que se abre durante un corte se ubica apenas vuelve el enlace.
- **Una alarma por problema.** Siguen el ciclo de vida de la norma ISA-18.2: las que se resuelven solas esperan a que alguien las vea. Si se corta el enlace suena una, no seis.
- **La vigilancia no espera a nadie.** Una base lenta o un tablero colgado no la demoran.
- **El tablero es gris a propósito.** Como en una sala de control, el color queda para lo que está mal.

## Cómo usarlo

Con Docker, el tablero queda en <http://localhost:8000> y la documentación de la API en <http://localhost:8000/docs>:

```bash
git clone https://github.com/MartinQuevedo01/vaca-muerta-telemetry.git
cd vaca-muerta-telemetry
docker compose up --build
```

Para desarrollar hacen falta [uv](https://docs.astral.sh/uv/) y Node:

```bash
uv run pytest
uv run ruff check .
cd demo && npm ci && npm run build && npm test   # arma la demo en dist/ y la prueba en Chrome
```

Las pruebas del histórico necesitan un PostgreSQL en `TEST_DATABASE_URL`, y las del sistema entero, el compose levantado y `SYSTEM_URL=http://localhost:8000`. En cada cambio, GitHub Actions corre todas: levanta el sistema, abre una fuga, corta el enlace y reinicia el servidor.

## Límites

- El ducto, sus estaciones y los datos son inventados. No representan a ninguna empresa ni instalación.
- El modelo usa un solo crudo a temperatura constante, no contempla que la columna de líquido se separe y admite una fuga por vez, que se abre de golpe.
- Supone que las estaciones tienen la hora sincronizada, por ejemplo con GPS.
- No tiene usuarios ni HTTPS, y por eso el compose solo publica el tablero en la propia máquina.
- Las alarmas activas y lo que el colector no pudo mandar están en memoria. Si se reinicia el servidor, las condiciones se vuelven a evaluar desde cero. El registro de alarmas queda en la base.

Es un proyecto para aprender y mostrar, no un sistema para operar un ducto.

## Fuentes

- Wylie y Streeter, *Fluid Transients in Systems*, para el método de las características.
- API RP 1130, sobre detección de fugas por cálculo en ductos de líquidos.
- ANSI/ISA-18.2, sobre gestión de alarmas, y ANSI/ISA-101.01, sobre pantallas de operación.
- Tipografía [B612](https://github.com/polarsys/b612), con licencia [OFL](web/fonts/OFL-B612.txt).
