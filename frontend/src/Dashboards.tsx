import { useEffect, useState } from 'react'
import { Activity, AlertCircle, BookOpen, ChartNoAxesCombined, Check, Clock3, Layers3, MessageCircle, Shield, Wrench } from 'lucide-react'
import { api, errorMessage, formatDate, type AdminStats } from './api'
import { Empty, ErrorNotice, Loading } from './ui'

function useDashboard<T>(endpoint: string) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    const controller = new AbortController()
    api<T>(endpoint, { signal: controller.signal }).then(setData).catch((cause) => {
      if (!controller.signal.aborted) setError(errorMessage(cause))
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [endpoint])
  return { data, error, loading }
}

export function AdminPanel() {
  const { data, error, loading } = useDashboard<AdminStats>('/admin/stats')
  const counts = [
    { label: 'Documents', value: data?.documents, icon: BookOpen },
    { label: 'Indexed', value: data?.ready, icon: Check },
    { label: 'Processing', value: data?.processing, icon: Layers3 },
    { label: 'Indexing failures', value: data?.failed, icon: AlertCircle },
    { label: 'Equipment', value: data?.equipment, icon: Wrench },
    { label: 'Conversations', value: data?.conversations, icon: MessageCircle },
    { label: 'Feedback entries', value: data?.feedback, icon: Activity },
  ]
  return (
    <section className="workspace-section">
      <header className="section-header"><div><h1>Administration</h1><p>Monitor workspace activity and document indexing.</p></div></header>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {loading && <Loading />}
      {data && <>
        <div className="stats-grid">{counts.map(({ label, value, icon: Icon }) => <div key={label} className="panel stat"><div className="table-icon"><Icon size={19} /></div><strong>{value ?? '—'}</strong><span>{label}</span></div>)}</div>
        <div className="panel audit-panel">
          <div className="dashboard-heading"><div className="table-icon"><Shield size={18} /></div><div><h2>Recent audit events</h2><p>Recorded actions in this workspace</p></div></div>
          {data.audit?.length ? <div className="table-scroll"><table><thead><tr><th>Action</th><th>Timestamp</th></tr></thead><tbody>
            {data.audit.map((event, index) => <tr key={`${event.action}-${event.created_at}-${index}`}><td>{humanize(event.action)}</td><td>{new Date(event.created_at).toLocaleString('en-GB')}</td></tr>)}
          </tbody></table></div> : <Empty>No audit events recorded.</Empty>}
        </div>
      </>}
    </section>
  )
}

type Metric = { key: string; label: string; format: 'percent' | 'decimal' | 'milliseconds' | 'count' | 'currency' }
const supplementaryMetrics: Metric[] = [
  { key: 'answer_correctness', label: 'Answer correctness', format: 'percent' },
  { key: 'citation_accuracy', label: 'Citation accuracy', format: 'percent' },
  { key: 'citation_recall', label: 'Citation recall', format: 'percent' },
  { key: 'verbatim_citation_support', label: 'Verbatim support', format: 'percent' },
  { key: 'refusal_accuracy', label: 'Refusal accuracy', format: 'percent' },
  { key: 'permission_enforcement', label: 'Permission enforcement', format: 'percent' },
  { key: 'retrieval_ms', label: 'Retrieval latency', format: 'milliseconds' },
  { key: 'end_to_end_ms', label: 'End-to-end latency', format: 'milliseconds' },
  { key: 'total_tokens', label: 'Tokens per answer', format: 'count' },
  { key: 'cost_usd', label: 'Mean cost', format: 'currency' },
]

