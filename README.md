# ReqSim 需求訪談模擬器

**用 LLM agent 扮演「藏著隱藏需求的利害關係人」，讓學生或「系統分析師 agent」進行需求訪談，並自動評估找到了幾成真正的需求。**

```mermaid
flowchart LR
    A["訪談者<br/>學生 或 分析師 agent<br/>（S1 開放式／S2 檢核表／S3 流程優先）"] -- 提問 --> J["RevealJudge<br/>判斷這題觸發哪些需求"]
    J -- 觸發的 id --> S[("InterviewSession<br/>已揭露清單<br/>（只由程式碼更新）")]
    S -- 只給已揭露的口語說法 --> P["PersonaAgent<br/>利害關係人"]
    P -- 回答 --> A
    A -- 訪談結束 --> E["Extractor／學生<br/>整理需求清單"]
    E --> G["Judge<br/>比對隱藏需求"]
    G --> M["Recall、Precision<br/>洩漏率、Recall@k、Recall^k"]
```

### 主要結果（3 個個案 × 3 種策略 × 3 次 = 27 次，Claude Haiku 5.5，總成本 US$1.08）

| 訪談策略 | Recall | Precision | Recall@3<br/>（至少一次找到） | Recall^3<br/>（三次都找到） | 洩漏率 |
|---|---|---|---|---|---|
| S1 開放式提問 | 0.40 ± 0.15 | 0.24 | 0.73 | 0.13 | 0.6% |
| **S2 檢核表** | **0.54** ± 0.13 | **0.29** | **0.80** | **0.23** | 0.9% |
| S3 流程優先 | 0.36 ± 0.07 | 0.22 | 0.60 | 0.13 | 0.3% |

<img src="results/fig1_recall_precision.png" alt="三種訪談策略的 Recall 與 Precision" width="560">

- **檢核表策略最好**，優勢同時出現在「問出來」與「整理出來」兩個階段；非功能需求找到 92%，另外兩種策略只有 42% 和 25%（不過非功能需求只有 4 條，每種策略 12 筆觀察值，請保守解讀）。
- **結果很不穩定：** 三次中至少找到一次的有 60–80%，三次都找到的只有 13–23%。
- **說出口的需求仍會在後段遺失：** 揭露的需求只有 64% 最後被找到；衝突中「少數意見」的一方一次都沒被找到。
- **評估本身可信：** 洩漏率 0.6%（目標 ≤ 5%），人工抽查 Judge 的一致率 92.6%（Cohen's κ = 0.85）。

完整數字與解讀見 [results/summary.md](results/summary.md)。

---

## 要解決的問題

- **教學面：** 系統分析課最難練習的是需求訪談。學生很少有機會面對真實的利害關係人，也沒有客觀的回饋告訴他「漏問了什麼」。
- **研究面：** LLM agent 越來越常被用來做需求分析。但 agent 能問出多少使用者沒有主動說出口的需求？不同訪談策略差多少？結果穩不穩定？目前缺少簡單、可重現的量測方式。

## 設計亮點：揭露控制寫在程式碼裡，不靠 prompt

每個個案事先寫好一份**隱藏需求清單**（標準答案）。人設 agent 一開始**完全看不到**任何隱藏需求。

每一輪的流程固定如下：

1. 訪談者提問。
2. RevealJudge 判斷這一題是否滿足某些需求的揭露條件。
3. **程式碼**把觸發的需求加入「已揭露清單」，並過濾掉不存在、不屬於這位受訪者或已揭露過的 id。
4. PersonaAgent 回答。它的 system prompt 只包含公開資訊，以及已揭露需求的口語說法。

所以人設不會提早洩漏需求，這是**架構上**的保證，而不是在 prompt 裡寫「請不要洩漏」。測試會模擬最壞情況：人設把它收到的整份 prompt 原封不動吐出來。即使如此，網頁 API 在提交前的回應中，也不會出現任何未揭露需求（[tests/test_api.py](tests/test_api.py)）。

同樣的原則也用在其他地方：

- 回覆長度上限、Judge 的一對一配對規則、需求編號，都由程式碼強制，不依賴模型遵守格式。
- 每次執行都記錄 git commit，以及當時是否有未提交的修改；27 次正式實驗都是在沒有未提交修改的狀態下執行的。

> 這個設計參考 Lauren Tan〈All Code Is Slop (Except Mine)〉演講的原則：能用確定性機制擋住的錯誤，就不要寫成文字提醒。

## 研究問題與方法

| 研究問題 | 量測方式 |
|---|---|
| RQ1：三種訪談策略在召回率、精確率與成本上有何差異？ | Recall、Precision、題數、成本 |
| RQ2：結果穩不穩定？ | Recall@3（至少一次找到）vs Recall^3（三次都找到），概念借自 τ-bench 的 pass^k |
| RQ3：哪些需求最常被漏掉？跨利害關係人的衝突能被發現嗎？ | 依難度、類別、衝突需求分組的找到率 |

