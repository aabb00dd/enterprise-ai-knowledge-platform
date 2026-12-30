import { useCallback, useEffect, useState } from 'react'
import {
  Activity, ArrowRight, BookOpen, ChartNoAxesCombined, ChevronRight, LayoutGrid, LogOut, Menu,
  MessageCircle, Plus, Shield, Sparkles, Wrench, X, type LucideIcon,
} from 'lucide-react'
import { ApiError, api, errorMessage, jsonBody, type Citation, type Conversation, type DocumentRecord, type Equipment, type Identity } from './api'
import Assistant from './Assistant'
import { AdminPanel, EvaluationPanel } from './Dashboards'
import EquipmentPage from './Equipment'
import { Library, SourceViewer } from './Library'
import { BrandMark, ErrorNotice, Loading } from './ui'

type Page = 'assistant' | 'documents' | 'equipment' | 'evaluations' | 'admin'
type DemoWorkspace = 'forge' | 'harbor'
type PublicConfig = { demo_enabled: boolean; oidc_enabled: boolean; generation_modes?: ("extractive" | "generative")[] }

const pages: { id: Page; label: string; icon: LucideIcon }[] = [
  { id: 'assistant', label: 'Knowledge assistant', icon: Sparkles },
  { id: 'documents', label: 'Document library', icon: BookOpen },
  { id: 'equipment', label: 'Equipment register', icon: Wrench },
  { id: 'evaluations', label: 'Retrieval evaluation', icon: ChartNoAxesCombined },
  { id: 'admin', label: 'Administration', icon: Shield },
]

type Route = { page: Page; conversationId?: string }
function currentRoute(): Route {
  const [name, id] = window.location.hash.slice(1).split('/')
  const page = pages.find((candidate) => candidate.id === name)?.id ?? 'assistant'
  return { page, conversationId: page === 'assistant' && id ? id : undefined }
}