type EvalValue = Record<string, unknown>
export function EvaluationPanel() {
  const { data, error, loading } = useDashboard<EvalValue>('/evaluation')
  const summaries = strategyRows(data)
  const k = typeof data?.k === 'number' ? data.k : 5
  const recall: Metric = { key: `recall@${k}`, label: `Recall@${k}`, format: 'percent' }
  const metrics: Metric[] = [
    recall,
    { key: `precision@${k}`, label: `Precision@${k}`, format: 'percent' },
    { key: `mrr@${k}`, label: `MRR@${k}`, format: 'decimal' },
    { key: `ndcg@${k}`, label: `NDCG@${k}`, format: 'decimal' },
    ...supplementaryMetrics,
  ]
  const visible = metrics.filter((metric) => summaries.some(({ values }) => lookupMetric(values, metric) !== undefined))
  const date = data?.created_at
  const cases = data?.questions
  const subset = data?.split === 'heldout' ? 'held-out questions' : data?.split === 'dev' ? 'development questions' : 'questions'
  const unmeasured = Array.isArray(data?.metrics_unavailable) ? data.metrics_unavailable.filter((item): item is string => typeof item === 'string') : []

  return (
    <section className="workspace-section">
      <header className="section-header"><div><h1>Retrieval evaluation</h1><p>Compare retrieval strategies on the labelled industrial test set.</p></div></header>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {loading && <Loading />}
      {!loading && !error && !summaries.length && <div className="panel"><Empty>No completed benchmark results are available.</Empty></div>}
      {summaries.length > 0 && (
        <div className="panel">
          <div className="dashboard-heading"><div className="table-icon"><ChartNoAxesCombined size={18} /></div><div><h2>Measured strategy results</h2><p>{typeof cases === 'number' ? `${cases} ${subset} · ` : ''}{typeof date === 'string' ? formatDate(date) : 'Recorded benchmark run'}</p></div></div>
          {visible.includes(recall) && <div className="recall-chart" aria-label={`Retrieval ${recall.label} by strategy`}>
            <h3>{recall.label} by strategy</h3>
            {summaries.map(({ strategy, values }) => {
              const value = lookupMetric(values, recall)
              if (value === undefined) return null
              return <div key={strategy} className="recall-row"><span>{strategyLabel(strategy)}</span><div className="recall-track" aria-hidden="true"><div style={{ width: `${Math.min(100, Math.max(0, value * 100))}%` }} /></div><strong>{formatMetric(value, 'percent')}</strong></div>
            })}
          </div>}
          <div className="table-scroll">
            <table><thead><tr><th>Strategy</th>{visible.map((metric) => <th key={metric.key}>{metric.label}</th>)}</tr></thead>
              <tbody>{summaries.map(({ strategy, values }) => <tr key={strategy}><td><strong>{strategyLabel(strategy)}</strong></td>{visible.map((metric) =>
                <td key={metric.key}>{formatMetric(lookupMetric(values, metric), metric.format)}</td>
              )}</tr>)}</tbody></table>
          </div>
          <div className="panel-summary"><Clock3 size={15} />{unmeasured.length ? `Unavailable for this run · ${unmeasured.map(humanize).join(', ')}` : 'Missing metrics are shown as —.'}</div>
        </div>
      )}
    </section>
  )
}

function strategyRows(data?: EvalValue): { strategy: string; values: EvalValue }[] {
  if (!Array.isArray(data?.strategies)) return []
  return data.strategies.filter(isRecord).flatMap((record) => typeof record.strategy === 'string'
    ? [{ strategy: record.strategy, values: record }]
    : [])
}

function isRecord(value: unknown): value is EvalValue {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function humanize(value: string) {
  return value.replace(/[_.-]+/g, ' ').replace(/^./, (letter) => letter.toUpperCase())
}

function lookupMetric(values: EvalValue, metric: Metric): number | undefined {
  const value = values[metric.key]
  return typeof value === 'number' ? value : undefined
}

function formatMetric(value: number | undefined, format: Metric['format']) {
  if (value === undefined) return '—'
  if (format === 'percent') return `${(value * 100).toFixed(1)}%`
  if (format === 'milliseconds') return `${value.toFixed(1)} ms`
  if (format === 'count') return Math.round(value).toLocaleString('en-GB')
  if (format === 'currency') return `$${value.toFixed(5)}`
  return value.toFixed(3)
}

function strategyLabel(strategy: string) {
  const labels: Record<string, string> = {
    bm25: 'BM25', dense: 'Dense', hybrid: 'Hybrid', rerank: 'Hybrid + reranking', rewrite: 'Hybrid + rewriting', agent: 'Agent-assisted',
  }
  return labels[strategy] ?? humanize(strategy)
}