- **個案：** 手搖飲店點餐系統、登山社活動報名、小型診所線上預約，各 3 位利害關係人、10 條隱藏需求，其中都有一組跨利害關係人的衝突需求。
- **實驗：** 分析師 agent 依序訪談每位利害關係人，每位最多 12 題；之後由 Extractor 整理需求，Judge 評分。
- **品質檢查：**
  - **洩漏率：** 人設在需求被觸發前就說出核心內容的比例。
  - **人工抽查：** 隨機抽 20% 的 Judge 判斷，由作者逐筆判斷同意與否，計算一致率與 Cohen's κ。

<img src="results/fig3_difficulty_category.png" alt="依難度與類別的找到率" width="760">

## 教學模式（網頁）

學生在網頁上選個案、訪談虛擬的利害關係人、寫下自己整理的需求，最後看到找到與漏掉的需求，以及每條漏掉的需求「可以怎麼問」。

| 訪談 | 結果 |
|---|---|
| <img src="docs/screenshots/2_interview.png" alt="訪談頁" width="420"> | <img src="docs/screenshots/4_result.png" alt="結果頁" width="420"> |

## 快速開始

需要 [uv](https://docs.astral.sh/uv/)、Node.js 18 以上，以及一把 Anthropic API key。

```bash
uv sync
cp .env.example .env              # 填入 ANTHROPIC_API_KEY

# 教學模式
(cd web && npm install && npm run build)
uv run reqsim serve               # http://127.0.0.1:8000

# 實驗模式
uv run reqsim validate cases/*.yaml
uv run reqsim run --case bubble-tea-pos --strategy S2      # 單次，輸出到 runs/scratch/
uv run reqsim experiment                                   # 27 次，先估算成本並詢問確認
uv run reqsim audit --sample 0.2                           # 人工抽查 Judge
uv run reqsim report                                       # 產生 results/ 的表格、圖表與 summary.md
```

模型、題數上限與預算設定在 [config.yaml](config.yaml)。測試不會呼叫真的 API：`uv run pytest`。

## 限制

- **個案：**
  - 隱藏需求與個案由 AI（Claude）協助撰寫初稿，作者審閱修改；個案只有 3 個，結果不代表真實的需求訪談。
  - 撰寫個案的模型與受測的 agent 同屬 Claude 系列，可能有偏誤（例如 agent 比較容易「猜中」同系列模型會寫的需求）。
  - 作者標記的難度和實際找到率不一致，難度標記不能當作實際難度。
- **模擬：**
  - 利害關係人由 LLM 扮演，行為和真人不同。
  - 揭露條件由 LLM 判斷，可能誤判。
  - 被判定找到的需求中，有 6% 其實沒有被揭露，多半是分析師自己提出常見解法、受訪者附和。
- **評分：**
  - Judge 也是 LLM。人工抽查一致率 92.6%，但仍有誤差，而且偏保守（不一致的 4 筆都是 Judge 判未找到），Recall 可能略為低估。
  - 人工抽查只由作者一人進行，沒有第二位評分者。
  - 目前的 Claude 模型不接受 `temperature=0`，同一份結果重新評分，Recall 曾出現 0.1 的差異。
- **實驗設計：**
  - 只用一個模型（Claude Haiku 5.5），結論不一定適用於其他模型。
  - 每個條件只跑 3 次，樣本數小，不做顯著性檢定，只描述趨勢。
  - prompt 是在試跑中調整後才凍結的，調整依據寫在 [docs/DECISIONS.md](docs/DECISIONS.md)，正式實驗期間沒有再修改。

## 專案結構

```
cases/            3 個個案 YAML（隱藏需求、揭露條件）
src/reqsim/       核心程式：揭露判斷、人設、分析師、整理、評分、指標、報告、API、CLI
src/reqsim/prompts/  各 agent 的 prompt 模板
runs/             27 次正式實驗的完整紀錄（逐字稿、揭露紀錄、評分、token 與成本）
results/          runs.csv、requirements.csv、4 張圖、summary.md、audit.csv
web/              React + Vite + TypeScript 前端
tests/            pytest（LLM 呼叫一律 mock）
docs/DECISIONS.md 25 項設計決定與偏離規格的理由
```

## 開發方式

- **分工：** 作者撰寫產品規格、審核每個 PR、執行人工抽查。程式碼與文件以 [Claude Code](https://claude.com/claude-code) 協助開發，每個 commit 都標註了共同作者。
- **流程：** 每個里程碑在獨立分支開發，經 PR 與 CI（ruff、mypy strict、pytest、前端 lint 與 build）通過後合併。
- **紀錄：** 開發中遇到的問題與修正，例如人設態度暗示隱藏需求、Judge 誤把泛泛需求配對到具體需求、API 呼叫卡住等，都記錄在 PR 描述與 [docs/DECISIONS.md](docs/DECISIONS.md)。
