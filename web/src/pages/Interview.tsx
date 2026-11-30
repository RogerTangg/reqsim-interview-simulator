import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, type CaseDetail } from '../api'

interface ChatLine {
  from: 'me' | 'them'
  text: string
}

export function Interview({
  caseId,
  onFinished,
}: {
  caseId: string
  onFinished: (sessionId: string, caseTitle: string) => void
}) {
  const [detail, setDetail] = useState<CaseDetail | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [maxTurns, setMaxTurns] = useState(12)
  const [active, setActive] = useState<string>('')
  const [chats, setChats] = useState<Record<string, ChatLine[]>>({})
  const [used, setUsed] = useState<Record<string, number>>({})
  const [draft, setDraft] = useState('')
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [writing, setWriting] = useState(false)
  const started = useRef(false)

  useEffect(() => {
    // StrictMode mounts effects twice in development; create only one session.
    if (started.current) return
    started.current = true
    Promise.all([api.getCase(caseId), api.createSession(caseId)])
      .then(([d, s]) => {
        setDetail(d)
        setSessionId(s.session_id)
        setMaxTurns(s.max_turns_per_stakeholder)
        setActive(d.stakeholders[0]?.id ?? '')
      })
      .catch((e: Error) => setError(e.message))
  }, [caseId])

  if (error && !detail) return <p className="page error">{error}</p>
  if (!detail || !sessionId) return <p className="page muted">準備訪談中…</p>

  const person = detail.stakeholders.find((s) => s.id === active)!
  const lines = chats[active] ?? []
  const left = maxTurns - (used[active] ?? 0)
  const totalUsed = Object.values(used).reduce((a, b) => a + b, 0)

  async function ask(e: FormEvent) {
    e.preventDefault()
    const text = draft.trim()
    if (!text || waiting || left <= 0 || !sessionId) return
    const who = active
    setDraft('')
    setError(null)
    setWaiting(true)
    setChats((c) => ({ ...c, [who]: [...(c[who] ?? []), { from: 'me', text }] }))
    try {
      const r = await api.sendMessage(sessionId, who, text)
      setChats((c) => ({ ...c, [who]: [...(c[who] ?? []), { from: 'them', text: r.reply }] }))
      setUsed((u) => ({ ...u, [who]: r.turns_used }))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setWaiting(false)
    }
  }

  if (writing) {
    return (
      <RequirementForm
        sessionId={sessionId}
        caseTitle={detail.title}
        chats={chats}
        names={Object.fromEntries(detail.stakeholders.map((s) => [s.id, s.name]))}
        onBack={() => setWriting(false)}
        onDone={() => onFinished(sessionId, detail.title)}
      />
    )
  }

  return (
    <section className="interview">
      <aside className="sidebar">
        <div className="case-brief">
          <h2>{detail.title}</h2>
          <p>{detail.background}</p>
          <p className="goal">目標：{detail.interview_goal}</p>
        </div>
        <ul className="people">
          {detail.stakeholders.map((s) => {
            const n = used[s.id] ?? 0
            return (
              <li key={s.id}>
                <button
                  className={s.id === active ? 'person active' : 'person'}
                  onClick={() => setActive(s.id)}
                  disabled={waiting}
                >
                  <span className="person-name">{s.name}</span>
                  <span className="person-role">{s.role}</span>
                  <span className="turns">
                    <span className="turns-bar">
                      <span style={{ width: `${(n / maxTurns) * 100}%` }} />
                    </span>
                    {n}/{maxTurns}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
        <button className="primary block" onClick={() => setWriting(true)} disabled={waiting}>
          結束訪談，整理需求
        </button>
        <p className="muted small">已問 {totalUsed} 題</p>
      </aside>

      <div className="chat">
        <div className="chat-head">
          <strong>{person.name}</strong>
          <span>{person.role}</span>
          <p className="muted small">{person.public_info}</p>
        </div>
        <div className="chat-log">
          {lines.length === 0 && (
            <p className="muted empty">還沒開始和{person.name}聊。先打個招呼，或從對方的工作問起。</p>
          )}
          {lines.map((l, i) => (
            <div key={i} className={`bubble ${l.from}`}>
              {l.text}
            </div>
          ))}
          {waiting && <div className="bubble them typing">…</div>}
        </div>
        {error && <p className="error">{error}</p>}
        <form className="composer" onSubmit={ask}>
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={left > 0 ? `問${person.name}一個問題…` : '這位受訪者的提問次數已用完'}
            maxLength={300}
            disabled={waiting || left <= 0}
            autoFocus
          />
          <button className="primary" disabled={waiting || left <= 0 || !draft.trim()}>
            送出
          </button>
        </form>
        <p className="muted small right">還可以問 {left} 題</p>
      </div>
    </section>
  )
}

function RequirementForm({
  sessionId,
  caseTitle,
  chats,
  names,
  onBack,
  onDone,
}: {
  sessionId: string
  caseTitle: string
  chats: Record<string, ChatLine[]>
  names: Record<string, string>
  onBack: () => void
  onDone: () => void
}) {
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const items = text
    .split('\n')
    .map((t) => t.replace(/^\s*(?:[-*•]|\d+[.、)])\s*/, '').trim())
    .filter(Boolean)

  async function submit() {
    if (items.length === 0) return
    setSending(true)
    setError(null)
    try {
      await api.submit(sessionId, items)
      onDone()
    } catch (e) {
      setError((e as Error).message)
      setSending(false)
    }
  }

  return (
    <section className="page form-page">
      <div>
        <h1>整理需求清單</h1>
        <p className="lead">
          {caseTitle}
          {'：把你在訪談中聽到的需求寫下來，一行一條。寫具體一點，說明系統應該做到什麼，' +
            '或必須遵守什麼規則或限制。'}
        </p>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={12}
          placeholder={'例如：\n尖峰時段要能暫停接外送單\n新人第一天就要能操作收銀'}
          disabled={sending}
        />
        <p className="muted small">目前 {items.length} 條（最多 30 條）</p>
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button onClick={onBack} disabled={sending}>
            回到訪談
          </button>
          <button
            className="primary"
            onClick={submit}
            disabled={sending || items.length === 0 || items.length > 30}
          >
            {sending ? '評分中，約需半分鐘…' : '提交並看結果'}
          </button>
        </div>
      </div>
      <aside className="transcript">
        <h2>訪談紀錄</h2>
        {Object.entries(chats).length === 0 && <p className="muted">沒有對話紀錄。</p>}
        {Object.entries(chats).map(([id, lines]) => (
          <div key={id}>
            <h3>{names[id]}</h3>
            {lines.map((l, i) => (
              <p key={i} className={l.from === 'me' ? 'q' : 'a'}>
                {l.from === 'me' ? '問：' : '答：'}
                {l.text}
              </p>
            ))}
          </div>
        ))}
      </aside>
    </section>
  )
}
