# 設定與部署

FastAPI 後端 + Next.js 前端，使用 Docker Compose 一鍵啟動。

## 需求

- Docker Desktop（已內含 Compose）
- Python 3.12（僅本地開發需要）
- Node.js 20（僅本地開發需要）

---

## 一、Docker 啟動（建議方式）

```bash
docker compose build
docker compose up -d
```

- 後端：<http://localhost:8000>
- 前端：<http://localhost:3000>

停止：

```bash
docker compose down
```

---

## 二、本地開發（不用 Docker）

### 後端

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 前端

```bash
cd frontend
pnpm install
NEXT_PUBLIC_API_URL=http://localhost:8000 pnpm run dev
```

---

## 三、環境變數

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | 前端呼叫後端的位址 |
| `TZ` | `Asia/Taipei` | 後端容器時區 |

---

## 四、K棒功能設定（富邦 fubon_neo）

複製 `.env.example` 為 `.env`，填入富邦憑證：

```bash
cp .env.example .env
```

| 變數 | 說明 |
|------|------|
| `FUBON_ID` | 富邦身分證號（登入 ID） |
| `FUBON_PASSWORD` | 網路下單密碼 |
| `FUBON_CERT_HOST_PATH` | 憑證 `.pfx` 在本機的絕對路徑 |
| `FUBON_CERT_PASS` | 憑證密碼 |

憑證取得方式：富邦 e 點通 → 憑證管理 → 匯出 .pfx

---

## 五、API 端點

| 端點 | 說明 |
|------|------|
| `GET /health` | 健康檢查 |
| `GET /api/v1/market` | 所有報價 + 融資券 + 恐慌指數 |
| `GET /api/v1/market/{symbol}` | 單一指數（如 TAIEX、SP500） |
| `GET /api/v1/history?symbol=^TWII&period=1mo&interval=1d` | K 線歷史資料 |
| `GET /api/v1/margin` | TWSE 融資融券餘額 |
| `GET /api/v1/fear-greed` | CNN 恐慌貪婪指數 |
| `GET /api/v1/institutional` | TAIFEX 三大法人 + 散戶微台未平倉 |
