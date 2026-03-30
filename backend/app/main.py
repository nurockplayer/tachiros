import asyncio
import logging
import math
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

import httpx
import yfinance as yf
from app.db import close_pool, get_pool
from app.redis_client import close_redis
from app.routers.kline import router as kline_router
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# 設定日誌
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("market-backend")

SYMBOLS: Dict[str, str] = {
    "TAIEX": "^TWII",
    "TAIEX_F": "TXF=F",  # 台指期近月
    "VIX": "^VIX",
    "DJI": "^DJI",
    "SP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "RUSSELL2000": "^RUT",
    "NIKKEI": "^N225",
    "KOSPI": "^KS11",
}

data_cache: Dict[str, Any] = {}
margin_cache: Dict[str, Any] = {}
fear_greed_cache: Dict[str, Any] = {}
institutional_cache: Dict[str, Any] = {}  # 三大法人 + 散戶微台


def _now() -> str:
    """回傳台北時區的 ISO 時間字串"""
    return datetime.now(timezone(timedelta(hours=8))).isoformat()


def _int(v: Any) -> int:
    """將可能帶逗號、小數點或百分比的字串轉為 int，失敗回傳 0。"""
    try:
        return int(float(str(v).replace(",", "").replace("%", "").strip()))
    except (ValueError, TypeError):
        return 0


# ── 指數報價 ──────────────────────────────────────────────────────────────────


async def refresh_quotes() -> None:
    try:
        tickers = list(SYMBOLS.values())
        # yfinance 是同步阻塞庫，需使用 to_thread 避免阻塞 Event Loop
        df = await asyncio.to_thread(
            yf.download,
            tickers=tickers,
            period="5d",
            interval="1d",
            auto_adjust=False,
            progress=False,
        )
        if df.empty:
            return

        now = _now()
        for label, code in SYMBOLS.items():
            try:
                close_s = df["Close"][code].dropna()
                volume_s = df["Volume"][code].dropna()
                if len(close_s) < 2:
                    continue
                prev_close = float(close_s.iloc[-2])
                current = float(close_s.iloc[-1])
                volume = _int(volume_s.iloc[-1]) if not volume_s.empty else 0
                change = current - prev_close
                pct = change / prev_close * 100 if prev_close != 0 else 0.0
                data_cache[label] = {
                    "symbol": label,
                    "code": code,
                    "price": current,
                    "prev_close": prev_close,
                    "change": change,
                    "pct": pct,
                    "volume": volume,
                    "updated_at": now,
                }
            except Exception as ex:
                logger.error(f"refresh_quotes [{label}] error: {ex}")
    except Exception as ex:
        logger.error(f"refresh_quotes error: {ex}")


# ── TWSE 融資融券 ─────────────────────────────────────────────────────────────


async def refresh_twse_margin() -> None:
    """
    抓 TWSE 融資融券合計，假日/非交易日自動往前找最近一個有資料的交易日
    （最多往前 5 天）。
    """
    for offset in range(5):
        target = date.today() - timedelta(days=offset)
        today_str = target.strftime("%Y%m%d")
        url = (
            "https://www.twse.com.tw/exchangeReport/MI_MARGN"
            f"?response=json&date={today_str}&selectType=ALL"
        )
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(url)
                r.raise_for_status()
                payload = r.json()

            if payload.get("stat") != "OK" or not payload.get("data"):
                continue  # 當日無資料，往前找

            fields = payload.get("fields", [])
            rows = payload["data"]

            total: Dict[str, str] = {}
            for row in rows:
                d = dict(zip(fields, row))
                code_val = d.get("股票代號", "").strip()
                if code_val in ("", "合計"):
                    total = d
                    break
            if not total and rows:
                total = dict(zip(fields, rows[-1]))

            margin_cache.update(
                {
                    "date": today_str,
                    "updated_at": _now(),
                    "融資買進": _int(total.get("融資買進")),
                    "融資賣出": _int(total.get("融資賣出")),
                    "融資餘額": _int(total.get("融資餘額")),
                    "融資限額": _int(total.get("融資限額")),
                    "融資使用率": total.get("融資使用率(%)", ""),
                    "融券賣出": _int(total.get("融券賣出")),
                    "融券買進": _int(total.get("融券買進")),
                    "融券餘額": _int(total.get("融券餘額")),
                }
            )
            return  # 成功就跳出

        except Exception as ex:
            logger.error(f"refresh_twse_margin [{today_str}] error: {ex}")


