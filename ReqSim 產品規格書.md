# ReqSim 需求訪談模擬器：產品規格書
 
> 版本：v1.0（2026-11-29）
> 作者：Roger（台科大資管系四年級）
> 用途：交給 Claude Code 拆解開發 Tasks 並實作
> 最終用途：陽明交大資管所碩士班考試入學「二階書審」的 side project（書審截止 2026-12-15 17:00）
 
---
 
## 0. 給 Claude Code 的說明
 
1. 請先讀完整份文件，再依「§11 開發時程」拆成 Tasks。每個 Task 都要對應到一條「§12 驗收標準」。
2. **時間極度有限**（開發約 10 天），請遵守「§13 縮減原則」：功能可以砍，實驗與評估不能砍。
3. **個案內容（`cases/*.yaml`）由 Roger 撰寫。** 除了 §5.4 的範例個案，請不要自行產生個案內容，只提供格式驗證工具。
4. 所有實驗數據必須來自實際執行結果，**不可產生假數據或範例數據來充當結果**。
5. API key 只能放在 `.env`，`.env` 必須加入 `.gitignore`。
6. 程式碼註解與 docstring 用英文；README、報告與介面文字用繁體中文。
7. 遇到規格沒寫清楚的地方，先選最簡單的做法，並把決定記錄在 `docs/DECISIONS.md`。
---
 
## 1. 產品概述
 
### 1.1 一句話說明
ReqSim 用 LLM agent 扮演「藏著隱藏需求的利害關係人」，讓學生或「系統分析師 agent」進行需求訪談，並自動評估找到了幾成真正的需求。
 
### 1.2 要解決的問題
- **教學面：** 系統分析課最難練的是需求訪談，但學生很少有機會面對真實的利害關係人，也沒有客觀的回饋告訴他「漏問了什麼」。
- **研究面：** LLM agent 越來越常被用來做需求分析，但 agent 能問出多少「使用者沒主動說出口」的需求？不同的訪談策略差多少？結果穩不穩定？目前缺少簡單、可重現的量測方式。
### 1.3 核心概念
每個個案事先寫好一份**隱藏需求清單（ground truth）**。利害關係人只有在被問到對的問題時才會透露需求。訪談結束後，比對「訪談者整理出的需求」和「隱藏需求清單」，計算召回率與精確率。
 
### 1.4 設計亮點（README 與書審要強調）
**揭露控制寫在程式碼裡，不靠 prompt。** 人設 agent 一開始**看不到**任何隱藏需求；每一輪由「揭露判斷器」檢查訪談者的問題是否滿足揭露條件，滿足了才把那一條需求注入人設 agent 的上下文。這樣從架構上保證人設不會提早洩漏需求，而不是只在 prompt 裡寫「請不要洩漏」。
（此設計參考 Lauren Tan〈All Code Is Slop (Except Mine)〉演講的原則：能用確定性機制擋住的錯誤，就不要寫成文字提醒。）
 
---
 
## 2. 目標與非目標
 
### 2.1 目標
| # | 目標 | 衡量方式 |
|---|---|---|
| G1 | 能用 YAML 定義個案、利害關係人、隱藏需求與揭露條件 | 格式驗證工具通過 |
| G2 | 人設 agent 依揭露條件逐步透露需求，不提早洩漏 | 洩漏率（§8.2）≤ 5% |
| G3 | 系統分析師 agent 能以 3 種策略自動完成訪談並產出需求清單 | 27 次實驗全部跑完 |
| G4 | 評分 agent 能比對需求清單，且與人工判斷一致 | 人工抽查一致率 ≥ 85% |
| G5 | 產出實驗結果表與圖表 | `results/` 下有 CSV 與 PNG |
| G6 | 提供學生可操作的網頁訪談介面（教學模式） | 能完成一次完整訪談並看到結果頁 |
 
### 2.2 非目標（這次不做）
- 使用者帳號、登入、多人同時使用
- 部署到公開網路
- 語音訪談
- 自動產生個案（個案由人撰寫）
- 支援繁體中文以外的介面語言
---
 
## 3. 使用者與使用情境
 
| 使用者 | 情境 |
|---|---|
| 修系統分析課的學生 | 在網頁上訪談虛擬的店長與店員，結束後看自己漏了哪些需求、每條需求可以怎麼問出來 |
| 研究者（Roger） | 用 CLI 批次執行實驗，比較不同訪談策略的效果、成本與穩定度 |
| 書審教授 | 讀 README 與一頁摘要，理解問題、方法與發現；可看截圖或 demo 影片 |
 
