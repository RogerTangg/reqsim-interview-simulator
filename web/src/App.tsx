import { useState } from 'react'
import { CasePicker } from './pages/CasePicker'
import { Interview } from './pages/Interview'
import { Result } from './pages/Result'

type Page =
  | { name: 'pick' }
  | { name: 'interview'; caseId: string }
  | { name: 'result'; sessionId: string; caseTitle: string }

export default function App() {
  const [page, setPage] = useState<Page>({ name: 'pick' })

  return (
    <div className="app">
      <header className="topbar">
        <button className="brand" onClick={() => setPage({ name: 'pick' })}>
          ReqSim <span>需求訪談模擬器</span>
        </button>
      </header>
      <main>
        {page.name === 'pick' && (
          <CasePicker onStart={(caseId) => setPage({ name: 'interview', caseId })} />
        )}
        {page.name === 'interview' && (
          <Interview
            caseId={page.caseId}
            onFinished={(sessionId, caseTitle) =>
              setPage({ name: 'result', sessionId, caseTitle })
            }
          />
        )}
        {page.name === 'result' && (
          <Result
            sessionId={page.sessionId}
            caseTitle={page.caseTitle}
            onRestart={() => setPage({ name: 'pick' })}
          />
        )}
      </main>
    </div>
  )
}
