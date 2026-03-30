"""Redis 連線 — pub/sub 頻道與最近 K棒 cache。"""

import json
import os
from typing import Optional

import redis.asyncio as aioredis

_client: Optional[aioredis.Redis] = None

KLINE_CHANNEL = "kline:{symbol}:{interval}"  # pub/sub 頻道名稱樣板
KLINE_RECENT_KEY = "kline:recent:{symbol}:{interval}"  # 最近 N 根 K棒 list
RECENT_BAR_COUNT = 300  # 前端載入時 fallback 用


async def get_redis() -> aioredis.Redis:
    global _client
    if _client is None:
        _client = aioredis.from_url(
            os.environ.get("REDIS_URL", "redis://localhost:6379"),
            decode_responses=True,
        )
    return _client


async def close_redis() -> None:
    global _client
    if _client:
        await _client.aclose()
        _client = None


def channel_name(symbol: str, interval: str) -> str:
    return KLINE_CHANNEL.format(symbol=symbol, interval=interval)


def recent_key(symbol: str, interval: str) -> str:
    return KLINE_RECENT_KEY.format(symbol=symbol, interval=interval)


async def publish_bar(symbol: str, interval: str, bar: dict) -> None:
    """worker 呼叫：發布完成的 K棒或即時更新至 pub/sub。"""
    r = await get_redis()
    await r.publish(channel_name(symbol, interval), json.dumps(bar))


async def push_recent_bar(symbol: str, interval: str, bar: dict) -> None:
    """維護 Redis list：最近 RECENT_BAR_COUNT 根 K棒。"""
    r = await get_redis()
    key = recent_key(symbol, interval)
    pipe = r.pipeline()
    pipe.rpush(key, json.dumps(bar))
    pipe.ltrim(key, -RECENT_BAR_COUNT, -1)
    await pipe.execute()


async def get_recent_bars(symbol: str, interval: str) -> list[dict]:
    r = await get_redis()
    raw = await r.lrange(recent_key(symbol, interval), 0, -1)
    return [json.loads(x) for x in raw]