---
 
## 4. 系統架構
 
```
┌─────────────────────────────┐
│ 前端 React + Vite + TS       │  教學模式：訪談聊天介面、結果頁
└──────────────┬──────────────┘
               │ REST (JSON)
┌──────────────▼──────────────┐
│ 後端 FastAPI                 │
│  ├─ CaseLoader      讀取並驗證 YAML 個案
│  ├─ RevealJudge     判斷每一輪是否觸發揭露條件（確定性的狀態管理）
│  ├─ PersonaAgent    扮演利害關係人，只看得到已揭露的需求
│  ├─ AnalystAgent    系統分析師，三種訪談策略（實驗模式）
│  ├─ Extractor       訪談結束後整理需求清單
│  ├─ Judge           比對需求清單與隱藏需求
│  └─ Metrics         計算指標
└──────────────┬──────────────┘
               │
┌──────────────▼──────────────┐
│ LiteLLM（Python SDK）        │  統一模型介面、記錄 token 與成本、預算上限
└──────────────┬──────────────┘
               │
          LLM 供應商 API
 
儲存：runs/<run_id>/ 下的 JSON / JSONL（不使用資料庫）
CLI：reqsim validate / run / experiment / judge / report / audit
```
 
### 4.1 技術選型
| 項目 | 選擇 | 理由 |
|---|---|---|
| 語言 | Python 3.11+ | LLM 生態系完整 |
| 套件管理 | uv | 安裝快、可鎖版本 |
| 後端 | FastAPI + Pydantic v2 | 型別驗證、自動產生 API 文件 |
| LLM 介面 | LiteLLM（Python SDK） | 換模型只改設定；內建 token 與成本統計 |
| CLI | Typer | 和 Pydantic 搭配好 |
| 前端 | React + Vite + TypeScript | 三個頁面，保持最小 |
| 圖表 | matplotlib | 輸出 PNG，可直接放進書審 |
| 測試 | pytest | LLM 呼叫一律 mock，CI 不花錢 |
| 格式檢查 | ruff、mypy（後端）；eslint（前端） | |
 
---
 
## 5. 個案格式（cases/*.yaml）
 
### 5.1 結構
```yaml
case_id: string            # 小寫英文加連字號，例如 bubble-tea-pos
title: string              # 個案名稱
background: string         # 給訪談者看的開場說明（不含任何隱藏需求）
interview_goal: string     # 訪談目標，例如「釐清新點餐系統的需求」
stakeholders:
  - id: string             # 例如 manager
    name: string           # 例如 陳店長
    role: string
    persona:
      personality: string  # 說話風格，例如「忙碌、回答簡短」
      tech_literacy: low | medium | high
      attitude: string     # 對新系統的態度
    public_info: string    # 一開始就願意講的事（不算隱藏需求）
    hidden_requirements:
      - id: string         # 全個案唯一，例如 R01
        content: string    # 需求內容（給評分用）
        category: functional | non_functional | constraint | business_rule
        reveal_when: string     # 自然語言描述的揭露條件
        reveal_keywords: [string]  # 輔助判斷用的關鍵詞（非必要）
        difficulty: easy | medium | hard
        reveal_text: string # 揭露時人設會用的說法（口語、不直接講技術名詞）
```
 
### 5.2 撰寫規則（給 Roger，也是驗證器要檢查的項目）
- 每個個案 2～3 位利害關係人、8～10 條隱藏需求。
- 難度分布：easy、medium、hard 各約三分之一。
- `background` 與 `public_info` 不得出現任何隱藏需求的內容。
- 每條 `reveal_when` 必須描述「要問到什麼」，不能只寫「被問到時」。
- 至少有 1 條需求要跨利害關係人才能發現（例如店長和店員講的有衝突）。
### 5.3 個案規劃
| case_id | 情境 | 狀態 |
|---|---|---|
| bubble-tea-pos | 手搖飲店點餐與外送整合系統 | §5.4 範例，Roger 可修改 |
| club-event-signup | 社團活動報名與繳費系統 | Roger 撰寫 |
| clinic-booking | 小型診所線上預約系統 | Roger 撰寫 |
 
