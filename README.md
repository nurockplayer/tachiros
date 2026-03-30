# Market Dashboard

個人用市場監控儀表板，FastAPI 後端 + Next.js 前端。

## 🚀 系統功能與技術亮點

### 1. 專業級時序數據架構 (Time-Series Powerhouse)

- **TimescaleDB 核心**：利用 PostgreSQL 的時序擴展，實現高性能數據存儲。
- **自動化連續聚合 (Continuous Aggregates)**：底層自動將 1m 原始資料聚合為 5m, 15m, 1h, 1d K 線，前端查詢大週期圖表時無需即時運算，響應速度極快。
- **智能運維策略**：內建數據壓縮 (Compression) 與保留政策 (Retention Policy)，自動清理舊資料並節省 90% 以上磁碟空間。

### 2. 高可靠雙模行情引擎 (Dual-Broker Fallback)

- **無縫切換機制**：Worker 啟動時自動檢測。環境具備 `.pfx` 憑證時啟動 **Fubon Neo (富邦)** 下單等級行情；若無憑證則自動退回 **Fugle (富果) API Key** 模式，確保看盤服務永不中斷。
- **實時流式處理**：自研 `KBarAggregator` 邏輯，將 Tick-by-Tick 原始報價即時聚合為標準 K 棒。

### 3. 全異步高效能後端 (Async FastAPI)

- **全異步驅動**：基於 FastAPI + Asyncio + HTTPX，背景任務定時抓取多樣化金融數據（yfinance, TWSE, TAIFEX, CNN）。
- **非阻塞設計**：針對同步阻塞庫（如 `yfinance`）使用 `asyncio.to_thread` 隔離，確保高頻數據處理時 API 依然保持毫秒級響應。
- **即時通訊**：整合 Redis Pub/Sub，透過 WebSocket 將最新報價秒級推送到前端。

### 4. 現代化開發工具鏈 (Rust-Powered DX)

- **極速工具**：使用 `uv` 管理 Python 依賴，`Ruff` 進行代碼檢查與格式化（均為 Rust 編寫，速度提升數十倍）。
- **容器化部署**：完整的 Docker Compose 配置，包含資料庫初始化、自動擴展與環境變數隔離。

### 5. 全方位市場監控

- **多樣化指標**：除 K 線外，整合了融資融券、三大法人期貨留倉、散戶多空比（微台指代理值）以及 CNN 恐慌貪婪指數。
- **專業圖表**：前端採用 `lightweight-charts` (TradingView 同款) 與 `Recharts` 提供流暢的互動體驗。

## 📊 追蹤資料內容

### 台灣市場

- 台股加權指數（^TWII）
- 台指期近月（TXF=F）
- TWSE 融資融券餘額（每日收盤後更新）
- TAIFEX 三大法人台指期多空未平倉（外資/投信/自營商）
- 散戶微台指淨口數（MTX）

### 美股

- 道瓊（^DJI）、S&P500（^GSPC）、NASDAQ（^IXIC）、Russell 2000（^RUT）

### 亞洲市場

- 日經（^N225）、韓股（^KS11）

### 波動指標

- VIX 恐慌指數（^VIX）
- CNN Fear & Greed Index

## 🚀 快速啟動 (Quick Start)

請確保您的環境已安裝 **Docker** 與 **Docker Compose**。

### 1. 複製環境變數範本

```bash
cp .env.example .env
```

編輯 `.env` 並根據您的需求填入設定：

- **看盤模式 (Fugle)**：填入 `FUGLE_API_KEY`。
- **交易模式 (Fubon)**：填入 `FUBON_ID`, `FUBON_PASSWORD`, `FUBON_CERT_PASS`。

### 2. 準備憑證資料夾

即使不使用富邦憑證，也請建立此資料夾以利 Docker 正確掛載：

```bash
mkdir certs
```

*若有富邦憑證，請將 `.pfx` 檔案放入 `./certs/fubon.pfx`。*

### 3. 一鍵啟動系統

```bash
docker compose up -d --build
```

### 4. 訪問服務

- **前端儀表板**：<http://localhost:3000>
- **後端 API 文件 (Swagger)**：<http://localhost:8000/docs>
- **健康檢查**：<http://localhost:8000/health>

### 5. 查看日誌 (Troubleshooting)

若 K 線圖未顯示數據，請檢查 Worker 的運作狀況：

```bash
docker logs -f market-kline-worker
```

詳細配置與架構說明請參閱 docs/configuration.md。

## 資料來源

| 資料 | 來源 |
|------|------|
| 指數報價 | Yahoo Finance (yfinance) |
| 融資融券 | TWSE Open API |
| 三大法人 / 散戶微台 | TAIFEX Open API |
| 恐慌貪婪指數 | CNN |
