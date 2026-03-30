"use client";

import { useCallback, useEffect, useState } from "react";

// ── Types ────────────────────────────────────────────────────────────────────

type Quote = {
  symbol: string;
  code: string;
  price: number;
  prev_close: number;
  change: number;
  pct: number;
  volume: number;
  updated_at: string;
};

type MarginData = {
  date?: string;
  updated_at?: string;
  融資買進?: string;
  融資賣出?: string;
  融資餘額?: string;
  融資限額?: string;
  融資使用率?: string;
  融券賣出?: string;
  融券買進?: string;
  融券餘額?: string;
};

type FearGreed = {
  score?: number;
  rating?: string;
  timestamp?: string;
  previous_close?: number;
  previous_1_week?: number;
  previous_1_month?: number;
  updated_at?: string;
};

type InstitutionalLeg = {
  long_oi: number;
  short_oi: number;
  net_oi: number;
};

type InstitutionalContract = {
  外資?: InstitutionalLeg;
  投信?: InstitutionalLeg;
  自營商?: InstitutionalLeg;
  三大合計?: { net_oi: number };
};

type InstitutionalData = {
  date?: string;
  updated_at?: string;
  TX?: InstitutionalContract;
  MTX?: InstitutionalContract;
  mtx_retail_proxy?: number;
};

type MarketData = {
  updated_at: string;
  quotes: Record<string, Quote>;
  margin: MarginData;
  fear_greed: FearGreed;
  institutional: InstitutionalData;
};

// ── Config ───────────────────────────────────────────────────────────────────

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ── Helpers ──────────────────────────────────────────────────────────────────

function fmtPrice(n: number) {
  return n.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtNum(v?: string | number): string {
  if (v == null || v === "") return "—";
  const n = typeof v === "string" ? parseFloat(v.replace(/,/g, "")) : v;
  return isNaN(n) ? String(v) : n.toLocaleString();
}

function fmtTime(iso?: string): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" });
}

// ── Gauge (SVG semicircle) ────────────────────────────────────────────────────

const VIX_COLORS = ["#22c55e", "#a3e635", "#eab308", "#f97316", "#ef4444"];
const FG_COLORS  = ["#ef4444", "#f97316", "#eab308", "#84cc16", "#22c55e"];

function fgRatingColor(rating?: string): string {
  if (!rating) return "#94a3b8";
  const r = rating.toLowerCase();
  if (r.includes("extreme fear"))  return "#ef4444";
  if (r.includes("fear"))          return "#f97316";
  if (r.includes("neutral"))       return "#eab308";
  if (r.includes("extreme greed")) return "#22c55e";
  if (r.includes("greed"))         return "#84cc16";
  return "#94a3b8";
}

function Gauge({
  value, min, max, label, colors, id,
}: {
  value: number;
  min: number;
  max: number;
  label: string;
  colors: string[];
  id: string;
}) {
  const pct   = Math.max(0, Math.min(1, (value - min) / (max - min)));
  const angle = -180 + pct * 180;

  return (
    <div className="gauge-wrap">
      <svg viewBox="0 0 200 110" width="190" height="105">
        <defs>
          <linearGradient id={id} x1="0%" y1="0%" x2="100%" y2="0%">
            {colors.map((c, i) => (
              <stop
                key={i}
                offset={`${(i / (colors.length - 1)) * 100}%`}
                stopColor={c}
              />
            ))}
          </linearGradient>
        </defs>
        <path
          d="M 10 100 A 90 90 0 0 1 190 100"
          fill="none"
          stroke="#1e293b"
          strokeWidth="18"
          strokeLinecap="round"
        />
        <path
          d="M 10 100 A 90 90 0 0 1 190 100"
          fill="none"
          stroke={`url(#${id})`}
          strokeWidth="14"
          strokeLinecap="round"
        />
        <g transform={`translate(100,100) rotate(${angle})`}>
          <line
            x1="0" y1="4"
            x2="0" y2="-76"
            stroke="#f1f5f9"
            strokeWidth="2.5"
            strokeLinecap="round"
          />
          <circle cx="0" cy="0" r="5" fill="#f1f5f9" />
        </g>
        <text
          x="100" y="88"
          textAnchor="middle"
          fill="#f1f5f9"
          fontSize="20"
          fontWeight="bold"
          fontFamily="monospace"
        >
          {value.toFixed(1)}
        </text>
      </svg>
      <div className="gauge-label">{label}</div>
    </div>
  );
}

// ── Quote Card ────────────────────────────────────────────────────────────────

