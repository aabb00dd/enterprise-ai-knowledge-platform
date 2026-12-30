import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ArrowDownRight, ArrowDownToLine, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronDown, ClipboardList, FileSearch,
  Globe2, Layers3, MessageSquare, ShieldAlert, Sparkles, Square, ThumbsDown, ThumbsUp, Wrench,
} from 'lucide-react'
import { api, chat, errorMessage, formatDate, jsonBody, type AnswerMode, type Citation, type DocumentRecord, type MaintenanceReport, type Message } from './api'
import { ComparisonResult } from './Library'
import { Empty, ErrorNotice, Loading } from './ui'

const prompts = [
  {
    label: 'Maintenance recommendation',
    question: 'What maintenance is recommended for machine M-204, when was it last serviced, and which documentation supports the recommendation?',
    icon: Wrench,
    description: 'Combine manuals and service records',
  },
  {
    label: 'Generate maintenance report',
    question: 'Generate a maintenance report for M-204 with the recommended intake filter inspection and last recorded service.',
    icon: ClipboardList,
    description: 'Collect records and supporting pages',
  },
  {
    label: 'Find supporting evidence',
    question: 'Which documentation supports the inspection procedure for machine M-204?',
    icon: FileSearch,
    description: 'Find and verify the cited pages',
  },
]