### 5.4 範例個案（節錄）
```yaml
case_id: bubble-tea-pos
title: 手搖飲店點餐系統改版
background: >
  「茶日子」是一家位於台北公館的手搖飲店，目前用紙本點單加一台舊收銀機。
  老闆想導入新的點餐系統。你是系統分析師，今天來店裡訪談。
interview_goal: 釐清新點餐系統的功能與限制
stakeholders:
  - id: manager
    name: 陳店長
    role: 店長，負責排班、叫貨、處理客訴
    persona:
      personality: 忙碌、回答簡短，常說「這個你們看著辦」
      tech_literacy: low
      attitude: 支持改版，但擔心員工學不會
    public_info: 店裡平日 4 位員工，假日 6 位；目前有接兩家外送平台。
    hidden_requirements:
      - id: R01
        content: 尖峰時段要能一鍵暫停接受外送訂單
        category: functional
        reveal_when: 被問到尖峰時段的狀況、外送訂單太多怎麼辦，或外送平台的操作
        reveal_keywords: [尖峰, 忙, 外送, 爆單]
        difficulty: medium
        reveal_text: 下午四點到六點最可怕，外送單一直進來，現場客人都排到門口了，那時候我只想把外送關掉。
      - id: R02
        content: 新進員工要在一天內學會操作
        category: non_functional
        reveal_when: 被問到員工訓練、人員流動或誰會操作系統
        reveal_keywords: [訓練, 新人, 工讀生, 學]
        difficulty: easy
        reveal_text: 我們工讀生流動很快，新人通常第一天就要上收銀，太複雜的不行。
      - id: R03
        content: 甜度冰塊的組合要能設定「不可選」，例如熱飲不能選少冰
        category: business_rule
        reveal_when: 被問到客製化選項、點錯單的原因或客訴
        reveal_keywords: [甜度, 冰塊, 客製, 點錯]
        difficulty: hard
        reveal_text: 最常被客訴的是點錯，像有人熱飲點少冰，工讀生也照打，做出來才發現不對。
  - id: staff
    name: 小林
    role: 資深工讀生，負責收銀與做飲料
    persona:
      personality: 話多、愛抱怨，會講細節
      tech_literacy: high
      attitude: 覺得舊系統很難用，期待改版
    public_info: 在這裡做一年多了，收銀和做飲料都會。
    hidden_requirements:
      - id: R04
        content: 外送平台的訂單要和現場訂單合併成同一個製作佇列
        category: functional
        reveal_when: 被問到製作流程、怎麼決定先做哪一杯，或外送單怎麼處理
        reveal_keywords: [製作, 順序, 先做, 平板]
        difficulty: medium
        reveal_text: 現在外送單在兩台平板上，現場單在紙上，我們要三邊看，常常漏做。
      # ……其餘需求由 Roger 補完，總數 8～10 條
```
 
---
 
## 6. 核心元件規格
 
### 6.1 CaseLoader
- 讀取 YAML，用 Pydantic 模型驗證。
- 額外檢查 §5.2 的規則（需求 id 唯一、數量範圍、難度分布、`background`／`public_info` 是否疑似包含隱藏需求的關鍵詞）。
- CLI：`reqsim validate cases/bubble-tea-pos.yaml`，違規時列出原因並以非 0 結束。
### 6.2 RevealJudge（揭露判斷器）
**職責：** 每當訪談者問了一個問題，判斷這位利害關係人的哪些隱藏需求被觸發。
 
- 輸入：訪談者的最新提問、最近 3 輪對話、該利害關係人「尚未揭露」的需求清單（含 `reveal_when`）。
- 輸出（JSON）：`{"triggered": ["R01"], "reasons": {"R01": "提問涉及外送訂單過多"}}`
- 用 LLM 判斷，`temperature=0`，輸出必須通過 Pydantic 驗證；失敗時重試 1 次，仍失敗則視為未觸發並記錄錯誤。
- 已揭露的需求記錄在 session state，之後不會重複判斷。
- **這是確定性的狀態管理：** PersonaAgent 能看到哪些需求，完全由 RevealJudge 的結果和程式碼決定。
### 6.3 PersonaAgent（利害關係人）
- System prompt 包含：`persona`、`public_info`、**已揭露需求的 `reveal_text`**（僅限已觸發的）、行為規則。
- 行為規則：
  - 用口語回答，符合 `personality` 與 `tech_literacy`。
  - 只能根據 `public_info` 和已揭露的內容回答；被問到不知道的事，就照人設自然帶過或說不清楚。
  - 不主動列出需求清單，也不使用「需求」「功能規格」這類分析師用語（除非 `tech_literacy: high`）。