function QuoteCard({ q, accent }: { q: Quote; accent?: boolean }) {
  const up = q.change >= 0;
  return (
    <div className={`card quote-card${accent ? " card-accent" : ""}`}>
      <div className="card-symbol">{q.symbol.replace(/_/g, " ")}</div>
      <div className="card-price">{fmtPrice(q.price)}</div>
      <div className={`card-change ${up ? "up" : "dn"}`}>
        {up ? "▲" : "▼"} {Math.abs(q.change).toFixed(2)}{" "}
        <span className="card-pct">
          ({up ? "+" : ""}{q.pct.toFixed(2)}%)
        </span>
      </div>
      {q.volume > 0 && (
        <div className="card-vol">量 {q.volume.toLocaleString()}</div>
      )}
    </div>
  );
}

// ── Institutional Row ─────────────────────────────────────────────────────────

function InstRow({
  label,
  leg,
}: {
  label: string;
  leg?: InstitutionalLeg | { net_oi: number };
}) {
  if (!leg) return null;
  const net = leg.net_oi;
  const up  = net >= 0;
  const hasDetail = "long_oi" in leg;
  return (
    <div className="mrow">
      <span className="mlabel">{label}</span>
      <span className={`mval ${up ? "up" : "dn"}`}>
        {up ? "▲" : "▼"} {Math.abs(net).toLocaleString()}
        {hasDetail && (
          <span className="inst-detail">
            {" "}多 {(leg as InstitutionalLeg).long_oi.toLocaleString()} / 空 {(leg as InstitutionalLeg).short_oi.toLocaleString()}
          </span>
        )}
      </span>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function Page() {
  const [market,  setMarket]  = useState<MarketData | null>(null);
  const [error,   setError]   = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/market`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setMarket(await res.json());
      setError("");
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "fetch failed");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 120_000);
    return () => clearInterval(t);
  }, [load]);

  if (loading) return <div className="splash">載入中…</div>;

  const q           = market?.quotes      ?? {};
  const margin      = market?.margin      ?? {};
  const fg          = market?.fear_greed  ?? {};
  const inst        = market?.institutional ?? {};
  const tx          = inst.TX  ?? {};
  const mtx         = inst.MTX ?? {};

  return (
    <main className="container">
      {/* Header */}
      <header className="page-header">
        <h1>市場總覽</h1>
        <a href="/kline" style={{ fontSize: "0.82rem", color: "#6366f1",
                                   textDecoration: "none", fontWeight: 600 }}>
          K棒圖 →
        </a>
        <span className="header-meta">更新 {fmtTime(market?.updated_at)}</span>
        {error && <span className="error-pill">⚠ {error}</span>}
      </header>

      {/* ── 台灣市場 ──────────────────────────── */}
      <section className="section">
        <h2 className="section-title">台灣市場</h2>
        <div className="grid">
          {(["TAIEX", "TAIEX_F"] as const).map(
            (k) => q[k] && <QuoteCard key={k} q={q[k]} accent={k === "TAIEX"} />
          )}

          {/* 融資 / 融券 */}
          {margin.融資餘額 && (
            <div className="card margin-card">
              <div className="card-symbol">融資 / 融券</div>
              <div className="mrow">
                <span className="mlabel">融資餘額</span>
                <span className="mval up">{fmtNum(margin.融資餘額)}</span>
              </div>
              <div className="mrow">
                <span className="mlabel">融券餘額</span>
                <span className="mval dn">{fmtNum(margin.融券餘額)}</span>
              </div>
              {margin.融資買進 && (
                <div className="mrow">
                  <span className="mlabel">融資買進</span>
                  <span className="mval">{fmtNum(margin.融資買進)}</span>
                </div>
              )}
              {margin.融資賣出 && (
                <div className="mrow">
                  <span className="mlabel">融資賣出</span>
                  <span className="mval">{fmtNum(margin.融資賣出)}</span>
                </div>
              )}
              {margin.融資使用率 && (
                <div className="mrow">
                  <span className="mlabel">融資使用率</span>
                  <span className="mval">{margin.融資使用率}%</span>
                </div>
              )}
              <div className="card-vol" style={{ marginTop: 8 }}>
                資料日期：{margin.date ?? "—"}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* ── 三大法人台指期 ─────────────────────── */}
      {(tx.外資 || tx.投信 || tx.自營商) && (
        <section className="section">
          <h2 className="section-title">三大法人　台指期未平倉（口）</h2>
          <div className="grid">
            {/* 大台 TX */}
            <div className="card margin-card">
              <div className="card-symbol">大台 TX</div>
              <InstRow label="外資" leg={tx.外資} />
              <InstRow label="投信" leg={tx.投信} />
              <InstRow label="自營商" leg={tx.自營商} />
              <div className="mrow" style={{ borderTop: "1px solid #334155", marginTop: 4, paddingTop: 4 }}>
                <span className="mlabel" style={{ fontWeight: 600 }}>三大合計</span>
                <span className={`mval ${(tx.三大合計?.net_oi ?? 0) >= 0 ? "up" : "dn"}`} style={{ fontWeight: 700 }}>
                  {(tx.三大合計?.net_oi ?? 0) >= 0 ? "▲" : "▼"}{" "}
                  {Math.abs(tx.三大合計?.net_oi ?? 0).toLocaleString()}
                </span>
              </div>
              <div className="card-vol" style={{ marginTop: 8 }}>
                資料日期：{inst.date ?? "—"}
              </div>
            </div>

            {/* 小台 MTX + 散戶代理 */}
            <div className="card margin-card">
              <div className="card-symbol">小台 MTX　法人</div>
              <InstRow label="外資" leg={mtx.外資} />
              <InstRow label="投信" leg={mtx.投信} />
              <InstRow label="自營商" leg={mtx.自營商} />
              <div className="mrow" style={{ borderTop: "1px solid #334155", marginTop: 4, paddingTop: 4 }}>
                <span className="mlabel" style={{ fontWeight: 600 }}>三大合計</span>
                <span className={`mval ${(mtx.三大合計?.net_oi ?? 0) >= 0 ? "up" : "dn"}`} style={{ fontWeight: 700 }}>
                  {(mtx.三大合計?.net_oi ?? 0) >= 0 ? "▲" : "▼"}{" "}
                  {Math.abs(mtx.三大合計?.net_oi ?? 0).toLocaleString()}
                </span>
              </div>
              {inst.mtx_retail_proxy != null && (
                <div className="mrow" style={{ marginTop: 4 }}>
                  <span className="mlabel" style={{ color: "#f59e0b" }}>散戶代理*</span>
                  <span className={`mval ${inst.mtx_retail_proxy >= 0 ? "up" : "dn"}`}>
                    {inst.mtx_retail_proxy >= 0 ? "▲" : "▼"}{" "}
                    {Math.abs(inst.mtx_retail_proxy).toLocaleString()}
                  </span>
                </div>
              )}
              <div className="card-vol" style={{ marginTop: 8 }}>
                * 散戶代理 = 三大合計反向（非精確值，精確值需總未平倉）
              </div>
            </div>
          </div>
        </section>
      )}

      {/* ── 美股四大指數 ──────────────────────────── */}
      <section className="section">
        <h2 className="section-title">美股四大指數</h2>
        <div className="grid">
          {(["DJI", "SP500", "NASDAQ", "RUSSELL2000"] as const).map(
            (k) => q[k] && <QuoteCard key={k} q={q[k]} />
          )}
        </div>
      </section>

      {/* ── 亞洲市場 ──────────────────────────────── */}
      <section className="section">
        <h2 className="section-title">亞洲市場</h2>
        <div className="grid">
          {(["NIKKEI", "KOSPI"] as const).map(
            (k) => q[k] && <QuoteCard key={k} q={q[k]} />
          )}
        </div>
      </section>

      {/* ── 恐慌 / 波動指標 ───────────────────────── */}
      <section className="section">
        <h2 className="section-title">恐慌 / 波動指標</h2>
        <div className="gauge-row">
          {q["VIX"] && (
            <div className="card gauge-card">
              <Gauge
                id="vix-grad"
                value={q["VIX"].price}
                min={10}
                max={50}
                label="VIX 波動指數"
                colors={VIX_COLORS}
              />
              <div className={`card-change ${q["VIX"].change >= 0 ? "up" : "dn"}`}>
                {q["VIX"].change >= 0 ? "▲" : "▼"}{" "}
                {Math.abs(q["VIX"].change).toFixed(2)}{" "}
                ({q["VIX"].change >= 0 ? "+" : ""}{q["VIX"].pct.toFixed(2)}%)
              </div>
            </div>
          )}

          {fg.score != null && (
            <div className="card gauge-card">
              <Gauge
                id="fg-grad"
                value={fg.score}
                min={0}
                max={100}
                label="CNN Fear & Greed"
                colors={FG_COLORS}
              />
              <div
                className="fg-rating"
                style={{ color: fgRatingColor(fg.rating) }}
              >
                {fg.rating}
              </div>
              <div className="fg-history">
                {fg.previous_close  != null && <span>昨收 {fg.previous_close.toFixed(0)}</span>}
                {fg.previous_1_week != null && <span>上週 {fg.previous_1_week.toFixed(0)}</span>}
                {fg.previous_1_month != null && <span>上月 {fg.previous_1_month.toFixed(0)}</span>}
              </div>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
