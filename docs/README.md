# Tachiros 股票數據監控系統

Tachiros 是一個整合台股、美股指數、期貨 K 線以及市場情緒指標的自動化監控系統。

## 快速開始

1. **環境配置**：
   複製 `.env.example` 為 `.env` 並填入必要的 API Key 或憑證路徑。
   ```bash
   cp .env.example .env
   mkdir certs
   ```

2. **啟動系統**：
   使用 Docker Compose 一鍵啟動所有服務：
   ```bash
   docker compose up -d --build
   ```

## 文件目錄

- 系統架構 - 服務組成與數據流向。
- 配置說明 - 環境變數與富邦/富果切換邏輯。
- 資料庫設計 - TimescaleDB Hypertables 與自動聚合。
- API 說明 - 後端提供的 REST 與 WebSocket 接口。