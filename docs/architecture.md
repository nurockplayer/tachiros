# 系統架構 (System Architecture)

本系統採用微服務架構，透過 Docker Compose 進行協調。

## 服務組成

1.  **Frontend (Next.js 14)**:
    - 提供視覺化儀表板。
    - 使用 Recharts 繪製指標，Lightweight Charts 繪製即時 K 線。
2.  **Backend (FastAPI)**:
    - 主控中心，負責定時抓取全球指數 (yfinance)、融資融券 (TWSE)、法人部位 (TAIFEX) 及恐慌指數 (CNN)。
    - 提供 REST API 給前端呼叫。
3.  **Kline Worker (Python)**:
    - 高頻數據處理單元。
    - 負責串接富邦 Neo API 或 Fugle Market Data。
    - 將 1 分鐘 K 線寫入資料庫並透過 Redis Pub/Sub 推送即時更新。
4.  **TimescaleDB (PostgreSQL)**:
    - 專為時序數據優化的資料庫。
    - 自動處理 K 線的連續聚合 (1m -> 5m, 1h, 1d)。
5.  **Redis**:
    - 作為即時數據的緩衝與訊息發佈管道 (Pub/Sub)。

## 數據流向

- **市場指標**: API (TWSE/CNN) -> Backend Task -> Memory Cache -> Frontend API
- **即時 K 線**: Broker API -> Kline Worker -> TimescaleDB (儲存) & Redis (發佈) -> WebSocket -> Frontend

## 技術棧優化
- 使用 `uv` (Rust-based) 加速 Python 依賴與環境管理。
- 使用 `Ruff` (Rust-based) 作為極速 Linter 與 Formatter。
- 使用 `pnpm` 管理前端套件。
- 針對金融數據優化了 `_int()` 轉換邏輯，容錯處理逗號與百分比。