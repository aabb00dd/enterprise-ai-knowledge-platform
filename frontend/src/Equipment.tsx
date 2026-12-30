import { useEffect, useState, type FormEvent } from 'react'
import { ArrowUpRight, CalendarDays, ClipboardList, Plus, Wrench } from 'lucide-react'
import { api, errorMessage, formatDate, jsonBody, type Equipment, type Identity, type Maintenance } from './api'
import { Empty, ErrorNotice, Loading, Modal } from './ui'

export default function EquipmentPage({ equipment, role, onRefresh }: {
  equipment: Equipment[]; role: Identity['role']; onRefresh: () => void
}) {
  const [selectedCode, setSelectedCode] = useState<string>()
  const [history, setHistory] = useState<Maintenance[]>([])
  const [loading, setLoading] = useState(true)
  const [modal, setModal] = useState<'equipment' | 'maintenance'>()
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const selected = equipment.find((item) => item.code === selectedCode) ?? equipment[0]
  const code = selected?.code

  useEffect(() => {
    if (!code) return
    const controller = new AbortController()
    setError('')
    setLoading(true)
    api<Maintenance[]>(`/equipment/${encodeURIComponent(code)}/maintenance`, { signal: controller.signal })
      .then(setHistory)
      .catch((cause) => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [code, refresh])

  return (
    <section className="workspace-section">
      <header className="section-header"><div><h1>Equipment register</h1><p>Find assets and inspect their service history.</p></div>
        {role === 'admin' && <button className="button primary" onClick={() => setModal('equipment')}><Plus size={17} />Add equipment</button>}
      </header>
      <div className="equipment-layout">
        <div className="panel equipment-list">
          <h2>Assets <span>{equipment.length}</span></h2>
          {equipment.length ? equipment.map((item) => (
            <button type="button" className={`equipment-item ${selected?.code === item.code ? 'selected' : ''}`} key={item.code} onClick={() => setSelectedCode(item.code)}>
              <div className="table-icon"><Wrench size={17} /></div><span><strong>{item.name}</strong><small>{item.code}</small></span><ArrowUpRight size={15} />
            </button>
          )) : <Empty>No equipment has been registered.</Empty>}
        </div>
        {selected && <div className="panel equipment-detail">
          <div className="equipment-header"><div><div className="equipment-code">{selected.code}</div><h2>{selected.name}</h2><p>{selected.description}</p></div>
            {role === 'admin' && <button className="button secondary" onClick={() => setModal('maintenance')}><Plus size={16} />Log service</button>}
          </div>
          <div className="service-list">
            <h3><ClipboardList size={18} />Maintenance history</h3>
            {error ? <ErrorNotice>{error}</ErrorNotice> : loading ? <Loading /> : history.length ? history.map((entry) => (
              <article key={entry.id}><div className="table-icon"><CalendarDays size={16} /></div><div><h4>{formatDate(entry.serviced_on)}</h4><p>{entry.description}</p></div></article>
            )) : <Empty>No service records for this asset.</Empty>}
          </div>
        </div>}
      </div>
      {modal && <EquipmentForm mode={modal} selected={selected} onClose={() => setModal(undefined)} onDone={(addedCode) => {
        if (addedCode) setSelectedCode(addedCode)
        setModal(undefined)
        setRefresh((previous) => previous + 1)
        onRefresh()
      }} />}
    </section>
  )
}

function EquipmentForm({ mode, selected, onClose, onDone }: {
  mode: 'equipment' | 'maintenance'; selected?: Equipment; onClose: () => void; onDone: (newCode?: string) => void
}) {
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = Object.fromEntries(new FormData(event.currentTarget))
    if (form.confirmed !== 'on') return
    setPending(true)
    try {
      if (mode === 'equipment') {
        await api('/equipment', jsonBody({ ...form, confirmed: true }))
        onDone(String(form.code).toUpperCase())
      } else if (selected) {
        await api(`/equipment/${encodeURIComponent(selected.code)}/maintenance`, jsonBody({ ...form, confirmed: true }))
        onDone()
      }
    } catch (cause) {
      setError(errorMessage(cause))
      setPending(false)
    }
  }
  return <Modal title={mode === 'equipment' ? 'Add equipment' : `Log service for ${selected?.code ?? 'equipment'}`} onClose={onClose}>
    <form className="stack-form" onSubmit={(event) => void submit(event)}>
      {mode === 'equipment' ? <>
        <label>Equipment code<input className="field-control" name="code" placeholder="M-204" required maxLength={32} /></label>
        <label>Equipment name<input className="field-control" name="name" required maxLength={120} /></label>
      </> : <label>Service date<input type="date" className="field-control" name="serviced_on" required /></label>}
      <label>Description<textarea className="field-control" name="description" rows={4} required maxLength={1800} /></label>
      <label className="checkbox-field"><input type="checkbox" name="confirmed" required />I confirm this change to the workspace records.</label>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <div className="form-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button className="button primary" disabled={pending}>{pending ? 'Saving…' : 'Save record'}</button></div>
    </form>
  </Modal>
}
