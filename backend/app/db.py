"""asyncpg 連線池 — 供 FastAPI 與 worker 共用。"""

import os
from typing import Optional

import asyncpg

_pool: Optional[asyncpg.Pool] = None


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn=os.environ["DATABASE_URL"],
            min_size=2,
            max_size=10,
            command_timeout=30,
        )
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


# ── K棒查詢 ─────────────────────────────────────────────────────────────────

# interval → 對應的 TimescaleDB view 或直接查 klines_1m
_INTERVAL_TABLE = {
    "1m": "klines_1m",
    "5m": "klines_5m",
    "15m": "klines_15m",
    "1h": "klines_1h",
    "1d": "klines_1d",
}

VALID_INTERVALS = set(_INTERVAL_TABLE.keys())


async def query_klines(
    symbol: str,
    interval: str,
    from_ts: str,
    to_ts: str,
    limit: int = 1000,
) -> list[dict]:
    """
    回傳指定 symbol / interval / 時間範圍的 K棒列表。
    ts 以 ISO 8601 字串回傳（UTC）。
    """
    table = _INTERVAL_TABLE[interval]
    pool = await get_pool()

    rows = await pool.fetch(
        f"""
        SELECT
            ts,
            symbol,
            open, high, low, close, volume
        FROM {table}
        WHERE symbol = $1
          AND ts >= $2::timestamptz
          AND ts <  $3::timestamptz
        ORDER BY ts ASC
        LIMIT $4
        """,
        symbol,
        from_ts,
        to_ts,
        limit,
    )

    return [
        {
            "ts": row["ts"].isoformat(),
            "symbol": row["symbol"],
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": row["volume"],
        }
        for row in rows
    ]


async def upsert_kline_1m(
    symbol: str,
    ts: str,
    open_: float,
    high: float,
    low: float,
    close: float,
    volume: int,
) -> None:
    """寫入或更新一根 1m K棒（盤中即時更新用）。"""
    pool = await get_pool()
    await pool.execute(
        """
        INSERT INTO klines_1m (ts, symbol, open, high, low, close, volume)
        VALUES ($1::timestamptz, $2, $3, $4, $5, $6, $7)
        ON CONFLICT (symbol, ts)
        DO UPDATE SET
            high   = GREATEST(klines_1m.high,  EXCLUDED.high),
            low    = LEAST(klines_1m.low,       EXCLUDED.low),
            close  = EXCLUDED.close,
            volume = EXCLUDED.volume
        """,
        ts,
        symbol,
        open_,
        high,
        low,
        close,
        volume,
    )


async def bulk_insert_klines_1m(rows: list[dict]) -> None:
    """歷史回填用：批次寫入 1m K棒，衝突時略過。"""
    if not rows:
        return
    pool = await get_pool()
    await pool.executemany(
        """
        INSERT INTO klines_1m (ts, symbol, open, high, low, close, volume)
        VALUES ($1::timestamptz, $2, $3, $4, $5, $6, $7)
        ON CONFLICT (symbol, ts) DO NOTHING
        """,
        [
            (
                r["ts"],
                r["symbol"],
                r["open"],
                r["high"],
                r["low"],
                r["close"],
                r["volume"],
            )
            for r in rows
        ],
    )
