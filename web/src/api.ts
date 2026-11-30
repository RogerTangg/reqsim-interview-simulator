// Typed client for the ReqSim teaching-mode API (spec §10.2).

export interface CaseSummary {
  case_id: string
  title: string
  background: string
  interview_goal: string
  stakeholder_count: number
}

export interface StakeholderPublic {
  id: string
  name: string
  role: string
  public_info: string
}

export interface CaseDetail {
  case_id: string
  title: string
  background: string
  interview_goal: string
  stakeholders: StakeholderPublic[]
}

export interface SessionCreated {
  session_id: string
  case_id: string
  max_turns_per_stakeholder: number
}

export interface MessageResponse {
  stakeholder_id: string
  reply: string
  turns_used: number
  turns_left: number
}

export interface FoundItem {
  hidden_id: string
  content: string
  stakeholder_name: string
  matched_text: string
}

export interface MissedItem {
  hidden_id: string
  content: string
  stakeholder_name: string
  hint: string
  partial: boolean
  reason: string
}

export interface ResultResponse {
  recall: number
  precision: number
  found: FoundItem[]
  missed: MissedItem[]
  unmatched_submissions: string[]
  turns_used: Record<string, number>
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    let message = `伺服器錯誤（${res.status}）`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // keep the generic message
    }
    throw new Error(message)
  }
  return res.json() as Promise<T>
}

export const api = {
  listCases: () => request<CaseSummary[]>('/api/cases'),
  getCase: (caseId: string) => request<CaseDetail>(`/api/cases/${caseId}`),
  createSession: (caseId: string) =>
    request<SessionCreated>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify({ case_id: caseId }),
    }),
  sendMessage: (sessionId: string, stakeholderId: string, text: string) =>
    request<MessageResponse>(`/api/sessions/${sessionId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ stakeholder_id: stakeholderId, text }),
    }),
  submit: (sessionId: string, requirements: string[]) =>
    request<{ recall: number; precision: number }>(`/api/sessions/${sessionId}/submit`, {
      method: 'POST',
      body: JSON.stringify({ requirements }),
    }),
  getResult: (sessionId: string) => request<ResultResponse>(`/api/sessions/${sessionId}/result`),
}
