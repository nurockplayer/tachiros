# 資料庫設計 (Database Design)

系統使用 **TimescaleDB**，透過 `backend/init.sql` 進行初始化。

## Hypertable: `klines_1m`

這是系統中最核心的表，儲存所有商品的 1 分鐘原始數據。
- **自動壓縮**: 7 天前的資料會自動壓縮，節省約 90% 的磁碟空間。
- **數據保留**: 設定了 30 天的保留政策 (`Retention Policy`)，自動清理過期的原始 1m 資料，防止硬碟爆滿。

## 連續聚合 (Continuous Aggregates)

為了極大化查詢效能，系統不直接計算大週期的 K 線，而是利用 TimescaleDB 的 Materialized Views：

- `klines_5m`: 每 1 分鐘自動增量更新。
- `klines_15m`: 每 5 分鐘更新一次。
- `klines_1h`: 每 30 分鐘更新一次。
- `klines_1d`: 每 1 小時更新一次。

## 效能實踐

1.  **複合索引**: `(symbol, ts DESC)` 確保針對特定商品的最新數據查詢能在毫秒級完成。
2.  **預約計算**: 前端在切換 1 小時線或日線時，是直接讀取已經算好的 View，反應速度極快。

## 維護指令
若需手動刷新聚合數據：
```sql
CALL refresh_continuous_aggregate('klines_5m', NULL, NULL);
```