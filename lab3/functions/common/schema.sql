-- Схема реляційної бази для вимірювань (Lab 3, завдання 4). Ідемпотентна.

-- Довідник датчиків: оновлюється при кожному вимірюванні (останнє місце і час)
CREATE TABLE IF NOT EXISTS sensors (
    sensor_id    VARCHAR(64) PRIMARY KEY,
    sensor_type  VARCHAR(16) NOT NULL
                 CHECK (sensor_type IN ('temperature', 'humidity', 'light', 'camera')),
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    first_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Одна таблиця вимірювань для всіх типів: спільні поля — звичайні колонки,
-- специфічні для типу результати обробки — у JSONB `details`.
CREATE TABLE IF NOT EXISTS measurements (
    id            BIGSERIAL PRIMARY KEY,
    sensor_id     VARCHAR(64) NOT NULL REFERENCES sensors (sensor_id),
    sensor_type   VARCHAR(16) NOT NULL,
    measured_at   TIMESTAMPTZ NOT NULL,
    value         DOUBLE PRECISION NOT NULL,
    unit          VARCHAR(16) NOT NULL,
    lat           DOUBLE PRECISION NOT NULL,
    lon           DOUBLE PRECISION NOT NULL,
    is_anomaly    BOOLEAN NOT NULL DEFAULT false,
    details       JSONB NOT NULL DEFAULT '{}'::jsonb,
    object_key    VARCHAR(512),              -- лише для camera: ключ об'єкта в S3
    message_id    VARCHAR(128),              -- id повідомлення SQS (для трасування)
    processed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- 1) ідемпотентність: повторна доставка того самого вимірювання не створює дубль;
    -- 2) цей самий унікальний індекс (sensor_id, measured_at) обслуговує запит історії
    --    «датчик + часовий діапазон + сортування за часом».
    CONSTRAINT uq_measurement UNIQUE (sensor_id, measured_at)
);

-- Для аналітичних запитів за типом і часом (наприклад, «усі аномалії температури за добу»)
CREATE INDEX IF NOT EXISTS ix_measurements_type_time ON measurements (sensor_type, measured_at DESC);