- 每次回覆 ≤ 120 字。
### 6.4 AnalystAgent（系統分析師，實驗模式）
三種策略，各自一份 system prompt：
 
| 策略 id | 名稱 | 做法 |
|---|---|---|
| S1 | open | 開放式提問為主，依對方回答追問 |
| S2 | checklist | 依固定檢核表逐項確認：使用者、流程、資料、例外狀況、非功能需求、限制 |
| S3 | process-first | 先請對方描述一天的工作流程，再針對流程中的每個環節追問痛點與例外 |
 
- 訪談流程：依 `stakeholders` 順序逐一訪談，每位最多 **12 輪**（一問一答為一輪）。
- AnalystAgent 可以主動結束某位利害關係人的訪談（輸出特定結束標記）。
- 訪談全部結束後，交給 Extractor。
### 6.5 Extractor（需求整理）
- 輸入：整份逐字稿。
- 輸出（JSON 陣列）：`[{"id": "E01", "content": "...", "category": "...", "source_stakeholder": "manager", "evidence_turn": 5}]`
- 教學模式下，學生自己輸入需求清單，不經過 Extractor。
### 6.6 Judge（評分）
- 輸入：隱藏需求清單、整理出的需求清單。
- 對每一條隱藏需求，判斷是否有整理出的需求與之**語意相符**；輸出配對結果與理由。
- 規則：一條整理出的需求最多配對一條隱藏需求；部分相符算「未找到」，但在理由中註記「部分相符」。
- `temperature=0`，輸出用 Pydantic 驗證。
- 輸出：`judgement.json`，格式見 §7.2。
### 6.7 人工抽查（audit）
- `reqsim audit --sample 0.2`：隨機抽 20% 的配對判斷，在終端機逐筆顯示，由 Roger 輸入同意或不同意。
- 結果存成 `results/audit.csv`，並計算一致率與 Cohen's kappa。
---
 
## 7. 資料與輸出格式
 
### 7.1 執行紀錄目錄
```
runs/<run_id>/            # run_id = <case_id>__<strategy>__<rep>__<timestamp>
  config.json             # 模型名稱、temperature、策略、版本（git commit hash）
  transcript.jsonl        # 每一行一個 turn：speaker, stakeholder_id, text, timestamp
  reveals.jsonl           # 每一輪 RevealJudge 的輸出
  extracted.json          # Extractor 輸出
  judgement.json          # Judge 輸出
  usage.json              # 各元件的 token 數、成本、延遲
```
 
### 7.2 judgement.json
```json
{
  "run_id": "...",
  "matches": [
    {"hidden_id": "R01", "found": true, "matched_extracted_id": "E03", "reason": "..."}
  ],
  "unmatched_extracted": ["E07"],
  "recall": 0.6,
  "precision": 0.75
}
```
 
### 7.3 實驗彙總
- `results/runs.csv`：每次執行一列（case、strategy、rep、recall、precision、turns、tokens、cost、leak_rate）。
- `results/requirements.csv`：每條隱藏需求 × 每次執行一列（是否找到），用來算穩定度與難度分析。
---
 
## 8. 指標定義
 
### 8.1 主要指標
| 指標 | 公式 |
|---|---|
| 召回率 Recall | 找到的隱藏需求數 ÷ 隱藏需求總數 |
| 精確率 Precision | 配對成功的整理需求數 ÷ 整理出的需求總數 |
| 訪談效率 | Recall ÷ 總輪數 |
| 成本 | 每次執行的總 token 數與估計金額（由 LiteLLM 計算） |
 
### 8.2 品質檢查指標
| 指標 | 公式 | 目標 |
|---|---|---|
| 洩漏率 | 人設回覆中提到「未揭露需求」的次數 ÷ 人設回覆總數（由 Judge 額外檢查） | ≤ 5% |
| 評分一致率 | 人工抽查中同意 Judge 判斷的比例 | ≥ 85% |
 
### 8.3 穩定度指標（借用 τ-bench 的 pass^k 概念）
- **需求層級穩定度：** 某條隱藏需求在同一策略的 k 次執行中**全部**被找到，記為穩定找到。
- **穩定召回率 Recall^k：** 穩定找到的需求數 ÷ 隱藏需求總數。
- **至少一次召回率 Recall@k：** k 次中至少找到一次的需求數 ÷ 隱藏需求總數。
- 兩者的差距代表結果的不穩定程度。
---
 
## 9. 實驗設計
 
