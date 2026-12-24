# La misma imagen sirve para el simulador, el colector y el servidor: cambia el comando
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY telemetry telemetry
COPY web web

USER nobody
CMD ["uvicorn", "telemetry.server:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5"]
