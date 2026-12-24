-- La clave evita duplicados: MQTT con QoS 1 puede entregar dos veces el mismo mensaje.
CREATE TABLE IF NOT EXISTS readings (
    time  timestamptz NOT NULL,
    tag   text        NOT NULL,
    value real        NOT NULL,
    PRIMARY KEY (tag, time)
) PARTITION BY RANGE (time);

CREATE TABLE IF NOT EXISTS alarm_log (
    id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    time   timestamptz NOT NULL,
    alarm  text        NOT NULL,
    event  text        NOT NULL,  -- raised, acked, cleared
    detail text
);
CREATE INDEX IF NOT EXISTS alarm_log_time ON alarm_log (time DESC);