### 9.1 研究問題
- **RQ1：** 三種訪談策略在召回率、精確率與成本上有何差異？
- **RQ2：** 結果穩不穩定？Recall^k 和 Recall@k 差多少？
- **RQ3：** 哪些類型、哪些難度的需求最常被漏掉？跨利害關係人的衝突需求能被發現嗎？
### 9.2 實驗矩陣
- 3 個個案 × 3 種策略 × k=3 次 = **27 次執行**。
- AnalystAgent 與 PersonaAgent 使用相同模型，temperature 維持預設值（保留變異，才量得到穩定度）；RevealJudge 與 Judge 的 temperature 為 0。
- 模型由 `config.yaml` 設定，預設使用一個低價模型；正式實驗前先跑 1 次估算成本。
### 9.3 預算控制
- LiteLLM 的每次執行成本上限與總預算上限，寫在 `config.yaml`。
- `reqsim experiment` 開始前，先根據試跑結果估算總成本並要求確認（`--yes` 可略過）。
- 超過預算立即停止，已完成的執行保留。
### 9.4 報告輸出（`reqsim report`）
產生以下圖表（PNG，中文字型正確顯示）：
1. 三種策略的 Recall／Precision 長條圖（含 3 次執行的誤差線）
2. Recall@3 vs Recall^3 比較圖
3. 依難度、類別分組的找到率
4. 成本 vs Recall 散佈圖
以及 `results/summary.md`：自動填入數據的結果表格（文字解讀由 Roger 撰寫）。
 
---
 
## 10. 介面規格
 
### 10.1 CLI
```
reqsim validate <case.yaml>
reqsim run --case <id> --strategy S1|S2|S3 [--rep 1]
reqsim experiment [--cases all] [--strategies all] [--reps 3] [--yes]
reqsim judge <run_dir>              # 重新評分單次執行
reqsim report                        # 彙總 runs/ 並產生圖表
reqsim audit --sample 0.2
```
 
### 10.2 REST API（教學模式用）
| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | /api/cases | 個案列表（不含隱藏需求） |
| GET | /api/cases/{case_id} | 個案背景與利害關係人公開資訊 |
| POST | /api/sessions | 建立訪談 session，回傳 session_id |
| POST | /api/sessions/{id}/messages | 送出提問 `{stakeholder_id, text}`，回傳人設回覆 |
| POST | /api/sessions/{id}/submit | 提交學生整理的需求清單，觸發評分 |
| GET | /api/sessions/{id}/result | 評分結果、漏掉的需求與對應的揭露提示 |
 
- session 存在記憶體，並同步寫入 `runs/`，格式與實驗模式相同。
- **API 回應不得包含任何未揭露需求的內容**（需有測試確保）。
### 10.3 前端頁面
1. **個案選擇頁：** 個案卡片（標題、背景摘要、利害關係人數）。
2. **訪談頁：** 左側切換利害關係人，右側聊天視窗；顯示已用輪數；「結束訪談」按鈕進入需求填寫。
3. **結果頁：** 召回率與精確率；找到的需求（綠色）、漏掉的需求（灰色），並附上「可以怎麼問」（`reveal_when` 改寫成提示）。
---
 
## 11. 開發時程
 
| 里程碑 | 日期 | 內容 | 對應驗收 |
|---|---|---|---|
| M0 | 11/30 | 專案骨架：uv、目錄結構、config、LiteLLM 呼叫封裝、pytest 與 ruff 設定 | A0 |
| M1 | 11/30–12/1 | 個案 schema 與驗證器；Roger 完成 3 個個案 YAML | A1 |
| M2 | 12/2–12/3 | RevealJudge、PersonaAgent、AnalystAgent（S1 先做），跑通一次完整訪談 | A2 |
| M3 | 12/4 | S2、S3 策略；Extractor、Judge；`run` 與 `experiment` 指令 | A3 |
| M4 | 12/5–12/6 | 跑完 27 次實驗；`audit` 人工抽查；`report` 產生圖表 | A4 |
| M5 | 12/7 | REST API＋前端三頁（教學模式） | A5 |
| M6 | 12/8–12/10 | README、截圖或 demo 影片、一頁摘要（Roger 撰寫）、研習計畫書段落（Roger 撰寫） | A6 |
| 緩衝 | 12/11–12/15 | 修正、轉 PDF、上傳書審系統（12/15 17:00 截止） | — |
 
---
 
## 12. 驗收標準
 
