-- TimescaleDB Market Data Schema
-- 此檔案在 container 首次啟動時自動執行

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ── 1m K棒（主要儲存單位）────────────────────────────────────────────────────
-- 所有更大的 interval（5m / 15m / 1h / 1d）都由此聚合，不重複存。

CREATE TABLE IF NOT EXISTS klines_1m (
    ts      TIMESTAMPTZ  NOT NULL,
    symbol  TEXT         NOT NULL,   -- e.g. 'TXFR1', 'MXFR1'
    open    NUMERIC(10, 2) NOT NULL,
    high    NUMERIC(10, 2) NOT NULL,
    low     NUMERIC(10, 2) NOT NULL,
    close   NUMERIC(10, 2) NOT NULL,
    volume  INTEGER      NOT NULL DEFAULT 0
);

-- 轉換為 hypertable，以 ts 分區
SELECT create_hypertable(
    'klines_1m', 'ts',
    if_not_exists => TRUE
);

-- 複合唯一索引：同一 symbol 同一分鐘只存一筆
CREATE UNIQUE INDEX IF NOT EXISTS klines_1m_symbol_ts
    ON klines_1m (symbol, ts DESC);

-- ── 壓縮策略（7 天後自動壓縮，節省磁碟）────────────────────────────────────
ALTER TABLE klines_1m SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol',
    timescaledb.compress_orderby   = 'ts DESC'
);

SELECT add_compression_policy('klines_1m', INTERVAL '7 days', if_not_exists => TRUE);

-- ── 數據保留政策（自動刪除 30 天前的 1m 原始資料，節省空間） ─────────────────
-- 聚合後的資料（5m, 1h 等）會被保留，只有最細的原始資料會被清理
SELECT add_retention_policy('klines_1m', INTERVAL '30 days', if_not_exists => TRUE);

-- ── 連續聚合 View（5m）──────────────────────────────────────────────────────
-- 自動從 1m 增量維護 5m K棒，查詢成本極低
CREATE MATERIALIZED VIEW IF NOT EXISTS klines_5m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('5 minutes', ts) AS ts,
    symbol,
    first(open,  ts)  AS open,
    max(high)         AS high,
    min(low)          AS low,
    last(close,  ts)  AS close,
    sum(volume)       AS volume
FROM klines_1m
GROUP BY 1, 2
WITH NO DATA;

SELECT add_continuous_aggregate_policy('klines_5m',
    start_offset  => INTERVAL '1 day',
    end_offset    => INTERVAL '1 minute',
    schedule_interval => INTERVAL '1 minute',
    if_not_exists => TRUE
);

-- ── 連續聚合 View（15m）─────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS klines_15m
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('15 minutes', ts) AS ts,
    symbol,
    first(open,  ts)  AS open,
    max(high)         AS high,
    min(low)          AS low,
    last(close,  ts)  AS close,
    sum(volume)       AS volume
FROM klines_1m
GROUP BY 1, 2
WITH NO DATA;

SELECT add_continuous_aggregate_policy('klines_15m',
    start_offset  => INTERVAL '2 days',
    end_offset    => INTERVAL '15 minutes',
    schedule_interval => INTERVAL '5 minutes',
    if_not_exists => TRUE
);

-- ── 連續聚合 View（1h）──────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS klines_1h
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', ts) AS ts,
    symbol,
    first(open,  ts)  AS open,
    max(high)         AS high,
    min(low)          AS low,
    last(close,  ts)  AS close,
    sum(volume)       AS volume
FROM klines_1m
GROUP BY 1, 2
WITH NO DATA;

SELECT add_continuous_aggregate_policy('klines_1h',
    start_offset  => INTERVAL '7 days',
    end_offset    => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes',
    if_not_exists => TRUE
);

-- ── 連續聚合 View（1d）──────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS klines_1d
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', ts) AS ts,
    symbol,
    first(open,  ts)  AS open,
    max(high)         AS high,
    min(low)          AS low,
    last(close,  ts)  AS close,
    sum(volume)       AS volume
FROM klines_1m
GROUP BY 1, 2
WITH NO DATA;

SELECT add_continuous_aggregate_policy('klines_1d',
    start_offset  => INTERVAL '30 days',
    end_offset    => INTERVAL '1 day',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);
