# 配置說明 (Configuration)

系統透過 `.env` 檔案管理所有敏感資訊與路徑。

## 數據源雙備援機制 (Fubon / Fugle Fallback)

`kline_worker` 具備自動檢測邏輯，允許在沒有富邦下單憑證的情況下退回看盤模式：

1.  **優先級 1：Fubon Neo API**
    - 需提供 `FUBON_ID`, `FUBON_PASSWORD`。
    - 需將 `.pfx` 憑證放入 `./certs` 資料夾。
    - Docker 會掛載整個 `certs/` 目錄。若偵測到 `/certs/fubon.pfx` 存在，則啟動富邦模式。

2.  **優先級 2：Fugle Market Data API**
    - 若無憑證檔案，系統會檢查 `FUGLE_API_KEY`。
    - 此模式僅供看盤，無需憑證，適合 Linux/Docker 環境部署。

## 重要環境變數

| 變數名 | 說明 | 預設/範例 |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | 資料庫密碼 | `changeme` |
| `FUGLE_API_KEY` | 富果行情 API Key | - |
| `NEXT_PUBLIC_API_URL` | 前端呼叫 API 的位址 | `http://localhost:8000` |

## 注意事項
- `NEXT_PUBLIC_API_URL` 在開發環境通常設為 `localhost`，因為瀏覽器是在用戶端執行連線。
- 請務必將 `certs/` 加入 `.gitignore` 以防憑證外洩。