export default function App() {
  const [identity, setIdentity] = useState<Identity | null>(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [authError, setAuthError] = useState('')
  const [config, setConfig] = useState<PublicConfig>()
  const [route, setRoute] = useState(currentRoute)

  useEffect(() => {
    const controller = new AbortController()
    api<Identity>('/me', { signal: controller.signal }).then(setIdentity).catch((cause) => {
      if (!controller.signal.aborted && !(cause instanceof ApiError && cause.status === 401)) setAuthError(errorMessage(cause))
    }).finally(() => { if (!controller.signal.aborted) setAuthLoading(false) })
    api<PublicConfig>('/config', { signal: controller.signal }).then(setConfig).catch((cause) => {
      if (!controller.signal.aborted) setAuthError(errorMessage(cause))
    })
    function updateRoute() { setRoute(currentRoute()) }
    window.addEventListener('hashchange', updateRoute)
    return () => { controller.abort(); window.removeEventListener('hashchange', updateRoute) }
  }, [])

  async function signIn(role: Identity['role'], workspace: DemoWorkspace) {
    setAuthLoading(true)
    setAuthError('')
    try {
      await api('/auth/demo', jsonBody({ role, workspace }))
      setIdentity(await api<Identity>('/me'))
    } catch (cause) {
      setAuthError(errorMessage(cause))
    } finally {
      setAuthLoading(false)
    }
  }

  async function signOut() {
    try {
      await api('/auth/logout', { method: 'POST' })
      setIdentity(null)
      window.location.hash = 'assistant'
    } catch (cause) {
      setAuthError(errorMessage(cause))
    }
  }

  if (!identity) return <SignIn config={config} loading={authLoading} error={authError} onDemo={(role, workspace) => void signIn(role, workspace)} />
  return <Workspace key={`${identity.tenant}:${identity.subject}`} identity={identity} route={route} config={config} authError={authError} onSignOut={() => void signOut()} />
}

function SignIn({ config, loading, error, onDemo }: {
  config?: PublicConfig; loading: boolean; error: string; onDemo: (role: Identity['role'], workspace: DemoWorkspace) => void
}) {
  const [workspace, setWorkspace] = useState<DemoWorkspace>('forge')
  return (
    <main className="login">
      <section className="login-aside">
        <div className="login-background" aria-hidden="true"><div /><div /><div /></div>
        <div className="brand"><BrandMark /><div><strong>Fieldwork</strong><small>Industrial Knowledge</small></div></div>
        <div className="login-intro"><div className="hero-icon"><Sparkles size={26} /></div><h1>Technical knowledge, ready for the field.</h1><p>Search authorized manuals, connect service history, and verify answers at the source.</p></div>
      </section>
      <section className="login-content">
        <div>
          <h2>Sign in to your workspace</h2>
          <p>{config?.demo_enabled ? 'Explore example equipment and documents in a demo workspace.' : 'Use your organization’s identity provider to continue.'}</p>
          {error && <ErrorNotice>{error}</ErrorNotice>}
          {loading && <Loading label="Checking your session…" />}
          {config?.oidc_enabled && <a className="button primary login-button" href="/api/auth/login"><Shield size={17} />Sign in with OpenID Connect<ArrowRight size={17} /></a>}
          {config?.demo_enabled && <div className="demo-options">
            <h3>Explore the demo</h3>
            <label>Demo workspace<select className="field-control" value={workspace} onChange={(event) => setWorkspace(event.target.value === 'harbor' ? 'harbor' : 'forge')}>
              <option value="forge">Forge Works</option><option value="harbor">Harbor Works</option>
            </select></label>
            <button type="button" className="button secondary" disabled={loading} onClick={() => onDemo('employee', workspace)}>Demo employee<ChevronRight size={16} /></button>
            <button type="button" className="button secondary" disabled={loading} onClick={() => onDemo('admin', workspace)}>Demo administrator<ChevronRight size={16} /></button>
          </div>}
          {config && !config.oidc_enabled && !config.demo_enabled && <ErrorNotice>No sign-in method is configured.</ErrorNotice>}
        </div>
      </section>
    </main>
  )
}

function Workspace({ identity, route, config, authError, onSignOut }: {
  config?: PublicConfig
  identity: Identity; route: Route; authError: string; onSignOut: () => void
}) {
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [documentLoading, setDocumentLoading] = useState(true)
  const [equipment, setEquipment] = useState<Equipment[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [source, setSource] = useState<Citation>()
  const [mobileMenu, setMobileMenu] = useState(false)
  const [dataError, setDataError] = useState('')
  const [assistantKey, setAssistantKey] = useState(0)
  const [activeThread, setActiveThread] = useState<string>()
  const page = route.page === 'admin' && identity.role !== 'admin' ? 'assistant' : route.page
  const label = pages.find((item) => item.id === page)?.label

  const loadDocuments = useCallback(async (signal?: AbortSignal) => {
    try {
      setDocuments(await api<DocumentRecord[]>('/documents', { signal }))
    } catch (cause) {
      if (!signal?.aborted) setDataError(errorMessage(cause))
    } finally {
      if (!signal?.aborted) setDocumentLoading(false)
    }
  }, [])
  const loadEquipment = useCallback(async (signal?: AbortSignal) => {
    try {
      setEquipment(await api<Equipment[]>('/equipment', { signal }))
    } catch (cause) {
      if (!signal?.aborted) setDataError(errorMessage(cause))
    }
  }, [])
  const loadConversations = useCallback(async (signal?: AbortSignal) => {
    try {
      setConversations(await api<Conversation[]>('/conversations', { signal }))
    } catch (cause) {
      if (!signal?.aborted) setDataError(errorMessage(cause))
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadDocuments(controller.signal)
    void loadEquipment(controller.signal)
    void loadConversations(controller.signal)
    return () => controller.abort()
  }, [loadDocuments, loadEquipment, loadConversations])

  const indexing = documents.some((document) => !['ready', 'failed'].includes(document.status))
  useEffect(() => {
    if (!indexing) return
    const controller = new AbortController()
    const timer = window.setInterval(() => { void loadDocuments(controller.signal) }, 2000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [indexing, loadDocuments])

  function navigate(next: Page, id?: string) {
    window.location.hash = id ? `${next}/${id}` : next
    setMobileMenu(false)
    setActiveThread(undefined)
    setDataError('')
  }

  function newConversation() {
    setAssistantKey((previous) => previous + 1)
    navigate('assistant')
  }

  const indexed = documents.filter((item) => item.status === 'ready')
  const workspaceName = displayWorkspace(identity.tenant)
  const initials = (identity.name || identity.subject).split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase()

  return (
    <div className="app-shell">
      {mobileMenu && <button className="mobile-backdrop" aria-label="Close navigation" onClick={() => setMobileMenu(false)} />}
      <aside className={`sidebar ${mobileMenu ? 'sidebar-open' : ''}`}>
        <button className="brand" type="button" onClick={newConversation}><BrandMark /><div><strong>Fieldwork</strong><small>Industrial Knowledge</small></div></button>
        <div className="sidebar-workspace"><div className="workspace-icon"><LayoutGrid size={17} /></div><div><strong>{workspaceName}</strong><small>Knowledge workspace</small></div></div>
        <button className="new-chat" type="button" onClick={newConversation}><Plus size={19} /><span>New conversation</span></button>
        <nav className="sidebar-nav" aria-label="Workspace navigation">
          <h2>Workspace</h2>
          {pages.filter((item) => item.id !== 'admin' || identity.role === 'admin').map(({ id, label, icon: Icon }) => (
            <button className={`nav-item ${page === id ? 'active' : ''}`} type="button" key={id} onClick={() => navigate(id)} aria-current={page === id ? 'page' : undefined}>
              <Icon size={17} />{label}
            </button>
          ))}
        </nav>
        <nav className="sidebar-recent" aria-label="Recent conversations">
          <h2>Recent conversations</h2>
          {conversations.length > 0 ? conversations.slice(0, 8).map((conversation) => (
            <button type="button" className={`recent-item ${page === 'assistant' && (activeThread ?? route.conversationId) === conversation.id ? 'active' : ''}`} title={conversation.title} key={conversation.id} onClick={() => navigate('assistant', conversation.id)}>
              <MessageCircle size={15} /><span>{conversation.title}</span>
            </button>
          )) : <p>Your conversations appear here.</p>}
        </nav>
        <div className="sidebar-foot">
          <div className="avatar">{initials || 'FW'}</div><div className="account-label"><strong>{identity.name || identity.subject}</strong><small>{identity.role === 'admin' ? 'Administrator' : 'Employee'}</small></div>
          <button type="button" aria-label="Sign out" className="sidebar-signout" onClick={onSignOut}><LogOut size={17} /></button>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="breadcrumb">
            <button type="button" className="icon-button mobile-toggle" aria-label={mobileMenu ? 'Close navigation' : 'Open navigation'} onClick={() => setMobileMenu(!mobileMenu)}>{mobileMenu ? <X size={21} /> : <Menu size={21} />}</button>
            <span className="breadcrumb-workspace">{workspaceName}</span><ChevronRight size={14} className="breadcrumb-chevron" /><strong>{label}</strong>
          </div>
          <div className="topbar-status"><Activity size={15} /><span>{identity.role === 'admin' ? 'Administrator access' : 'Employee access'}</span></div>
        </header>
        <main className={`main-content page-${page}`}>
          {(authError || dataError) && <ErrorNotice>{authError || dataError}</ErrorNotice>}
          {page === 'assistant' && <Assistant
            key={`${route.conversationId ?? 'new'}-${assistantKey}`}
            conversationId={route.conversationId}
            generativeAvailable={Boolean(config?.generation_modes?.includes("generative"))}
            onConversation={(id) => { setActiveThread(id); void loadConversations() }}
            documentCount={indexed.length}
            recentDocuments={indexed}
            onLibrary={() => navigate('documents')}
            onSource={setSource}
          />}
          {page === 'documents' && <Library documents={documents} equipment={equipment} role={identity.role} loading={documentLoading} onRefresh={() => void loadDocuments()} onSource={setSource} />}
          {page === 'equipment' && <EquipmentPage equipment={equipment} role={identity.role} onRefresh={() => void loadEquipment()} />}
          {page === 'evaluations' && <EvaluationPanel />}
          {page === 'admin' && <AdminPanel />}
        </main>
      </div>
      {source && <SourceViewer key={`${source.document_id}-${source.page}`} source={source} onClose={() => setSource(undefined)} />}
    </div>
  )
}

function displayWorkspace(value: string) {
  if (value === 'demo-forge') return 'Forge Works'
  if (value === 'demo-harbor') return 'Harbor Works'
  return value.split(/[-_]+/).filter(Boolean).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(' ') || 'Workspace'
}
