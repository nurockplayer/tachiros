# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "fugle-marketdata>=0.0.6",
#     "asyncpg>=0.29.0",
#     "redis>=5.0.0",
# ]
# ///
"""
fubon_neo K棒 Worker（富邦 × Fugle API）
─────────────────────────────────────────
功能：
  1. 啟動時回填歷史 1m K棒（從 DB 最後一根到今天）
  2. 盤中訂閱 Tick（trades channel），即時組裝 1m K棒 → 寫 DB + 推 Redis

認證方式：
  fubon_neo 使用「身分證號 + 密碼 + 憑證檔 + 憑證密碼」
  → 填入 .env，容器啟動時自動讀取

商品：
  TXFR1  台指期近月大台
  MXFR1  台指期近月小台

交易時間（台灣期交所）：
  日盤  08:45 – 13:45
  夜盤  15:00 – 次日 05:00
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone

import asyncpg
import redis.asyncio as aioredis

from fubon_adapter import (
    FubonConfig,
    create_sdk,
    init_realtime,
    is_sdk_available,
    log_login_result,
    login_sdk,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("kline_worker")

# ── 環境變數 ──────────────────────────────────────────────────────────────────
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://market:market@timescaledb:5432/market"
)
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")

# 富邦登入憑證（不存程式碼，從 .env 讀）
FUBON_ID = os.getenv("FUBON_ID")
FUBON_PASSWORD = os.getenv("FUBON_PASSWORD")
FUBON_CERT_PATH = os.getenv("FUBON_CERT_PATH", "/certs/fubon.pfx")
FUBON_CERT_PASS = os.getenv("FUBON_CERT_PASS")
FUBON_SECRET_KEY = os.getenv("FUBON_SECRET_KEY")
FUGLE_API_KEY = os.getenv("FUGLE_API_KEY")

SYMBOLS = ["TXFR1", "MXFR1"]
REST_PRODUCT_BY_SYMBOL = {
    "TXFR1": "TXF",
    "MXFR1": "MXF",
}
RECENT_BAR_COUNT = 600
TAIPEI_TZ = timezone(timedelta(hours=8))


# ── 1m K棒聚合器 ──────────────────────────────────────────────────────────────


class KBarAggregator:
    """從 Tick 流聚合成 1m K棒。"""

    def __init__(self, symbol: str):
        self.symbol = symbol
        self.bar_ts: datetime | None = None
        self.open = self.high = self.low = self.close = 0.0
        self.volume = 0

    @staticmethod
    def _floor_1m(ts: datetime) -> datetime:
        return ts.replace(second=0, microsecond=0, tzinfo=timezone.utc)

    def feed(self, ts: datetime, price: float, volume: int) -> dict | None:
        """餵入一筆 Tick。新分鐘開始時回傳完成的 K棒，否則回傳 None。"""
        bar_ts = self._floor_1m(ts)
        completed = None

        if self.bar_ts is None:
            # 第一筆
            self.bar_ts = bar_ts
            self.open = self.high = self.low = price
            self.volume = 0
        elif bar_ts > self.bar_ts:
            # 新的 1m 開始 → 先存完整 K棒
            completed = self._snapshot()
            self.bar_ts = bar_ts
            self.open = self.high = self.low = price
            self.volume = 0

        self.high = max(self.high, price)
        self.low = min(self.low, price)
        self.close = price
        self.volume += volume
        return completed

    def current(self) -> dict | None:
        if self.bar_ts is None:
            return None
        return self._snapshot()

    def _snapshot(self) -> dict:
        return {
            "ts": self.bar_ts.isoformat(),
            "symbol": self.symbol,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


# ── DB helpers ────────────────────────────────────────────────────────────────


def _parse_ts(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def upsert_1m(pool: asyncpg.Pool, bar: dict) -> None:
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
        _parse_ts(bar["ts"]),
        bar["symbol"],
        bar["open"],
        bar["high"],
        bar["low"],
        bar["close"],
        bar["volume"],
    )


async def bulk_insert_1m(pool: asyncpg.Pool, rows: list[dict]) -> None:
    if not rows:
        return
    await pool.executemany(
        """
        INSERT INTO klines_1m (ts, symbol, open, high, low, close, volume)
        VALUES ($1::timestamptz, $2, $3, $4, $5, $6, $7)
        ON CONFLICT (symbol, ts) DO NOTHING
        """,
        [
            (
                _parse_ts(r["ts"]),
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


# ── Redis pub/sub ─────────────────────────────────────────────────────────────


async def publish(redis: aioredis.Redis, bar: dict, msg_type: str = "bar") -> None:
    payload = json.dumps({**bar, "_type": msg_type})
    # 只推原始 1m channel，其他週期由 backend 端聚合
    await redis.publish(f"kline:{bar['symbol']}:1m", payload)
    if msg_type == "bar":
        await _push_recent_1m(redis, bar)


async def _push_recent_1m(redis: aioredis.Redis, bar: dict) -> None:
    key = f"kline:recent:{bar['symbol']}:1m"
    pipe = redis.pipeline()
    pipe.rpush(key, json.dumps(bar))
    pipe.ltrim(key, -RECENT_BAR_COUNT, -1)
    await pipe.execute()


# ── 歷史回填（REST intraday candles）──────────────────────────────────────────


def _fetch_intraday_candles(restfutopt, symbol: str) -> list[dict]:
    """
    抓今日盤中 K棒（1m resolution）。
    fubon_neo REST endpoint: restfutopt.intraday.candles(symbol=contract, timeframe="1")
    回傳欄位：open, high, low, close, volume, timestamp（Unix ms）
    """
    try:
        rest_symbol = _resolve_rest_contract_symbol(restfutopt, symbol)
        if not rest_symbol:
            log.warning("[%s] 找不到 REST 可用的近月契約，略過今日 K棒回填", symbol)
            return []
        if rest_symbol != symbol:
            log.info("[%s] REST 回填使用契約代碼：%s", symbol, rest_symbol)

        result = restfutopt.intraday.candles(symbol=rest_symbol, timeframe="1")
        bars = []
        for item in _extract_result_rows(result):
            # timestamp 可能是 Unix ms 或 ISO string
            ts_raw = item.get("timestamp") or item.get("date") or item.get("time")
            if isinstance(ts_raw, (int, float)):
                ts = datetime.fromtimestamp(ts_raw / 1000, tz=timezone.utc)
            else:
                ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            bars.append(
                {
                    "ts": ts.isoformat(),
                    "symbol": symbol,
                    "open": float(item.get("open", 0)),
                    "high": float(item.get("high", 0)),
                    "low": float(item.get("low", 0)),
                    "close": float(item.get("close", 0)),
                    "volume": int(item.get("volume", 0)),
                }
            )
        return bars
    except Exception as e:
        log.warning("[%s] intraday candles 失敗：%s", symbol, e)
        return []


def _resolve_rest_contract_symbol(restfutopt, symbol: str) -> str | None:
    product = REST_PRODUCT_BY_SYMBOL.get(symbol)
    if product is None:
        return symbol

    for session in _rest_session_candidates():
        try:
            kwargs = {
                "type": "FUTURE",
                "exchange": "TAIFEX",
                "product": product,
            }
            if session:
                kwargs["session"] = session

            result = restfutopt.intraday.tickers(**kwargs)
            rows = _extract_result_rows(result)
            contract = _select_nearest_contract(rows)
            if contract:
                return contract
        except Exception as e:
            log.warning(
                "[%s] 查詢 REST 契約列表失敗（session=%s）：%s",
                symbol,
                session or "-",
                e,
            )

    return None


def _rest_session_candidates() -> list[str | None]:
    now = datetime.now(TAIPEI_TZ)
    hhmm = now.hour * 100 + now.minute
    if hhmm >= 1500 or hhmm < 500:
        return ["AFTERHOURS", "REGULAR", None]
    return ["REGULAR", "AFTERHOURS", None]


def _select_nearest_contract(rows: list[dict]) -> str | None:
    today = datetime.now(TAIPEI_TZ).date()
    candidates = []
    fallback = None

    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = row.get("symbol")
        if not symbol:
            continue
        fallback = fallback or symbol

        end_date_text = row.get("endDate") or row.get("settlementDate")
        if not end_date_text:
            continue

        try:
            end_date = datetime.fromisoformat(str(end_date_text)).date()
        except ValueError:
            continue

        if end_date >= today:
            candidates.append((end_date, symbol))

    if candidates:
        return sorted(candidates, key=lambda item: item[0])[0][1]
    return fallback


def _extract_result_rows(result) -> list[dict]:
    payload = result.data if hasattr(result, "data") else result
    if isinstance(payload, dict):
        rows = payload.get("data") or []
    else:
        rows = payload or []
    if isinstance(rows, list):
        return rows
    return list(rows)


async def backfill(sdk: object, pool: asyncpg.Pool) -> None:
    """
    補齊今日盤中 1m K棒。
    歷史多日資料目前 fubon_neo 只提供當日 intraday，未來可擴充。
    """
    restfutopt = sdk.marketdata.rest_client.futopt

    for symbol in SYMBOLS:
        log.info("[%s] 開始今日 K棒回填…", symbol)
        bars = await asyncio.get_event_loop().run_in_executor(
            None, _fetch_intraday_candles, restfutopt, symbol
        )
        await bulk_insert_1m(pool, bars)
        log.info("[%s] 回填 %d 根 1m K棒", symbol, len(bars))


# ── 即時 Tick WebSocket ───────────────────────────────────────────────────────


def make_ws_handler(
    aggregators: dict[str, KBarAggregator],
    pool: asyncpg.Pool,
    redis: aioredis.Redis,
    loop: asyncio.AbstractEventLoop,
):
    """
    fubon_neo WebSocket 訊息處理器（同步 callback，內部用 run_coroutine_threadsafe）。

    trades channel 訊息格式（預期）：
    {
      "event": "data",
      "data": {
        "symbol": "TXFR1",
        "price":  18500.0,
        "size":   5,           ← 成交量
        "time":   "09:01:23",  ← 或 timestamp
        ...
      }
    }
    """

    def on_message(message):
        try:
            if isinstance(message, str):
                msg = json.loads(message)
            else:
                msg = message

            if msg.get("event") != "data":
                return

            data = msg.get("data", {})
            symbol = data.get("symbol", "")
            agg = aggregators.get(symbol)
            if agg is None:
                return

            price = float(data.get("price", 0))
            volume = int(data.get("size", data.get("volume", 0)))

            # 解析時間（time 欄位是 "HH:MM:SS"，補上今天日期）
            raw_time = data.get("time") or data.get("timestamp")
            if isinstance(raw_time, str) and len(raw_time) <= 8:
                # 強化日期推算：若 Tick 時間遠大於現在，可能是跨日前後延遲資料
                now_utc = datetime.now(timezone.utc)
                today = now_utc.date()
                ts = datetime.fromisoformat(f"{today}T{raw_time}+00:00")

                # 如果推算出的時間比現在快超過 12 小時，通常代表該 Tick 其實是昨天的
                if ts > now_utc + timedelta(hours=1):
                    ts -= timedelta(days=1)
                # 剛過午夜收到 23:59 也會小於 now_utc，這是合理情況
            elif isinstance(raw_time, (int, float)):
                ts = datetime.fromtimestamp(raw_time / 1000, tz=timezone.utc)
            else:
                ts = datetime.now(timezone.utc)

            completed = agg.feed(ts, price, volume)
            if completed:
                asyncio.run_coroutine_threadsafe(
                    _save_and_publish(pool, redis, completed, "bar"), loop
                )

            current = agg.current()
            if current:
                asyncio.run_coroutine_threadsafe(publish(redis, current, "tick"), loop)

        except Exception as e:
            log.warning("on_message error: %s", e)

    return on_message


async def _save_and_publish(
    pool: asyncpg.Pool, redis: aioredis.Redis, bar: dict, msg_type: str
) -> None:
    await upsert_1m(pool, bar)
    await publish(redis, bar, msg_type)


# ── 主流程 ────────────────────────────────────────────────────────────────────


async def main() -> None:
    log.info("kline_worker 啟動（fubon_neo）")

    pool = await asyncpg.create_pool(DATABASE_URL, min_size=2, max_size=5)
    redis = aioredis.from_url(REDIS_URL, decode_responses=True)

    try:
        # 雙模判斷：優先富邦，次之富果
        has_fubon_credentials = (
            os.path.exists(FUBON_CERT_PATH)
            and FUBON_ID
            and (FUBON_PASSWORD or FUBON_SECRET_KEY)
        )
        has_fubon_sdk = is_sdk_available()

        if has_fubon_credentials and has_fubon_sdk:
            log.info("檢測到富邦憑證，啟動 Fubon Neo 模式...")
            await _run_fubon_mode(pool, redis)
        elif has_fubon_credentials and not has_fubon_sdk:
            log.warning("檢測到富邦憑證，但未安裝 fubon_neo SDK，改用 Fugle API 模式。")
            if FUGLE_API_KEY:
                await _run_fugle_mode(pool, redis)
            else:
                log.warning("缺少 fubon_neo SDK 且未設定 Fugle API Key，Worker 進入閒置模式。")
                while True:
                    await asyncio.sleep(3600)
        elif FUGLE_API_KEY:
            log.info("未檢測到憑證，切換至 Fugle API 模式...")
            await _run_fugle_mode(pool, redis)
        else:
            log.warning("找不到有效的富邦憑證或 Fugle API Key，Worker 進入閒置模式。")
            while True:
                await asyncio.sleep(3600)
    finally:
        await pool.close()
        await redis.aclose()
        log.info("kline_worker 已釋放資源並停止")


async def _run_fugle_mode(pool: asyncpg.Pool, redis: aioredis.Redis) -> None:
    """富果行情模式實作"""
    from fugle_marketdata import WebSocketClient

    loop = asyncio.get_running_loop()

    def on_message(message):
        try:
            if isinstance(message, (bytes, bytearray)):
                msg = json.loads(message.decode('utf-8'))
            else:
                msg = json.loads(message)

            if (
                msg.get("event") not in ("snapshot", "update")
                or msg.get("channel") != "kline"
            ):
                return

            data = msg.get("data", {})
            symbol = data.get("symbol")
            if symbol not in SYMBOLS:
                return

            # Fugle Kline 格式轉換為系統內部格式
            bar = {
                "ts": datetime.fromtimestamp(
                    data["timestamp"] / 1000, tz=timezone.utc
                ).isoformat(),
                "symbol": symbol,
                "open": float(data["open"]),
                "high": float(data["high"]),
                "low": float(data["low"]),
                "close": float(data["close"]),
                "volume": int(data["volume"]),
            }
            asyncio.run_coroutine_threadsafe(
                _save_and_publish(pool, redis, bar, "bar"), loop
            )
        except Exception as e:
            log.warning("Fugle on_message error: %s", e)

    client = WebSocketClient(api_key=FUGLE_API_KEY)
    stock = client.stock
    stock.on("message", on_message)
    await stock.connect()

    for s in SYMBOLS:
        await stock.subscribe({"channel": "kline", "symbol": s, "resolution": "1"})
        log.info("[%s] Fugle K線訂閱成功", s)

    try:
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await stock.disconnect()


async def _run_fubon_mode(pool: asyncpg.Pool, redis: aioredis.Redis) -> None:
    config = FubonConfig.from_env()
    sdk = create_sdk()
    login_result = login_sdk(sdk, config)
    log_login_result(login_result, log, login_required=config.login_required)
    init_realtime(sdk)

    # 歷史回填（今日盤中）
    await backfill(sdk, pool)

    # 訂閱即時 Tick
    loop = asyncio.get_running_loop()
    aggregators = {s: KBarAggregator(s) for s in SYMBOLS}
    futopt_ws = sdk.marketdata.websocket_client.futopt

    futopt_ws.on("message", make_ws_handler(aggregators, pool, redis, loop))
    futopt_ws.connect()

    for symbol in SYMBOLS:
        futopt_ws.subscribe({"channel": "trades", "symbol": symbol})
        log.info("[%s] WebSocket trades 訂閱成功", symbol)

    log.info("kline_worker 運行中，等待 Tick…")

    try:
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        futopt_ws.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