export default function Assistant({ conversationId, onConversation, documentCount, recentDocuments, onLibrary, onSource, generativeAvailable }: {
  conversationId?: string
  generativeAvailable: boolean
  onConversation: (id: string) => void
  documentCount: number
  recentDocuments: DocumentRecord[]
  onLibrary: () => void
  onSource: (citation: Citation) => void
}) {
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [strategy, setStrategy] = useState<'hybrid' | 'agent'>('agent')
  const [answerMode, setAnswerMode] = useState<AnswerMode>('extractive')
  const [language, setLanguage] = useState<'en' | 'sv'>('en')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [thread, setThread] = useState(conversationId)
  const [loading, setLoading] = useState(Boolean(conversationId))
  const abort = useRef<AbortController | null>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const messageEnd = useRef<HTMLDivElement>(null)
  const [ratings, setRatings] = useState<Record<string, 1 | -1>>({})

  useEffect(() => {
    if (!conversationId) return
    const controller = new AbortController()
    api<{ messages: Message[] }>(`/conversations/${encodeURIComponent(conversationId)}`, { signal: controller.signal })
      .then(({ messages: history }) => setMessages(history))
      .catch((cause) => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [conversationId])

  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => {
    if (pending) messageEnd.current?.scrollIntoView({ behavior: 'instant', block: 'nearest' })
  }, [messages, pending])

  async function submit(event: FormEvent) {
    event.preventDefault()
    const value = question.trim()
    if (!value || pending) return
    const controller = new AbortController()
    abort.current = controller
    setQuestion('')
    setPending(true)
    setError('')
    setMessages((previous) => [
      ...previous,
      { role: 'user', content: value, citations: [] },
      { role: 'assistant', content: '', citations: [] },
    ])
    let complete = false
    let returnedThread: string | undefined
    try {
      for await (const event of chat({ question: value, conversation_id: thread, strategy, language, answer_mode: answerMode }, controller.signal)) {
        if (event.type === 'meta') {
          returnedThread = event.conversation_id
          setThread(event.conversation_id)
        }
        if (event.type === 'delta') {
          setMessages((previous) => updateLast(previous, (message) => ({ ...message, content: message.content + event.text })))
        }
        if (event.type === 'done') {
          complete = true
          setMessages((previous) => updateLast(previous, (message) => ({
            ...message, id: event.message_id, citations: event.citations, status: event.status, tools: event.tools,
            report: event.report, comparison: event.comparison,
            answer_mode: event.answer_mode, generation_status: event.generation_status,
          })))
        }
        if (event.type === 'error') throw new Error(event.detail ?? event.message ?? 'The assistant could not finish this answer.')
      }
      if (!complete) throw new Error('The answer stream ended before verification completed.')
    } catch (cause) {
      setMessages((previous) => previous.slice(0, -1))
      setQuestion(value)
      setError(controller.signal.aborted ? 'Answer generation stopped.' : errorMessage(cause))
    } finally {
      if (abort.current === controller) {
        setPending(false)
        abort.current = null
      }
      if (returnedThread && !controller.signal.aborted) onConversation(returnedThread)
    }
  }

  async function rate(messageId: string, value: 1 | -1) {
    try {
      await api('/feedback', jsonBody({ message_id: messageId, rating: value }))
      setRatings((previous) => ({ ...previous, [messageId]: value }))
    } catch (cause) {
      setError(errorMessage(cause))
    }
  }

  const latestSources = [...messages].reverse().find((item) => item.citations?.length)?.citations ?? []

  return (
    <div className="assistant-layout">
      <section className="assistant-main" aria-label="Knowledge assistant">
        {loading && <Loading label="Loading conversation…" />}
        {!loading && messages.length === 0 && (
          <>
            <section className="assistant-hero">
              <div className="hero-art" aria-hidden="true"><div /><div /><div /><div /></div>
              <div className="hero-content">
                <div className="hero-icon"><Sparkles size={25} strokeWidth={1.8} /></div>
                <h1>Ask your documentation</h1>
                <p>Find answers across technical manuals and maintenance records, with references you can verify.</p>
              </div>
            </section>
            <div className="suggestions">
              <h2>Start with a question</h2>
              <div className="suggestion-grid">
                {prompts.map(({ label, question: prompt, icon: Icon, description }) => (
                  <button type="button" className="suggestion" key={label} onClick={() => { setQuestion(prompt); inputRef.current?.focus() }}>
                    <Icon size={18} className="suggestion-icon" />
                    <span><strong>{label}</strong><small>{description}</small></span>
                    <ArrowUpRight size={14} className="suggestion-arrow" />
                  </button>
                ))}
              </div>
            </div>
          </>
        )}

        {!loading && messages.length > 0 && (
          <section aria-label="Conversation" className="messages">
            {messages.map((message, index) => (
              <article key={`${message.role}-${index}`} className={`message ${message.role}`}>
                <div className="message-author">
                  {message.role === 'assistant' ? <Sparkles size={16} /> : <MessageSquare size={16} />}
                  {message.role === 'assistant' ? 'Fieldwork' : 'You'}
                </div>
                {message.status && message.status !== 'answered' && (
                  <div className="message-status"><ShieldAlert size={16} />{message.status === 'conflict' ? 'Conflicting evidence' : 'Insufficient evidence'}</div>
                )}
                {message.answer_mode && <p className="muted tool-list">
                  {message.answer_mode === 'generative' ? 'Generated from cited evidence'
                    : message.generation_status === 'unavailable' ? 'Source excerpts · model unavailable'
                    : message.generation_status === 'rejected' ? 'Source excerpts · model response failed validation'
                    : 'Source excerpts'}
                </p>}
                {message.content ? <p className="message-content">{message.content}</p> : <Loading label="Checking your workspace sources…" />}
                {message.citations?.length > 0 && (
                  <div className="message-sources" aria-label="Source citations">
                    {message.citations.map((source, sourceIndex) => (
                      <button key={`${source.document_id}-${source.page}-${sourceIndex}`} onClick={() => onSource(source)}>
                        <BookOpen size={14} />{source.title} · p. {source.page}
                      </button>
                    ))}
                  </div>
                )}
                {Boolean(message.tools?.length) && <p className="muted tool-list">Tools used · {message.tools?.map(readableTool).join(', ')}</p>}
                {message.comparison && ('status' in message.comparison
                  ? <p className="muted">The requested versions are unavailable for comparison.</p>
                  : <ComparisonResult comparison={message.comparison} />)}
                {message.report && <Report report={message.report} onSource={onSource} />}
                {message.role === 'assistant' && message.id && (
                  <div className="rating" aria-label="Rate answer">
                    <button className="icon-button" aria-label="Helpful answer" aria-pressed={ratings[message.id] === 1} onClick={() => void rate(message.id!, 1)}><ThumbsUp size={15} /></button>
                    <button className="icon-button" aria-label="Unhelpful answer" aria-pressed={ratings[message.id] === -1} onClick={() => void rate(message.id!, -1)}><ThumbsDown size={15} /></button>
                    {ratings[message.id] && <span><Check size={14} /> Feedback recorded</span>}
                  </div>
                )}
              </article>
            ))}
            <div ref={messageEnd} />
          </section>
        )}

        <div className="composer-wrap">
          {error && <ErrorNotice>{error}</ErrorNotice>}
          <form className="composer" onSubmit={(event) => void submit(event)}>
            <label htmlFor="question" className="sr-only">Your question</label>
            <textarea id="question" ref={inputRef} value={question} placeholder="Ask a question about your equipment or documentation…" disabled={loading} maxLength={1500}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
            />
            <div className="composer-tools">
              <div className="composer-select">
                <Layers3 size={15} />
                <select aria-label="Retrieval mode" value={strategy} onChange={(event) => setStrategy(event.target.value === 'hybrid' ? 'hybrid' : 'agent')}>
                  <option value="agent">Agent-assisted</option><option value="hybrid">Hybrid search</option>
                </select>
                <ChevronDown size={13} />
              </div>
              <div className="composer-select">
                <Globe2 size={15} />
                <select aria-label="Answer language" value={language} onChange={(event) => setLanguage(event.target.value === 'sv' ? 'sv' : 'en')}>
                  <option value="en">English</option><option value="sv">Svenska</option>
                </select>
                <ChevronDown size={13} />
              </div>
              {generativeAvailable && <div className="composer-select">
                <Sparkles size={15} />
                <select aria-label="Answer style" value={answerMode}
                  onChange={(event) => setAnswerMode(event.target.value === 'generative' ? 'generative' : 'extractive')}>
                  <option value="extractive">Source excerpts</option><option value="generative">Generated answer</option>
                </select>
                <ChevronDown size={13} />
              </div>}
              {pending
                ? <button className="send-button" type="button" aria-label="Stop answer" onClick={() => abort.current?.abort()}><Square size={16} /></button>
                : <button className="send-button" type="submit" aria-label="Send question" disabled={!question.trim() || loading}><ArrowUp size={20} /></button>}
            </div>
          </form>
          <p className="composer-note">Check citations before applying guidance in the field.</p>
        </div>
      </section>

      <aside className="context-panel" aria-label="Knowledge context">
        <div className="context-head"><div className="context-icon"><BookOpen size={20} /></div><div><h2>{latestSources.length ? 'Cited sources' : 'Knowledge sources'}</h2><p>{latestSources.length ? 'Open evidence at the referenced page' : 'Documents available to your account'}</p></div></div>
        <div className="context-body">
          {latestSources.length > 0 ? latestSources.map((citation, index) => (
            <button type="button" className="context-source" key={`${citation.document_id}-${citation.page}-${index}`} onClick={() => onSource(citation)}>
              <div className="context-doc-icon"><BookOpen size={15} /></div>
              <span><strong>{citation.title}</strong><small>Version {citation.version} · Page {citation.page}</small></span>
              <ArrowUpRight size={14} />
            </button>
          )) : (
            <>
              <div className="context-summary"><span className="status-dot" />{documentCount} {documentCount === 1 ? 'document' : 'documents'} indexed</div>
              {recentDocuments.length === 0 ? <Empty>No indexed documents in this workspace.</Empty> : recentDocuments.slice(0, 4).map((document) => (
                <button type="button" className="context-source" key={document.id} onClick={() => onSource({ document_id: document.id, title: document.title, version: document.version, page: 1, excerpt: '' })}>
                  <div className="context-doc-icon"><ClipboardList size={15} /></div>
                  <span><strong>{document.title}</strong><small>Version {document.version} · {formatDate(document.created_at)}</small></span>
                  <ArrowUpRight size={14} />
                </button>
              ))}
            </>
          )}
        </div>
        <button className="context-footer" type="button" onClick={onLibrary}>Browse document library<ArrowDownRight size={16} /></button>
      </aside>
    </div>
  )
}

function Report({ report, onSource }: { report: MaintenanceReport; onSource: (citation: Citation) => void }) {
  function download() {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `maintenance-report-${report.equipment?.code ?? 'workspace'}.json`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <details className="message-report">
      <summary>Structured maintenance report</summary>
      {report.equipment && <h3>{report.equipment.code} · {report.equipment.name}</h3>}
      {report.maintenance.length > 0 && <ul aria-label="Recorded services">{report.maintenance.map((record) => (
        <li key={record.id}><strong>{formatDate(record.serviced_on)}</strong> {record.description}</li>
      ))}</ul>}
      {report.documents.length > 0 && <div className="message-sources" aria-label="Retrieved report pages">
        {report.documents.map((source) => <button key={`${source.document_id}-${source.page}`} type="button" onClick={() => onSource(source)}>
          <BookOpen size={14} />{source.title} · p. {source.page}
        </button>)}
      </div>}
      <button className="button secondary" onClick={download}><ArrowDownToLine size={15} />Download report JSON</button>
    </details>
  )
}

function updateLast(messages: Message[], update: (message: Message) => Message) {
  const last = messages.at(-1)
  return last ? [...messages.slice(0, -1), update(last)] : messages
}

function readableTool(name: string) {
  return name.replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
}