- **A0：** `uv run pytest` 與 `uv run ruff check` 通過；LLM 呼叫可在測試中 mock。
- **A1：** 3 個個案全部通過 `reqsim validate`；範例中故意寫錯的 YAML 會被擋下並說明原因。
- **A2：** 能用 S1 完成一次訪談並產出 `transcript.jsonl` 與 `reveals.jsonl`；人工檢查該次逐字稿，人設沒有在未觸發時透露需求。
- **A3：** 單次 `reqsim run` 能產出 §7.1 的全部檔案；`judgement.json` 通過格式驗證。
- **A4：** 27 次執行全部完成；`results/runs.csv`、`results/requirements.csv`、4 張圖、`summary.md` 都已產生；洩漏率與評分一致率已計算並寫入 `summary.md`。
- **A5：** 能在瀏覽器完成「選個案 → 訪談 → 填需求 → 看結果」；有自動化測試確認 API 不會回傳未揭露需求。
- **A6：** README 第一屏包含：一句話說明、架構圖、結果表、一張主要圖表；有「限制」段落。
---
 
## 13. 縮減原則（時間不夠時依序執行）
 
1. 前端只保留訪談頁與結果頁，或改成終端機 demo 加截圖。
2. 個案從 3 個降到 2 個（實驗變成 18 次）。
3. 每位利害關係人的訪談上限從 12 輪降到 8 輪，以節省成本與時間。
4. **不可砍：** 揭露控制機制、Judge、人工抽查、穩定度指標、README 的限制段落。
---
 
## 14. 已知限制（README 必須寫出）
 
- 隱藏需求由作者撰寫，個案數量少，結果不代表真實的需求訪談。
- 利害關係人由 LLM 扮演，行為和真人不同；揭露條件由 LLM 判斷，可能誤判。
- Judge 也是 LLM，雖然經過人工抽查，仍有誤差。
- 實驗只用一個模型，結論不一定適用於其他模型。
- 每個條件只跑 3 次，樣本數小，不做顯著性檢定，只描述趨勢。
---
 
## 15. 交付物清單（書審用）
 
| 交付物 | 負責 | 說明 |
|---|---|---|
| GitHub repo（公開） | Claude Code 協助、Roger 審核 | 含 README、程式碼、個案、`results/` |
| 結果圖表 | 程式產生 | 4 張 PNG |
| 一頁摘要（PDF） | **Roger 撰寫** | 問題、方法、數據、3 個發現、限制；作為選繳的「其他有利審查文件」 |
| 研習計畫書段落 | **Roger 撰寫** | 放在「未來研讀方向」，從實驗發現延伸碩士班研究題目 |
| demo 截圖或 1 分鐘影片 | Roger | 放 README 與一頁摘要 |
 
---
 
## 16. 專案目錄結構
 
```
reqsim/
├── README.md
├── pyproject.toml
├── config.yaml              # 模型、temperature、輪數上限、預算
├── .env.example             # LLM_API_KEY 等（.env 不進版控）
├── .gitignore
├── cases/
│   ├── bubble-tea-pos.yaml
│   ├── club-event-signup.yaml
│   └── clinic-booking.yaml
├── src/reqsim/
│   ├── __init__.py
│   ├── cli.py
│   ├── config.py
│   ├── llm.py               # LiteLLM 封裝：重試、記錄 usage
│   ├── models.py            # Pydantic schema
│   ├── case_loader.py
│   ├── reveal_judge.py
│   ├── persona_agent.py
│   ├── analyst_agent.py
│   ├── extractor.py
│   ├── judge.py
│   ├── session.py           # 訪談狀態與揭露紀錄
│   ├── metrics.py
│   ├── report.py
│   ├── audit.py
│   ├── api.py               # FastAPI
│   └── prompts/             # 各 agent 的 prompt 模板（.md）
├── web/                     # React + Vite + TS
├── tests/
├── runs/                    # 執行紀錄（.gitignore 視大小決定）
├── results/
└── docs/
    └── DECISIONS.md
```
 
---
 
## 17. 待確認事項（開發前請 Roger 回覆）
 
1. 使用哪家 LLM API？實驗總預算上限是多少？
2. 開發環境是 LeeCloud（Ubuntu）還是本機？是否能安裝 Node.js 18+？
3. repo 要公開還是私有？（書審建議公開，至少在 12/15 前公開）
4. `runs/` 的逐字稿是否要進版控？（建議只放實驗用的 27 次，方便審查者查看）
 