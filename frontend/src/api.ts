export type Identity = { subject: string; tenant: string; role: 'admin' | 'employee'; name: string }
export type DocumentRecord = {
  id: string
  title: string
  version: string
  status: string
  progress: number
  visibility: 'workspace' | 'admin'
  equipment_code?: string | null
  created_at: string
  error?: string | null
  current?: boolean
}
export type Citation = { document_id: string; title: string; version: string; page: number; excerpt: string }
export type Conversation = { id: string; title: string; created_at: string }
export type Comparison = {
  title: string
  first_version: string
  second_version: string
  changes: string[]
  truncated: boolean
}
export type MaintenanceReport = {
  equipment: Equipment | null
  maintenance: Maintenance[]
  documents: Citation[]
}
export type AnswerMode = 'extractive' | 'generative'
export type GenerationStatus = 'generated' | 'not_needed' | 'unavailable' | 'rejected'

export type Message = {
  id?: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  status?: 'answered' | 'insufficient' | 'conflict'
  answer_mode?: AnswerMode | null
  generation_status?: GenerationStatus | null
  tools?: string[]
  report?: MaintenanceReport | null
  comparison?: Comparison | { status: 'unavailable' } | null
}
export type Equipment = { code: string; name: string; description: string }
export type Maintenance = { id: string; serviced_on: string; description: string }
export type AdminStats = {
  documents: number
  ready: number
  processing: number
  failed: number
  equipment: number
  conversations: number
  feedback: number
  audit: { action: string; created_at: string }[]
}

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
  }
}

async function ensureSuccess(response: Response) {
  if (response.ok) return response
  let message = response.statusText || 'The request could not be completed.'
  const payload = await response.json().catch(() => undefined)
  if (typeof payload?.detail === 'string') message = payload.detail
  if (Array.isArray(payload?.detail)) {
    message = payload.detail.map((error: { msg: string }) => error.msg).join('. ')
  }
  throw new ApiError(response.status, message)
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await ensureSuccess(await fetch(`/api${path}`, init))
  if (response.status === 204 || !response.headers.get('content-type')?.includes('json')) return undefined as T
  return response.json() as Promise<T>
}

export function jsonBody(body: unknown, method = 'POST'): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export type ChatEvent =
  | { type: 'meta'; conversation_id: string }
  | { type: 'delta'; text: string }
  | {
    type: 'done'
    message_id: string
    citations: Citation[]
    status: Message['status']
    answer_mode?: AnswerMode
    generation_status?: GenerationStatus | null
    tools: string[]
    report?: Message['report']
    comparison?: Message['comparison']
  }
  | { type: 'error'; detail?: string; message?: string }

export async function* readNdjson<T>(body: ReadableStream<Uint8Array>): AsyncGenerator<T> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffered = ''
  try {
    let chunk = await reader.read()
    while (!chunk.done) {
      buffered += decoder.decode(chunk.value, { stream: true })
      const lines = buffered.split('\n')
      buffered = lines.pop() ?? ''
      for (const line of lines) {
        if (line.trim()) yield JSON.parse(line) as T
      }
      chunk = await reader.read()
    }
    buffered += decoder.decode()
    if (buffered.trim()) yield JSON.parse(buffered) as T
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}

export async function* chat(
  payload: { question: string; conversation_id?: string; strategy: 'hybrid' | 'agent'; language: 'en' | 'sv'; answer_mode?: AnswerMode },
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const response = await ensureSuccess(await fetch('/api/chat', { ...jsonBody(payload), signal }))
  if (!response.body) throw new Error('The server returned an empty response.')
  yield* readNdjson<ChatEvent>(response.body)
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

export function formatDate(date: string) {
  const parsed = new Date(date)
  if (Number.isNaN(parsed.valueOf())) return date
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
  }).format(parsed)
}
