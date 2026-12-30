import { useEffect, useRef, type ReactNode } from 'react'
import { AlertCircle, Box, Clock3, LoaderCircle, X } from 'lucide-react'

export function BrandMark() {
  return <div className="brand-mark" aria-hidden="true"><Box size={22} strokeWidth={2.2} /></div>
}

export function ErrorNotice({ children }: { children: ReactNode }) {
  return <div className="notice error" role="alert"><AlertCircle size={16} />{children}</div>
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return <div className="status-block" role="status"><LoaderCircle className="spin" size={18} />{label}</div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="status-block empty"><Clock3 size={19} />{children}</div>
}

export function Modal({ title, children, onClose, wide }: {
  title: string; children: ReactNode; onClose: () => void; wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className={`modal ${wide ? 'modal-wide' : ''}`}
      aria-labelledby="modal-heading"
      onCancel={(event) => { event.preventDefault(); onClose() }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose() }}
    >
      <div className="modal-body">
        <header className="modal-head">
          <h2 id="modal-heading">{title}</h2>
          <button type="button" className="icon-button" aria-label="Close dialog" onClick={onClose}><X size={20} /></button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

export function Confirm({ title, description, label, onConfirm, onClose }: {
  title: string; description: string; label: string; onConfirm: () => void; onClose: () => void
}) {
  return (
    <Modal title={title} onClose={onClose}>
      <p className="muted">{description}</p>
      <div className="form-actions">
        <button className="button secondary" onClick={onClose}>Cancel</button>
        <button className="button primary" onClick={onConfirm}>{label}</button>
      </div>
    </Modal>
  )
}
