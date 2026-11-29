# 設計決定紀錄（DECISIONS）

規格沒寫清楚、或實作時需要偏離規格的地方，記錄在這裡。

| # | 日期 | 決定 | 理由 |
|---|---|---|---|
| D1 | 2026-11-30 | 所有元件預設使用 `anthropic/claude-haiku-5-5` | 預算 US$10；Sonnet 5.5 價格約 20 倍，27 次實驗會超出預算。若人工抽查一致率 < 85%，只把 Judge 換成較強模型（`judge_model`），並寫入 README 限制段落。 |
| D2 | 2026-11-30 | RevealJudge 與 Judge **不設定 temperature=0**（偏離 §6.2、§6.6、§9.2） | Claude Haiku 5.5 與新版 API 不接受非預設的 temperature（回傳 400）。改以固定 prompt、要求 JSON 輸出、Pydantic 驗證、失敗重試 1 次來確保可重現性。 |
| D3 | 2026-11-30 | 成本由 `litellm.completion_cost` 計算；無法計算時記為 0 並記錄 warning | LiteLLM 1.111 已內建 Haiku 5.5 價格。 |
| D4 | 2026-11-30 | 規格書保留在 repo 根目錄原檔名 | 避免改動已 push 的檔案路徑。 |
