"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import type { Bar } from "../../components/KlineChart";

// lightweight-charts 需要 dynamic import（SSR 不支援 DOM API）
const KlineChart = dynamic(() => import("../../components/KlineChart"), {
  ssr: false,
  loading: () => <div className="splash">圖表載入中…</div>,
});

// ── Config ───────────────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const WS_BASE  = API_BASE.replace(/^http/, "ws");

const SYMBOLS   = ["TXFR1", "MXFR1"] as const;
const INTERVALS = ["1m", "5m", "15m", "1h", "1d"] as const;

type Symbol   = typeof SYMBOLS[number];
type Interval = typeof INTERVALS[number];

const SYMBOL_LABEL: Record<Symbol, string> = {
  TXFR1: "台指期大台",
  MXFR1: "台指期小台",
};

// ── WebSocket hook ────────────────────────────────────────────────────────────

function useKlineWs(
  symbol: Symbol,
  interval: Interval,
  onSnapshot: (bars: Bar[]) => void,
  onBar: (bar: Bar) => void,
) {
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const url = `${WS_BASE}/api/v1/kline/ws?symbol=${symbol}&interval=${interval}`;
    const ws  = new WebSocket(url);
    wsRef.current = ws;

    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        if (msg.type === "snapshot") {
          onSnapshot(msg.data as Bar[]);
        } else if (msg.type === "bar" || msg.type === "tick") {
          onBar(msg.data as Bar);
        }
      } catch {}
    };

    ws.onerror = () => console.warn("kline ws error");

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [symbol, interval, onSnapshot, onBar]);
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function KlinePage() {
  const [symbol,   setSymbol]   = useState<Symbol>("TXFR1");
  const [interval, setInterval] = useState<Interval>("5m");
  const [bars,     setBars]     = useState<Bar[]>([]);
  const [liveBar,  setLiveBar]  = useState<Bar | null>(null);
  const [loading,  setLoading]  = useState(true);
  const [error,    setError]    = useState("");

  // 載入歷史 K棒
  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(
        `${API_BASE}/api/v1/kline?symbol=${symbol}&interval=${interval}&limit=500`
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      setBars(json.data ?? []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "載入失敗");
    } finally {
      setLoading(false);
    }
  }, [symbol, interval]);

  useEffect(() => {
    loadHistory();
    setLiveBar(null);
  }, [loadHistory]);

  // WebSocket snapshot 補充歷史（若 DB 無資料時 fallback）
  const handleSnapshot = useCallback((snapshotBars: Bar[]) => {
    setBars((prev) => {
      if (prev.length === 0) return snapshotBars;
      return prev;
    });
  }, []);

  const handleBar = useCallback((bar: Bar) => {
    setLiveBar(bar);
    setBars((prev) => {
      if (prev.length === 0) return [bar];
      const last = prev[prev.length - 1];
      if (last.ts === bar.ts) {
        // 更新最後一根
        return [...prev.slice(0, -1), bar];
      }
      return [...prev, bar];
    });
  }, []);

  useKlineWs(symbol, interval, handleSnapshot, handleBar);

  // ── 最後一根的漲跌顏色 ──────────────────────────────────────────────────
  const lastBar = liveBar ?? bars[bars.length - 1];
  const lastUp  = lastBar ? lastBar.close >= lastBar.open : true;

  return (
    <main style={{ background: "#0f172a", minHeight: "100vh", color: "#e2e8f0", padding: "20px" }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap", marginBottom: 16 }}>
        <a href="/" style={{ color: "#64748b", fontSize: "0.82rem", textDecoration: "none" }}>
          ← 返回總覽
        </a>

        {/* Symbol 切換 */}
        <div style={{ display: "flex", gap: 6 }}>
          {SYMBOLS.map((s) => (
            <button
              key={s}
              onClick={() => setSymbol(s)}
              style={{
                padding: "5px 12px",
                borderRadius: 8,
                border: "1px solid",
                borderColor:     symbol === s ? "#3b82f6" : "#334155",
                background:      symbol === s ? "#1e3a5f" : "#1e293b",
                color:           symbol === s ? "#93c5fd" : "#94a3b8",
                cursor: "pointer",
                fontSize: "0.82rem",
                fontWeight: 600,
              }}
            >
              {SYMBOL_LABEL[s]}
            </button>
          ))}
        </div>

        {/* Interval 切換 */}
        <div style={{ display: "flex", gap: 4 }}>
          {INTERVALS.map((iv) => (
            <button
              key={iv}
              onClick={() => setInterval(iv)}
              style={{
                padding: "4px 10px",
                borderRadius: 6,
                border: "1px solid",
                borderColor: interval === iv ? "#6366f1" : "#334155",
                background:  interval === iv ? "#312e81" : "#1e293b",
                color:       interval === iv ? "#a5b4fc" : "#64748b",
                cursor: "pointer",
                fontSize: "0.78rem",
              }}
            >
              {iv}
            </button>
          ))}
        </div>

        {/* 即時報價 */}
        {lastBar && (
          <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 12 }}>
            <span style={{ fontSize: "1.4rem", fontWeight: 700, fontVariantNumeric: "tabular-nums",
                           color: lastUp ? "#4ade80" : "#f87171" }}>
              {lastBar.close.toFixed(0)}
            </span>
            <span style={{ fontSize: "0.78rem", color: "#475569" }}>
              O {lastBar.open.toFixed(0)}
              H {lastBar.high.toFixed(0)}
              L {lastBar.low.toFixed(0)}
              V {lastBar.volume.toLocaleString()}
            </span>
          </div>
        )}

        {error && (
          <span style={{ background: "#450a0a", color: "#fca5a5",
                         border: "1px solid #7f1d1d", padding: "2px 10px",
                         borderRadius: 999, fontSize: "0.78rem" }}>
            ⚠ {error}
          </span>
        )}
      </div>

      {/* 圖表 */}
      <div style={{
        height: "calc(100vh - 120px)",
        background: "#0f172a",
        borderRadius: 12,
        border: "1px solid #1e293b",
        overflow: "hidden",
        position: "relative",
      }}>
        {loading ? (
          <div className="splash">載入 K棒資料…</div>
        ) : (
          <KlineChart
            symbol={symbol}
            interval={interval}
            bars={bars}
            liveBar={liveBar}
          />
        )}
      </div>
    </main>
  );
}
