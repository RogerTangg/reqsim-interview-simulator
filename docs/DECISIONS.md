# 設計決定紀錄（DECISIONS）

規格沒寫清楚、或實作時需要偏離規格的地方，記錄在這裡。

| # | 日期 | 決定 | 理由 |
|---|---|---|---|
| D1 | 2026-11-30 | 所有元件預設使用 `anthropic/claude-haiku-5-5` | 預算 US$10；Sonnet 5.5 價格約 20 倍，27 次實驗會超出預算。若人工抽查一致率 < 85%，只把 Judge 換成較強模型（`judge_model`），並寫入 README 限制段落。 |
| D2 | 2026-11-30 | RevealJudge 與 Judge **不設定 temperature=0**（偏離 §6.2、§6.6、§9.2） | Claude Haiku 5.5 與新版 API 不接受非預設的 temperature（回傳 400）。改以固定 prompt、要求 JSON 輸出、Pydantic 驗證、失敗重試 1 次來確保可重現性。 |
| D3 | 2026-11-30 | 成本由 `litellm.completion_cost` 計算；無法計算時記為 0 並記錄 warning | LiteLLM 1.111 已內建 Haiku 5.5 價格。 |
| D4 | 2026-11-30 | 規格書保留在 repo 根目錄原檔名 | 避免改動已 push 的檔案路徑。 |
| D5 | 2026-11-30 | 在 schema 新增選填欄位 `cross_stakeholder: bool`，驗證器要求每個個案至少 1 條為 true | §5.2 要求「至少 1 條需求要跨利害關係人才能發現」，但 §5.1 沒有欄位可以標記。三個個案都設計成「一對衝突需求」，分屬兩位利害關係人，兩條都標記。 |
| D6 | 2026-11-30 | `background`／`public_info` 若**直接包含**需求的 `content` 或 `reveal_text` → 錯誤；只出現 `reveal_keywords` → 警告（不擋） | §5.4 範例本身就在 `public_info` 寫了「外送平台」（R01 的關鍵詞），關鍵詞太短、容易誤判，所以只當作提醒。 |
| D7 | 2026-11-30 | 難度分布規則：每種難度的條數與 n/3 相差不超過 1.5 | 把「各約三分之一」寫成可檢查的條件；8～10 條時，每種難度允許 2～4 條。 |
| D8 | 2026-11-30 | 三個個案 YAML 由 Claude Code 依 Roger 的要求撰寫初稿，Roger 審閱與修改（偏離 §0.3） | Roger 時間有限，改為由 Roger 審閱。README 的限制段落必須寫明「個案由 AI 協助撰寫、作者審閱」，並說明個案與受測 agent 同屬 Claude 系列模型，可能有偏誤。 |
