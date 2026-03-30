"""K棒 REST 端點 + WebSocket 即時推送。"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, List

from app.db import VALID_INTERVALS, query_klines
from app.redis_client import channel_name, get_recent_bars, get_redis
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/kline", tags=["kline"])

# ── 支援的商品（未來擴充時加入即可）────────────────────────────────────────
VALID_SYMBOLS = {"TXFR1", "MXFR1"}
INTERVAL_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
    "1d": 1440,
}


class KlineBar(BaseModel):
    """單根 K 棒模型"""
    ts: datetime
    symbol: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int

class KlineResponse(BaseModel):
    """K 棒列表回應模型"""
    symbol: str
    interval: str
    count: int
    data: List[KlineBar]


def _to_dt(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _bucket_start(ts: datetime, interval: str) -> datetime:
    ts_utc = ts.astimezone(timezone.utc).replace(second=0, microsecond=0)
    minutes = INTERVAL_MINUTES[interval]
    if minutes >= 1440:
        return ts_utc.replace(hour=0, minute=0)
    if minutes >= 60:
        hour = ts_utc.hour - (ts_utc.hour % (minutes // 60))
        return ts_utc.replace(hour=hour, minute=0)
    minute = ts_utc.minute - (ts_utc.minute % minutes)
    return ts_utc.replace(minute=minute)


def _aggregate_1m_bars(
    bars: list[dict[str, Any]], interval: str
) -> list[dict[str, Any]]:
    if interval == "1m":
        return bars

    out: list[dict[str, Any]] = []
    for raw in bars:
        ts = _to_dt(str(raw["ts"]))
        bucket = _bucket_start(ts, interval).isoformat()
        o = float(raw["open"])
        h = float(raw["high"])
        lo = float(raw["low"])
        c = float(raw["close"])
        v = int(raw.get("volume", 0))
        symbol = str(raw["symbol"])

        if not out or out[-1]["ts"] != bucket:
            out.append(
                {
                    "ts": bucket,
                    "symbol": symbol,
                    "open": o,
                    "high": h,
                    "low": lo,
                    "close": c,
                    "volume": v,
                }
            )
        else:
            out[-1]["high"] = max(float(out[-1]["high"]), h)
            out[-1]["low"] = min(float(out[-1]["low"]), lo)
            out[-1]["close"] = c
            out[-1]["volume"] = int(out[-1]["volume"]) + v

    return out


def _merge_1m_into_agg(
    current: dict[str, Any] | None, bar_1m: dict[str, Any], interval: str
) -> dict[str, Any]:
    bucket = _bucket_start(_to_dt(str(bar_1m["ts"])), interval).isoformat()
    o = float(bar_1m["open"])
    h = float(bar_1m["high"])
    lo = float(bar_1m["low"])
    c = float(bar_1m["close"])
    v = int(bar_1m.get("volume", 0))
    symbol = str(bar_1m["symbol"])

    if current is None or current["ts"] != bucket:
        return {
            "ts": bucket,
            "symbol": symbol,
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": v,
        }

    current["high"] = max(float(current["high"]), h)
    current["low"] = min(float(current["low"]), lo)
    current["close"] = c
    current["volume"] = int(current["volume"]) + v
    return current


def _default_range(interval: str) -> tuple[datetime, datetime]:
    """若前端未指定時間範圍，給合理預設值。"""
    now = datetime.now(timezone.utc)
    ranges = {
        "1m":  timedelta(hours=8),
        "5m":  timedelta(days=5),
        "15m": timedelta(days=14),
        "1h":  timedelta(days=60),
        "1d":  timedelta(days=365),
    }
    delta = ranges.get(interval, timedelta(days=5))
    return (now - delta), now


# ── REST：歷史 K棒 ────────────────────────────────────────────────────────────

@router.get("", response_model=KlineResponse)
async def get_klines(
    symbol:   str = "TXFR1",
    interval: str = "5m",
    from_ts:  str | None = None,
    to_ts:    str | None = None,
    limit:    int = 1000,
):
    """
    回傳 K棒列表。

    - **symbol**: TXFR1（台指期近月）/ MXFR1（小台近月）
    - **interval**: 1m / 5m / 15m / 1h / 1d
    - **from_ts / to_ts**: ISO 8601，不填使用預設範圍
    - **limit**: 最多 2000 根
    """
    if symbol not in VALID_SYMBOLS:
        raise HTTPException(400, f"symbol 必須是 {VALID_SYMBOLS}")
    if interval not in VALID_INTERVALS:
        raise HTTPException(400, f"interval 必須是 {VALID_INTERVALS}")
    if limit > 2000:
        raise HTTPException(400, "limit 最大 2000")

    # 解析時間，asyncpg 需要 datetime 物件而不是字串
    try:
        if not from_ts or not to_ts:
            dt_from, dt_to = _default_range(interval)
        else:
            # 處理可能帶有 Z 的 ISO 字串
            dt_from = datetime.fromisoformat(from_ts.replace("Z", "+00:00"))
            dt_to = datetime.fromisoformat(to_ts.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "from_ts 或 to_ts 格式錯誤，應為 ISO 8601")

    bars = await query_klines(symbol, interval, dt_from, dt_to, limit)

    # 只要將 asyncpg 的 Record 轉為 dict，FastAPI 的 response_model 會自動處理 Decimal
    # 不需要再手動 float() 或 isoformat()
    return {
        "symbol": symbol,
        "interval": interval,
        "count": len(bars),
        "data": [dict(b) for b in bars],
    }


# ── WebSocket：即時 K棒推送 ───────────────────────────────────────────────────

@router.websocket("/ws")
async def kline_ws(ws: WebSocket, symbol: str = "TXFR1", interval: str = "5m"):
    """
    連線後：
    1. 先推最近 N 根歷史 K棒（type=snapshot）
    2. 之後每次 worker 完成一根或更新當根時推送（type=bar / type=tick）
    """
    if symbol not in VALID_SYMBOLS or interval not in VALID_INTERVALS:
        await ws.close(code=1008)
        return

    await ws.accept()

    # 先推 Redis 的 1m recent，再依訂閱週期聚合
    recent_1m = await get_recent_bars(symbol, "1m")
    if recent_1m:
        recent = _aggregate_1m_bars(recent_1m, interval)
        await ws.send_text(json.dumps({"type": "snapshot", "data": recent}))

    # 訂閱 Redis pub/sub，轉發給前端
    r = await get_redis()
    pubsub = r.pubsub()
    await pubsub.subscribe(channel_name(symbol, "1m"))
    rolling: dict[str, Any] | None = recent[-1] if recent_1m and recent else None

    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                bar = json.loads(message["data"])
                msg_type = bar.pop("_type", "bar")

                if interval == "1m":
                    await ws.send_text(json.dumps({"type": msg_type, "data": bar}))
                    continue

                # 高週期只吃完成 1m bar，避免 tick 造成 volume 重複累加
                if msg_type != "bar":
                    continue

                rolling = _merge_1m_into_agg(rolling, bar, interval)
                await ws.send_text(json.dumps({"type": "bar", "data": rolling}))
            except Exception:
                pass
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        await pubsub.unsubscribe(channel_name(symbol, "1m"))
        await pubsub.aclose()