# ── CNN Fear & Greed ──────────────────────────────────────────────────────────


async def refresh_fear_greed() -> None:
    try:
        url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
        headers = {"User-Agent": "Mozilla/5.0"}
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(url, headers=headers)
            r.raise_for_status()
            payload = r.json()

        fg = payload.get("fear_and_greed", {})
        fear_greed_cache.update(
            {
                "score": fg.get("score"),
                "rating": fg.get("rating"),
                "timestamp": fg.get("timestamp"),
                "previous_close": fg.get("previous_close"),
                "previous_1_week": fg.get("previous_1_week"),
                "previous_1_month": fg.get("previous_1_month"),
                "updated_at": _now(),
            }
        )
    except Exception as ex:
        logger.error(f"refresh_fear_greed error: {ex}")


# ── TAIFEX 三大法人 + 散戶微台 ────────────────────────────────────────────────


def _parse_institutional(rows: List[Dict], contract: str) -> Dict[str, Any]:
    """
    從 TAIFEX open API 回傳列表中，提取指定商品（TX 或 MTX）的三大法人淨口數。
    回傳格式：
      {
        "外資": {"long_oi": int, "short_oi": int, "net_oi": int},
        "投信": {...},
        "自營商": {...},
        "三大合計": {"net_oi": int},
      }
    """
    # TAIFEX 回傳的 ContractCode 欄位有時帶尾端空白
    target_rows = [r for r in rows if r.get("ContractCode", "").strip() == contract]

    result: Dict[str, Any] = {}
    dealer_net = 0

    for row in target_rows:
        raw_name: str = row.get("InstitutionalInvestors", "")
        long_oi = _int(row.get("LongOpenInterestVolume", 0))
        short_oi = _int(row.get("ShortOpenInterestVolume", 0))
        net_oi = _int(
            row.get(
                "LongOpenInterestVolumeMinusShortOpenInterestVolume", long_oi - short_oi
            )
        )

        if "外資" in raw_name:
            # 外資可能分「外資及陸資」和「外資自營商」，只取主要那筆
            if "自營" not in raw_name:
                result["外資"] = {
                    "long_oi": long_oi,
                    "short_oi": short_oi,
                    "net_oi": net_oi,
                }
        elif "投信" in raw_name:
            result["投信"] = {
                "long_oi": long_oi,
                "short_oi": short_oi,
                "net_oi": net_oi,
            }
        elif "自營商" in raw_name:
            # 自營商分「自行買賣」和「避險」，加總
            if "自營商" not in result:
                result["自營商"] = {"long_oi": 0, "short_oi": 0, "net_oi": 0}
            result["自營商"]["long_oi"] += long_oi
            result["自營商"]["short_oi"] += short_oi
            result["自營商"]["net_oi"] += net_oi
            dealer_net += net_oi

    # 三大合計淨口數
    total_net = sum(v["net_oi"] for v in result.values())
    result["三大合計"] = {"net_oi": total_net}

    return result


