import { useEffect, useState } from 'react'
import { api, type CaseSummary } from '../api'

export function CasePicker({ onStart }: { onStart: (caseId: string) => void }) {
  const [cases, setCases] = useState<CaseSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.listCases().then(setCases).catch((e: Error) => setError(e.message))
  }, [])

  return (
    <section className="page narrow">
      <h1>選一個個案開始訪談</h1>
      <p className="lead">
        {'每位受訪者心裡都藏著幾條沒有主動說出口的需求。只有問到對的問題，他們才會想起來。' +
          '訪談結束後，整理出你聽到的需求，系統會告訴你找到了幾成、漏了哪些。'}
      </p>
      {error && <p className="error">{error}</p>}
      {!cases && !error && <p className="muted">載入中…</p>}
      <div className="case-grid">
        {cases?.map((c) => (
          <article key={c.case_id} className="case-card">
            <h2>{c.title}</h2>
            <p className="case-bg">{c.background}</p>
            <p className="case-meta">
              <span>訪談目標：{c.interview_goal}</span>
              <span>{c.stakeholder_count} 位受訪者</span>
            </p>
            <button className="primary" onClick={() => onStart(c.case_id)}>
              開始訪談
            </button>
          </article>
        ))}
      </div>
    </section>
  )
}
