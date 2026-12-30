import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { ArrowDownToLine, FileText, GitCompare, LockKeyhole, Plus, Search, Trash2, UploadCloud, RotateCw, ShieldCheck } from 'lucide-react'
import { api, errorMessage, formatDate, jsonBody, type Citation, type Comparison, type DocumentRecord, type Equipment, type Identity } from './api'
import { Confirm, Empty, ErrorNotice, Loading, Modal } from './ui'

type LibraryProps = {
  documents: DocumentRecord[]
  equipment: Equipment[]
  role: Identity['role']
  loading: boolean
  onRefresh: () => void
  onSource: (source: Citation) => void
}

export function Library({ documents, equipment, role, loading, onRefresh, onSource }: LibraryProps) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [upload, setUpload] = useState(false)
  const [compare, setCompare] = useState(false)
  const [search, setSearch] = useState(false)
  const [error, setError] = useState('')
  const [confirmation, setConfirmation] = useState<{ document: DocumentRecord; action: 'delete' | 'reindex' }>()
  const filtered = useMemo(() => documents.filter((meta) => {
    const matchesText = `${meta.title} ${meta.equipment_code ?? ''} ${meta.version}`.toLowerCase().includes(query.trim().toLowerCase())
    return matchesText && (filter === 'all' || meta.status === filter)
  }), [documents, filter, query])
  const versionGroups = useMemo(() => groupVersions(documents), [documents])

  async function applyAction() {
    if (!confirmation) return
    const { document, action } = confirmation
    setConfirmation(undefined)
    setError('')
    try {
      const identifier = encodeURIComponent(document.id)
      if (action === 'delete') await api(`/documents/${identifier}`, { method: 'DELETE' })
      else await api(`/documents/${identifier}/reindex`, { method: 'POST' })
      onRefresh()
    } catch (cause) {
      setError(errorMessage(cause))
    }
  }

  return (
    <section className="workspace-section" aria-labelledby="library-title">
      <header className="section-header">
        <div><h1 id="library-title">Document library</h1><p>Manage technical documentation, access, and indexing.</p></div>
        <div className="section-actions">
          <button className="button secondary" onClick={() => setSearch(true)}><Search size={17} />Search document text</button>
          {versionGroups.length > 0 && <button className="button secondary" onClick={() => setCompare(true)}><GitCompare size={17} />Compare versions</button>}
          {role === 'admin' && <button className="button primary" onClick={() => setUpload(true)}><Plus size={17} />Upload document</button>}
        </div>
      </header>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <div className="panel">
        <div className="panel-toolbar">
          <label className="search-field"><Search size={17} /><input type="search" placeholder="Search by title or equipment" aria-label="Filter documents" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
          <select className="field-control compact" aria-label="Document status" value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="all">All statuses</option>
            {[...new Set(documents.map((item) => item.status))].map((status) => <option key={status} value={status}>{titleCase(status)}</option>)}
          </select>
        </div>
        {loading ? <Loading /> : filtered.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Document</th><th>Version</th><th>Access</th><th>Status</th><th>Added</th>{role === 'admin' && <th>Actions</th>}</tr></thead>
              <tbody>
                {filtered.map((document) => {
                  const isReady = document.status === 'ready'
                  return (
                    <tr key={document.id}>
                      <td><button className="table-document" disabled={!isReady} onClick={() => onSource({ document_id: document.id, title: document.title, version: document.version, page: 1, excerpt: '' })}>
                        <span className="table-icon"><FileText size={17} /></span>
                        <span><strong>{document.title}</strong><small>{document.equipment_code || 'General documentation'}</small></span>
                      </button></td>
                      <td>{document.version}{document.current === false && <small className="cell-caption">Archived</small>}</td>
                      <td><span className="table-access">{document.visibility === 'admin' ? <LockKeyhole size={14} /> : <ShieldCheck size={14} />}{document.visibility === 'admin' ? 'Administrators' : 'Workspace'}</span></td>
                      <td><span className={`status-tag status-${document.status}`}><i />{titleCase(document.status)}{!isReady && document.status !== 'failed' && Number.isFinite(document.progress) ? ` · ${document.progress}%` : ''}</span>{document.error && <small className="cell-caption error-text">{document.error}</small>}</td>
                      <td>{formatDate(document.created_at)}</td>
                      {role === 'admin' && <td><div className="row-actions">
                        <button className="icon-button" aria-label={`Reindex ${document.title}`} title="Reindex" onClick={() => setConfirmation({ document, action: 'reindex' })}><RotateCw size={15} /></button>
                        <button className="icon-button destructive" aria-label={`Delete ${document.title}`} title="Delete" onClick={() => setConfirmation({ document, action: 'delete' })}><Trash2 size={15} /></button>
                      </div></td>}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : <Empty>{documents.length ? 'No documents match these filters.' : 'No documents available in your workspace.'}</Empty>}
        <div className="panel-summary">{filtered.length} {filtered.length === 1 ? 'document' : 'documents'}</div>
      </div>
      {upload && <Upload equipment={equipment} onClose={() => setUpload(false)} onDone={() => { setUpload(false); onRefresh() }} />}
      {compare && <VersionComparison groups={versionGroups} onClose={() => setCompare(false)} />}
      {search && <DocumentSearch equipment={equipment} onClose={() => setSearch(false)} onSource={(source) => {
        setSearch(false)
        onSource(source)
      }} />}
      {confirmation && <Confirm
        title={confirmation.action === 'delete' ? 'Delete document?' : 'Reindex document?'}
        description={confirmation.action === 'delete'
          ? `Delete “${confirmation.document.title}” and remove its version from search. This action is permanent.`
          : `Queue “${confirmation.document.title}” for indexing again.`}
        label={confirmation.action === 'delete' ? 'Delete document' : 'Queue reindex'}
        onClose={() => setConfirmation(undefined)}
        onConfirm={() => void applyAction()}
      />}
    </section>
  )
}

type SearchResults = { hits: (Citation & { current: boolean })[]; retrieval_ms: number }

function DocumentSearch({ equipment, onClose, onSource }: {
  equipment: Equipment[]; onClose: () => void; onSource: (source: Citation) => void
}) {
  const [results, setResults] = useState<SearchResults>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const query = String(form.get('query') ?? '').trim()
    if (!query || pending) return
    setPending(true)
    setResults(undefined)
    setError('')
    try {
      setResults(await api<SearchResults>('/search', jsonBody({
        query,
        strategy: form.get('strategy'),
        equipment_code: form.get('equipment_code') || undefined,
        include_archived: form.has('include_archived'),
        limit: 5,
      })))
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setPending(false)
    }
  }

  return (
    <Modal title="Search document text" wide onClose={onClose}>
      <form className="stack-form" onSubmit={(event) => void submit(event)}>
        <label>Text query<input className="field-control" name="query" placeholder="Intake filter service schedule" required maxLength={1500} /></label>
        <div className="form-grid">
          <label>Retrieval strategy<select className="field-control" name="strategy" defaultValue="hybrid">
            <option value="hybrid">Hybrid</option>
            <option value="bm25">BM25 keyword</option>
            <option value="dense">Dense semantic</option>
            <option value="rerank">Hybrid with reranking</option>
            <option value="rewrite">Hybrid with query rewriting</option>
            <option value="agent">Agent-assisted</option>
          </select></label>
          <label>Equipment<select className="field-control" name="equipment_code">
            <option value="">All equipment</option>
            {equipment.map((item) => <option key={item.code} value={item.code}>{item.code} · {item.name}</option>)}
          </select></label>
        </div>
        <label className="checkbox-field"><input type="checkbox" name="include_archived" />Include archived versions</label>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="form-actions"><button type="submit" className="button primary" disabled={pending}><Search size={15} />{pending ? 'Searching…' : 'Search'}</button></div>
      </form>
      {results && <section className="document-search-results" aria-label="Search results">
        <p className="muted">{results.hits.length} {results.hits.length === 1 ? 'page' : 'pages'} · {results.retrieval_ms.toFixed(1)} ms</p>
        {results.hits.map((hit) => <article key={`${hit.document_id}-${hit.page}`}>
          <button className="table-document" type="button" onClick={() => onSource(hit)}>
            <span className="table-icon"><FileText size={17} /></span>
            <span><strong>{hit.title}</strong><small>Version {hit.version} · Page {hit.page}{!hit.current ? ' · Archived' : ''}</small></span>
          </button>
          <p>{hit.excerpt}</p>
        </article>)}
      </section>}
    </Modal>
  )
}

function groupVersions(documents: DocumentRecord[]) {
  const groups = new Map<string, { key: string; title: string; versions: DocumentRecord[] }>()
  for (const document of documents) {
    if (document.status !== 'ready') continue
    const key = document.title.toLocaleLowerCase()
    const group = groups.get(key) ?? { key, title: document.title, versions: [] }
    group.versions.push(document)
    groups.set(key, group)
  }
  return [...groups.values()]
    .filter((group) => group.versions.length > 1)
    .sort((first, second) => first.title.localeCompare(second.title))
}

function VersionComparison({ groups, onClose }: {
  groups: ReturnType<typeof groupVersions>; onClose: () => void
}) {
  const [documentKey, setDocumentKey] = useState(groups[0]?.key ?? '')
  const [result, setResult] = useState<Comparison>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const versions = groups.find((group) => group.key === documentKey)?.versions ?? []
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const first = form.get('first')
    const second = form.get('second')
    setResult(undefined)
    if (!first || !second || first === second) {
      setError('Select two different versions.')
      return
    }
    setPending(true)
    setError('')
    try {
      setResult(await api<Comparison>('/documents/compare', jsonBody({ first, second })))
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setPending(false)
    }
  }
  return (
    <Modal title="Compare document versions" wide onClose={onClose}>
      <form className="stack-form" onSubmit={(event) => void submit(event)}>
        <label>Document<select className="field-control" aria-label="Document" value={documentKey} disabled={pending} onChange={(event) => {
          setDocumentKey(event.target.value)
          setResult(undefined)
          setError('')
        }}>
          {groups.map(({ key, title }) => <option key={key} value={key}>{title}</option>)}
        </select></label>
        <div className="form-grid" key={documentKey}>
          {[{ name: 'first', label: 'From version', index: 1 }, { name: 'second', label: 'To version', index: 0 }].map(({ name, label, index }) => (
            <label key={name}>{label}<select className="field-control" name={name} aria-label={label} defaultValue={versions[index]?.id} required disabled={pending}>
              {versions.map((document) => <option key={document.id} value={document.id}>{document.version}{document.current === true ? ' (current)' : ' (archived)'}</option>)}
            </select></label>
          ))}
        </div>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="form-actions"><button type="submit" className="button primary" disabled={pending || versions.length < 2}>{pending ? 'Comparing…' : 'Compare'}</button></div>
      </form>
      {result && <ComparisonResult comparison={result} />}
    </Modal>
  )
}

export function ComparisonResult({ comparison }: { comparison: Comparison }) {
  return (
    <section className="document-comparison">
      <h3>{comparison.title} · {comparison.first_version} to {comparison.second_version}</h3>
      {comparison.changes.length
        ? <pre className="comparison-diff" aria-label="Version changes">{comparison.changes.map((line, index) => (
          <span key={index} className={line.startsWith('+') ? 'diff-add' : line.startsWith('-') ? 'diff-remove' : undefined}>{line}</span>
        ))}</pre>
        : <p>No text changes in the compared pages.</p>}
      {comparison.truncated && <p>Additional changes were omitted.</p>}
    </section>
  )
}

function Upload({ equipment, onClose, onDone }: {
  equipment: Equipment[]; onClose: () => void; onDone: () => void
}) {
  const [selectedFile, setSelectedFile] = useState<File>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile || pending) return
    const form = new FormData(event.currentTarget)
    form.set('current', form.has('current') ? 'true' : 'false')
    if (!form.get('equipment_code')) form.delete('equipment_code')
    setPending(true)
    setError('')
    try {
      await api('/documents', { method: 'POST', body: form })
      onDone()
    } catch (cause) {
      setError(errorMessage(cause))
      setPending(false)
    }
  }
  return (
    <Modal title="Upload document" onClose={onClose}>
      <form className="stack-form" onSubmit={(event) => void submit(event)}>
        <label className="file-pick">
          <UploadCloud size={26} />
          <span><strong>{selectedFile ? selectedFile.name : 'Choose a PDF to upload'}</strong><small>Use authorized technical documentation.</small></span>
          <input name="file" type="file" accept=".pdf,application/pdf" aria-label="PDF document" required onChange={(event) => setSelectedFile(event.target.files?.[0])} />
        </label>
        <label>Document title<input className="field-control" name="title" placeholder="Hydraulic press maintenance manual" required maxLength={160} /></label>
        <div className="form-grid">
          <label>Version<input className="field-control" name="version" placeholder="1.0" required maxLength={40} /></label>
          <label>Equipment<select className="field-control" name="equipment_code"><option value="">General documentation</option>
            {equipment.map((item) => <option key={item.code} value={item.code}>{item.code} · {item.name}</option>)}
          </select></label>
        </div>
        <label>Access<select className="field-control" name="visibility" aria-label="Access"><option value="workspace">Workspace members</option><option value="admin">Administrators only</option></select></label>
        <label className="checkbox-field"><input type="checkbox" name="current" defaultChecked />Index as the current version</label>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="form-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button type="submit" className="button primary" disabled={pending || !selectedFile}>{pending ? 'Uploading…' : 'Upload and index'}</button></div>
      </form>
    </Modal>
  )
}

export function SourceViewer({ source, onClose }: { source: Citation; onClose: () => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const identifier = encodeURIComponent(source.document_id)
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    api<{ text: string }>(`/documents/${identifier}/pages/${source.page}`, { signal: controller.signal })
      .then((page) => setText(page.text))
      .catch((cause) => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [identifier, source.page])
  return (
    <Modal title={source.title} wide onClose={onClose}>
      <div className="source-toolbar">Version {source.version} · Page {source.page}</div>
      {error ? <ErrorNotice>{error}</ErrorNotice> : (
        <>
          {source.excerpt && <blockquote className="source-excerpt">{source.excerpt}</blockquote>}
          {loading ? <Loading label="Loading source page…" /> : <section className="source-page"><h3>Extracted page text</h3><p>{text || 'This page does not contain extractable text.'}</p></section>}
          <div className="form-actions"><a className="button secondary" href={`/api/documents/${identifier}/file`} download><ArrowDownToLine size={15} />Download PDF</a></div>
        </>
      )}
    </Modal>
  )
}

function titleCase(value: string) {
  return value.replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
}
