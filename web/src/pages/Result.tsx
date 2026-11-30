import { useEffect, useState } from 'react'
import { api, type ResultResponse } from '../api'

const pct = (x: number) => `${Math.round(x * 100)}%`

export function Result({
  sessionId,
  caseTitle,
  onRestart,
}: {
  sessionId: string
  caseTitle: string
  onRestart: () => void
}) {
  const [result, setResult] = useState<ResultResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getResult(sessionId).then(setResult).catch((e: Error) => setError(e.message))
  }, [sessionId])

  if (error) return <p className="page error">{error}</p>
  if (!result) return <p className="page muted">載入結果中…</p>

  const total = result.found.length + result.missed.length

  return (
    <section className="page narrow">
      <h1>{caseTitle}：訪談結果</h1>
      <div className="scores">
        <div className="score">
          <span className="score-value">{pct(result.recall)}</span>
          <span className="score-label">
            召回率
            <small>
              找到 {result.found.length}／{total} 條隱藏需求
            </small>
          </span>
        </div>
        <div className="score">
          <span className="score-value">{pct(result.precision)}</span>
          <span className="score-label">
            精確率
            <small>你寫的需求中，對到隱藏需求的比例</small>
          </span>
        </div>
      </div>

      <h2 className="section-title found-title">找到的需求（{result.found.length}）</h2>
      {result.found.length === 0 && <p className="muted">這次沒有找到隱藏需求，下次試試問得更具體。</p>}
      <ul className="req-list">
        {result.found.map((f) => (
          <li key={f.hidden_id} className="req found">
            <p className="req-content">{f.content}</p>
            <p className="req-meta">
              {f.stakeholder_name}｜你寫的是：「{f.matched_text}」
            </p>
          </li>
        ))}
      </ul>

      <h2 className="section-title">漏掉的需求（{result.missed.length}）</h2>
      <ul className="req-list">
        {result.missed.map((m) => (
          <li key={m.hidden_id} className="req missed">
            <p className="req-content">
              {m.content}
              {m.partial && <span className="tag">差一點</span>}
            </p>
            <p className="req-hint">💡 {m.hint}</p>
            {m.partial && <p className="req-meta">評分說明：{m.reason}</p>}
          </li>
        ))}
      </ul>

      {result.unmatched_submissions.length > 0 && (
        <>
          <h2 className="section-title">沒有對到隱藏需求的項目（{result.unmatched_submissions.length}）</h2>
          <p className="muted small">
            這些不一定是錯的，可能是個案沒有設計到的需求，也可能是太籠統或不是受訪者真正在意的事。
          </p>
          <ul className="plain-list">
            {result.unmatched_submissions.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </>
      )}

      <div className="actions">
        <button className="primary" onClick={onRestart}>
          再訪談一次
        </button>
      </div>
    </section>
  )
}