async def refresh_taifex_institutional() -> None:
    """
    抓 TAIFEX Open API 三大法人期貨未平倉部位。
    TX  = 台指期（大台）
    MTX = 小台指期（散戶多空可由此推算）

    API: GET https://openapi.taifex.com.tw/v1/DailyFuturesInstitutionalInvestors
    回傳當日最新資料（盤後才有，盤中快照可能是前一交易日）。
    """
    try:
        url = "https://openapi.taifex.com.tw/v1/DailyFuturesInstitutionalInvestors"
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(url, headers={"accept": "application/json"})
            r.raise_for_status()
            rows: List[Dict] = r.json()

        if not rows:
            return

        tx_data = _parse_institutional(rows, "TX")
        mtx_data = _parse_institutional(rows, "MTX")

        # 散戶微台淨口數（MTX）：需要總未平倉才能算，這裡只顯示三大法人反向
        # 散戶方向 ≈ 與三大合計相反（散戶通常站反方向）
        mtx_inst_net = mtx_data.get("三大合計", {}).get("net_oi", 0)

        # 取第一筆的 Date 欄位作為資料日期
        data_date = rows[0].get("Date", "")

        institutional_cache.update(
            {
                "date": data_date,
                "updated_at": _now(),
                "TX": tx_data,
                "MTX": mtx_data,
                # 散戶微台淨口數 = 總未平倉 - 三大法人
                # TAIFEX open API 暫不提供總量，先以「負三大」代替
                "mtx_retail_proxy": -mtx_inst_net,
            }
        )
    except Exception as ex:
        logger.error(f"refresh_taifex_institutional error: {ex}")


# ── 背景任務排程 ──────────────────────────────────────────────────────────────


async def _run_periodically(func, interval: int) -> None:
    while True:
        await func()
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 確保在啟動背景任務前初始化資料庫連線池
    await get_pool()
    tasks = [
        asyncio.create_task(_run_periodically(refresh_quotes, 600)),
        asyncio.create_task(_run_periodically(refresh_twse_margin, 3600)),
        asyncio.create_task(_run_periodically(refresh_fear_greed, 1800)),
        asyncio.create_task(_run_periodically(refresh_taifex_institutional, 900)),
    ]
    yield
    for t in tasks:
        t.cancel()
    await close_pool()
    await close_redis()


# ── FastAPI App ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Market Watch API",
    description=(
        "台股、台指期、VIX、CNN 恐慌指數、美股四大指數、日經、韓股、三大法人、K棒"
    ),
    version="2.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(kline_router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "timestamp": _now()}


@app.get("/api/v1/market")
async def get_market():
    return {
        "updated_at": _now(),
        "quotes": data_cache,
        "margin": margin_cache,
        "fear_greed": fear_greed_cache,
        "institutional": institutional_cache,
    }


@app.get("/api/v1/market/{symbol}")
async def get_symbol(symbol: str):
    key = symbol.upper()
    if key not in data_cache:
        raise HTTPException(status_code=404, detail="Symbol not found")
    return data_cache[key]


@app.get("/api/v1/history")
async def get_history(symbol: str, period: str = "1mo", interval: str = "1d"):
    if not symbol:
        raise HTTPException(status_code=400, detail="symbol is required")
    try:
        ticker = yf.Ticker(symbol)
        # 同樣使用 to_thread 處理歷史資料抓取
        hist = await asyncio.to_thread(
            ticker.history, period=period, interval=interval, auto_adjust=False
        )
        if hist.empty:
            raise HTTPException(status_code=404, detail="No history data")
        result = [
            {
                "date": idx.strftime("%Y-%m-%d"),
                "open": round(float(r.Open), 2) if not math.isnan(r.Open) else None,
                "high": round(float(r.High), 2) if not math.isnan(r.High) else None,
                "low": round(float(r.Low), 2) if not math.isnan(r.Low) else None,
                "close": round(float(r.Close), 2) if not math.isnan(r.Close) else None,
                "volume": int(r.Volume) if not math.isnan(r.Volume) else 0,
            }
            for idx, r in hist.iterrows()
            if not math.isnan(r.Close)  # 排除掉收盤價為空的無效行
        ]
        return {
            "symbol": symbol,
            "period": period,
            "interval": interval,
            "data": result,
        }
    except HTTPException:
        raise
    except Exception as ex:
        raise HTTPException(status_code=500, detail=f"history fetch failed: {ex}")


@app.get("/api/v1/margin")
async def get_margin():
    return margin_cache


@app.get("/api/v1/fear-greed")
async def get_fear_greed():
    return fear_greed_cache


@app.get("/api/v1/institutional")
async def get_institutional():
    """三大法人台指期（TX）與小台（MTX）多空未平倉，以及散戶微台代理值。"""
    return institutional_cache
