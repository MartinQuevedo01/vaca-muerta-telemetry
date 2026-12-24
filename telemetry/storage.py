"""El histórico, en PostgreSQL. Una partición por día: borrar un día viejo es borrar una tabla."""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg

SCHEMA = Path(__file__).with_name('schema.sql')
DAY = timedelta(days=1)


def moment(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, UTC)


def milliseconds(moment):
    return moment.timestamp() * 1000


class Storage:
    def __init__(self, pool, keep_days):
        self.pool = pool
        self.keep_days = keep_days
        self.partitions = set()

    @classmethod
    async def open(cls, url, keep_days):
        pool = await asyncpg.create_pool(url, min_size=1, max_size=5)
        await pool.execute(SCHEMA.read_text(encoding='utf-8'))
        return cls(pool, keep_days)

    async def save(self, readings):
        """`readings`: (hora en milisegundos, etiqueta, valor).

        Lo que venga con una hora imposible se descarta: es una estación con el reloj mal, y no
        puede impedir que se guarde lo de las demás.
        """
        now = datetime.now(UTC)
        oldest, newest = milliseconds(now - self.keep_days * DAY), milliseconds(now + DAY)
        readings = [reading for reading in readings if oldest < reading[0] < newest]
        if not readings:
            return
        times, tags, values = zip(*[(moment(time), tag, value) for time, tag, value in readings])
        for day in {time.date() for time in times}:
            await self._ensure_partition(day)
        await self.pool.execute(
            'INSERT INTO readings (time, tag, value) '
            'SELECT * FROM unnest($1::timestamptz[], $2::text[], $3::real[]) ON CONFLICT DO NOTHING',
            times, tags, values)

    async def _ensure_partition(self, day):
        if day in self.partitions:
            return
        await self.pool.execute(
            f"CREATE TABLE IF NOT EXISTS readings_{day:%Y%m%d} PARTITION OF readings "
            f"FOR VALUES FROM ('{day}T00:00Z') TO ('{day + DAY}T00:00Z')")
        self.partitions.add(day)
        oldest = f'readings_{datetime.now(UTC).date() - self.keep_days * DAY:%Y%m%d}'
        for row in await self.pool.fetch(
                "SELECT inhrelid::regclass::text AS name FROM pg_inherits WHERE inhparent = 'readings'::regclass"):
            if row['name'] < oldest:
                await self.pool.execute(f'DROP TABLE {row["name"]}')

    async def trend(self, tag, since, until, points):
        """Agrupa en `points` intervalos. Con el mínimo y el máximo, un pico de un segundo no se pierde."""
        rows = await self.pool.fetch(
            'SELECT date_bin($4, time, $2) AS time, min(value) AS low, avg(value) AS mean, max(value) AS high '
            'FROM readings WHERE tag = $1 AND time >= $2 AND time < $3 GROUP BY 1 ORDER BY 1',
            tag, since, until, max((until - since) / points, timedelta(seconds=1)))
        return [[milliseconds(row['time']), row['low'], row['mean'], row['high']] for row in rows]

    async def alive(self):
        try:
            return await self.pool.fetchval('SELECT true', timeout=3)
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError):
            return False

    async def log_alarms(self, entries):
        await self.pool.executemany(
            'INSERT INTO alarm_log (time, alarm, event, detail) VALUES ($1, $2, $3, $4)',
            [(moment(time), alarm, event, None if detail is None else str(detail))
             for time, alarm, event, detail in entries])

    async def alarm_log(self, limit):
        return [dict(row) for row in await self.pool.fetch(
            'SELECT time, alarm, event, detail FROM alarm_log ORDER BY time DESC, id DESC LIMIT $1', limit)]
