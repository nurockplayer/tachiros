"use client";

import {
  createChart,
  IChartApi,
  ISeriesApi,
  CandlestickData,
  UTCTimestamp,
  ColorType,
  CrosshairMode,
} from "lightweight-charts";
import { useEffect, useRef, useCallback } from "react";

// ── Types ────────────────────────────────────────────────────────────────────

export type Bar = {
  ts:     string;   // ISO 8601
  open:   number;
  high:   number;
  low:    number;
  close:  number;
  volume: number;
};

type Props = {
  symbol:   string;
  interval: string;
  bars:     Bar[];
  /** WebSocket 即時 bar 更新（來自 useKlineWs hook） */
  liveBar?: Bar | null;
};

// ── Helpers ──────────────────────────────────────────────────────────────────

function toUTC(iso: string): UTCTimestamp {
  return (new Date(iso).getTime() / 1000) as UTCTimestamp;
}

function barToCandle(b: Bar): CandlestickData {
  return {
    time:  toUTC(b.ts),
    open:  b.open,
    high:  b.high,
    low:   b.low,
    close: b.close,
  };
}

// ── Chart Theme ──────────────────────────────────────────────────────────────

const THEME = {
  background:   "#0f172a",
  text:         "#94a3b8",
  grid:         "#1e293b",
  crosshair:    "#475569",
  upColor:      "#4ade80",   // 綠漲
  downColor:    "#f87171",   // 紅跌
  wickUp:       "#4ade80",
  wickDown:     "#f87171",
  volumeUp:     "rgba(74,222,128,0.3)",
  volumeDown:   "rgba(248,113,113,0.3)",
};

// ── Component ────────────────────────────────────────────────────────────────

export default function KlineChart({ symbol, interval, bars, liveBar }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const candleRef    = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volRef       = useRef<ISeriesApi<"Histogram"> | null>(null);

  // 初始化圖表
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      width:  containerRef.current.clientWidth,
      height: containerRef.current.clientHeight,
      layout: {
        background:  { type: ColorType.Solid, color: THEME.background },
        textColor:   THEME.text,
        fontFamily:  "'Inter', 'Segoe UI', monospace",
        fontSize:    12,
      },
      grid: {
        vertLines:   { color: THEME.grid },
        horzLines:   { color: THEME.grid },
      },
      crosshair: {
        mode:        CrosshairMode.Normal,
        vertLine:    { color: THEME.crosshair, labelBackgroundColor: "#334155" },
        horzLine:    { color: THEME.crosshair, labelBackgroundColor: "#334155" },
      },
      rightPriceScale: {
        borderColor: THEME.grid,
      },
      timeScale: {
        borderColor:      THEME.grid,
        timeVisible:      true,
        secondsVisible:   interval === "1m",
        tickMarkFormatter: (time: UTCTimestamp) => {
          const d = new Date(time * 1000);
          return d.toLocaleTimeString("zh-TW", {
            timeZone: "Asia/Taipei",
            hour:     "2-digit",
            minute:   "2-digit",
          });
        },
      },
    });

    // K棒主圖
    const candleSeries = chart.addCandlestickSeries({
      upColor:          THEME.upColor,
      downColor:        THEME.downColor,
      borderUpColor:    THEME.upColor,
      borderDownColor:  THEME.downColor,
      wickUpColor:      THEME.wickUp,
      wickDownColor:    THEME.wickDown,
    });

    // 成交量（下方 histogram，佔 20% 高度）
    const volumeSeries = chart.addHistogramSeries({
      priceFormat:     { type: "volume" },
      priceScaleId:    "volume",
    });
    chart.priceScale("volume").applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });

    chartRef.current  = chart;
    candleRef.current = candleSeries;
    volRef.current    = volumeSeries;

    // ResizeObserver 自動撐滿容器
    const ro = new ResizeObserver(() => {
      if (containerRef.current) {
        chart.applyOptions({
          width:  containerRef.current.clientWidth,
          height: containerRef.current.clientHeight,
        });
      }
    });
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current  = null;
      candleRef.current = null;
      volRef.current    = null;
    };
  }, [interval]);

  // 載入歷史 K棒
  useEffect(() => {
    if (!candleRef.current || !volRef.current || bars.length === 0) return;

    const candles = bars.map(barToCandle);
    const volumes = bars.map((b) => ({
      time:  toUTC(b.ts),
      value: b.volume,
      color: b.close >= b.open ? THEME.volumeUp : THEME.volumeDown,
    }));

    candleRef.current.setData(candles);
    volRef.current.setData(volumes);
    chartRef.current?.timeScale().fitContent();
  }, [bars]);

  // 即時更新最後一根 K棒
  useEffect(() => {
    if (!liveBar || !candleRef.current || !volRef.current) return;

    candleRef.current.update(barToCandle(liveBar));
    volRef.current.update({
      time:  toUTC(liveBar.ts),
      value: liveBar.volume,
      color: liveBar.close >= liveBar.open ? THEME.volumeUp : THEME.volumeDown,
    });
  }, [liveBar]);

  return <div ref={containerRef} style={{ width: "100%", height: "100%" }} />;
}
