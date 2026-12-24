# Pipeline telemetry

A simulated 120 km oil pipeline with sensors, alarms and leak detection. When a hole of 10 mm or more opens, the system notices within about 20 seconds and tells you where it is, with a typical error of 100 meters.

**[Try the demo](https://martinquevedo01.github.io/vaca-muerta-telemetry/?lang=en)** · [Leer en español](README.md)

![Dashboard with a located leak: the pipeline profile on top, and below it the pressure drop traveling to the stations](docs/dashboard.png)

In the demo you click the drawing to open a leak and see whether the system finds it. You can also stop the pump, close the terminal or take a station offline. It runs entirely in the browser, on the same Python code the server uses.

## How it finds a leak

The system doesn't know what happens inside the pipe. It only sees what six stations measure, about 24 km apart, and it combines two methods:

- **The wave.** When a leak opens, pressure drops suddenly and that drop travels along the pipe in both directions at 1,150 meters per second. Each station records when it went by, and the differences give away where it started. It is fast and tells you where, but it misses very small leaks.
- **The balance.** What goes in has to come out, or stay packed in the pipe. If crude is missing and keeps going missing, there is a leak. It takes longer and can't tell where, but it confirms what the wave showed and says how much is being lost.

Stopping the pump or moving a valve sends waves too. The system rules them out because they start at one end of the pipeline, or because flow changes the opposite way it would with a leak.

## Results

This command opens 600 leaks at random places, runs 140 maneuvers and sensor failures, and simulates 100 hours of normal operation. It takes about ten minutes:

```bash
uv run python -m telemetry.evaluate
```

| Hole | Loss | Found within an hour | First alert | Located | Location error | Confirmed by balance |
| --- | --- | --- | --- | --- | --- | --- |
| 6 mm | 5 m³/h (0.9%) | 77% | 31 min | 4% | 200 m | 31 min |
| 8 mm | 10 m³/h (1.6%) | 100% | 22 s | 65% | 100 m | 13 min |
| 10 mm | 15 m³/h (2.5%) | 100% | 19 s | 99% | 100 m | 7 min |
| 12 mm | 21 m³/h (3.6%) | 100% | 18 s | 100% | 50 m | 5 min |
| 15 mm | 34 m³/h (5.6%) | 100% | 19 s | 100% | 50 m | 3 min |
| 25 mm | 89 m³/h (14.8%) | 100% | 18 s | 100% | 100 m | 63 s |

These are medians. There were no false alarms. With holes of 10 mm or more, 95% of the leaks were located to within 400 meters.

The simulated sensors have noise, bias and clocks that don't quite agree, but a real pipeline is harder: the crude changes, so does the temperature, and the waves arrive less clean. Expect larger errors there.

## Architecture

```mermaid
flowchart LR
    E["Stations<br>(simulated)"] -- Modbus TCP --> C[Collector]
    C -- MQTT --> B[Mosquitto]
    B -- MQTT --> S["Control center<br>(FastAPI)"]
    S --> P[(PostgreSQL)]
    S -- WebSocket --> T[Dashboard]
```

| File | What it does |
| --- | --- |
| [`hydraulics.py`](telemetry/hydraulics.py) | The pipeline: transient flow with the method of characteristics |
| [`field.py`](telemetry/field.py) | The stations: noise, failures, protections and the pressure step detector |
| [`registers.py`](telemetry/registers.py) | The Modbus register map |
| [`simulator.py`](telemetry/simulator.py), [`collector.py`](telemetry/collector.py) | The field answers over Modbus; the collector polls it and publishes over MQTT |
| [`leaks.py`](telemetry/leaks.py) | Leak detection |
| [`alarms.py`](telemetry/alarms.py), [`monitor.py`](telemetry/monitor.py) | Alarms and surveillance, one round per second |
| [`server.py`](telemetry/server.py), [`storage.py`](telemetry/storage.py) | The API, the WebSocket and the history |
| [`web`](web), [`demo`](demo) | The dashboard, with no dependencies, and its serverless version |

Some decisions:

- **The station timestamps the wave.** The control center polls once per second, and being off by one second means being off by almost 600 meters.
- **An outage loses no readings.** Without a broker, the collector keeps them. While the server restarts, the broker does. If one arrives twice, the table's key discards it. A leak that opens during an outage is located as soon as the link is back.
- **One alarm per problem.** They follow the ISA-18.2 life cycle: the ones that clear on their own wait until someone has seen them. If the link goes down, one alarm goes off, not six.
- **Surveillance waits for nobody.** A slow database or a stuck dashboard won't delay it.
- **The dashboard is gray on purpose.** As in a control room, color is saved for what is wrong.

## Running it

With Docker, the dashboard is at <http://localhost:8000> and the API docs at <http://localhost:8000/docs>:

```bash
git clone https://github.com/MartinQuevedo01/vaca-muerta-telemetry.git
cd vaca-muerta-telemetry
docker compose up --build
```

For development you need [uv](https://docs.astral.sh/uv/) and Node:

```bash
uv run pytest
uv run ruff check .
cd demo && npm ci && npm run build && npm test   # builds the demo in dist/ and tests it in Chrome
```

The history tests need a PostgreSQL in `TEST_DATABASE_URL`, and the whole-system ones need the compose stack running and `SYSTEM_URL=http://localhost:8000`. GitHub Actions runs all of them on every change: it starts the system, opens a leak, cuts the link and restarts the server.

## Limits

- The pipeline, its stations and the data are made up. They don't represent any company or facility.
- The model uses a single crude at constant temperature, ignores column separation, and allows one leak at a time, which opens suddenly.
- It assumes the stations' clocks are synchronized, for example by GPS.
- It has no users and no HTTPS, which is why the compose file only publishes the dashboard on the local machine.
- Active alarms, and whatever the collector couldn't send, live in memory. If the server restarts, conditions are evaluated again from scratch. The alarm log stays in the database.

This is a project for learning and showing work, not a system for operating a pipeline.

## Sources

- Wylie and Streeter, *Fluid Transients in Systems*, for the method of characteristics.
- API RP 1130, on computational pipeline monitoring for liquids.
- ANSI/ISA-18.2, on alarm management, and ANSI/ISA-101.01, on operator displays.
- [B612](https://github.com/polarsys/b612) typeface, under the [OFL](web/fonts/OFL-B612.txt).
