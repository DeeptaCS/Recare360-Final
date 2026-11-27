import { Children, cloneElement, createContext, isValidElement, ReactNode, useCallback, useContext, useEffect, useId, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Inbox, X } from 'lucide-react'
import { errMsg } from '../api'
import { HeartMark, LoadingScreen } from './Logo'

/* ---------- data loading hook ---------- */
export function useLoad<T>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const seq = useRef(0)
  const reload = useCallback(() => {
    const id = ++seq.current
    setLoading(true)
    setError(null)
    fn().then((d) => { if (id === seq.current) setData(d) })
      .catch((e) => { if (id === seq.current) setError(errMsg(e)) })
      .finally(() => { if (id === seq.current) setLoading(false) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { reload() }, [reload])
  return { data, loading, error, reload, setData }
}

/* ---------- toasts ---------- */
type Toast = { id: number; kind: 'success' | 'error'; text: string }
const ToastCtx = createContext<{ toast: (kind: Toast['kind'], text: string) => void }>({ toast: () => {} })
export const useToast = () => useContext(ToastCtx)
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const toast = useCallback((kind: Toast['kind'], text: string) => {
    const id = Date.now() + Math.random()
    setItems((x) => [...x, { id, kind, text }])
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 5000)
  }, [])
  return (
    <ToastCtx.Provider value={{ toast }}>
      {children}
      <div className="fixed bottom-4 right-4 z-[100] flex flex-col gap-2 max-w-sm" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} role="status" className={`flex items-start gap-2 rounded-lg border px-3.5 py-2.5 text-sm shadow-sm bg-white ${t.kind === 'success' ? 'border-emerald-200 text-emerald-800' : 'border-red-200 text-red-800'}`}>
            {t.kind === 'success' ? <CheckCircle2 size={16} className="mt-0.5 shrink-0" /> : <AlertTriangle size={16} className="mt-0.5 shrink-0" />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

/** Run a mutating action with toast feedback. */
export function useAction() {
  const { toast } = useToast()
  const [busy, setBusy] = useState(false)
  const run = useCallback(async <T,>(fn: () => Promise<T>, success?: string): Promise<T | undefined> => {
    setBusy(true)
    try { const r = await fn(); success && toast('success', success); return r }
    catch (e) { toast('error', errMsg(e)); return undefined }
    finally { setBusy(false) }
  }, [toast])
  return { run, busy }
}

/* ---------- primitives ---------- */
export function Card({ title, actions, children, className = '', pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4 pb-3 flex-wrap">
          <h2 className="text-[15px] font-semibold text-ink-900">{title}</h2>
          <div className="flex gap-2 items-center flex-wrap">{actions}</div>
        </header>
      )}
      <div className={pad ? 'px-5 pb-5' : ''}>{children}</div>
    </section>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 flex-wrap mb-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-ink-900">{title}</h1>
        {subtitle && <p className="text-sm text-ink-500 mt-1 max-w-3xl">{subtitle}</p>}
      </div>
      <div className="flex gap-2 flex-wrap">{actions}</div>
    </div>
  )
}

const BADGE: Record<string, string> = {
  critical: 'bg-red-50 text-red-700 border-red-200', high: 'bg-orange-50 text-orange-700 border-orange-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200', low: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  green: 'bg-emerald-50 text-emerald-700 border-emerald-200', amber: 'bg-amber-50 text-amber-700 border-amber-200',
  red: 'bg-red-50 text-red-700 border-red-200', blue: 'bg-brand-50 text-brand-700 border-brand-200',
  teal: 'bg-teal-50 text-teal-700 border-teal-200', grey: 'bg-slate-50 text-slate-600 border-slate-200',
}
export function Badge({ tone = 'grey', children }: { tone?: string; children: ReactNode }) {
  return <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold capitalize whitespace-nowrap ${BADGE[tone] || BADGE.grey}`}>{children}</span>
}
export const RiskBadge = ({ cat }: { cat?: string | null }) => (cat ? <Badge tone={cat}>{cat}</Badge> : <Badge>not scored</Badge>)
const STATUS_TONE: Record<string, string> = {
  completed: 'green', patient_reached: 'green', approved: 'green', resolved: 'green', modified: 'blue', active: 'blue', scheduled: 'blue',
  pending: 'amber', contact_attempted: 'amber', open: 'amber', proposed: 'amber', overdue: 'red', escalated: 'red', unable_to_contact: 'red',
  rejected: 'red', cancelled: 'grey', superseded: 'grey', clinician_approved: 'green', draft: 'amber', reassessment_requested: 'teal',
}
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={STATUS_TONE[s] || 'grey'}>{s.replace(/_/g, ' ')}</Badge>
export const SyntheticBadge = () => <Badge tone="teal">synthetic</Badge>

export function Spinner() { return <LoadingScreen label="Loading…" /> }

export function Empty({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center py-10 px-4 text-ink-500">
      <div className="h-12 w-12 rounded-full bg-brand-50 flex items-center justify-center mb-3"><Inbox className="text-brand-500" size={22} /></div>
      <div className="font-medium text-ink-700">{title}</div>
      {hint && <div className="text-sm mt-1 max-w-md">{hint}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-4 text-sm text-red-800 flex items-start gap-3">
      <AlertTriangle size={18} className="mt-0.5 shrink-0" />
      <div className="flex-1"><div className="font-semibold">Something went wrong</div><div className="mt-0.5">{message}</div></div>
      {onRetry && <button className="btn-secondary !py-1" onClick={onRetry}>Retry</button>}
    </div>
  )
}

/** Standard async wrapper: loading → error → content. */
export function Async({ state, children }: { state: { data: any; loading: boolean; error: string | null; reload: () => void }; children: (d: any) => ReactNode }) {
  if (state.loading && !state.data) return <Spinner />
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />
  if (!state.data) return null
  return <>{children(state.data)}</>
}

export function Modal({ open, onClose, title, children, footer, wide = false }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start sm:items-center justify-center p-3 sm:p-6 overflow-y-auto" role="dialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-slate-900/30" onClick={onClose} />
      <div className={`relative bg-white rounded-xl border border-line w-full ${wide ? 'max-w-3xl' : 'max-w-lg'} my-auto shadow-lg`}>
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-line">
          <h3 className="font-semibold">{title}</h3>
          <button onClick={onClose} aria-label="Close" className="p-1 rounded hover:bg-mist"><X size={18} /></button>
        </div>
        <div className="p-5 max-h-[70vh] overflow-y-auto">{children}</div>
        {footer && <div className="px-5 py-3.5 border-t border-line flex justify-end gap-2 flex-wrap">{footer}</div>}
      </div>
    </div>
  )
}

/** Confirmation dialog for important clinical actions. */
export function Confirm({ open, title, message, confirmLabel = 'Confirm', danger, busy, onConfirm, onCancel, children }: {
  open: boolean; title: string; message?: ReactNode; confirmLabel?: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onCancel: () => void; children?: ReactNode
}) {
  return (
    <Modal open={open} onClose={onCancel} title={title}
      footer={<><button className="btn-secondary" onClick={onCancel}>Cancel</button>
        <button className={danger ? 'btn-danger' : 'btn-primary'} disabled={busy} onClick={onConfirm}>{busy ? 'Working…' : confirmLabel}</button></>}>
      {message && <p className="text-sm text-ink-700">{message}</p>}
      {children}
    </Modal>
  )
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  const id = useId()
  const kids = Children.toArray(children)
  // link the label to the first form control so it is accessible and clickable
  const linked = kids.map((k, i) => (i === 0 && isValidElement(k) && ['input', 'select', 'textarea'].includes(k.type as string) ? cloneElement(k as any, { id: (k as any).props.id || id }) : k))
  const target = (kids[0] as any)?.props?.id || id
  return <div><label className="label" htmlFor={target}>{label}</label>{linked}{hint && <p className="text-[11px] text-ink-400 mt-1">{hint}</p>}</div>
}

export function Kpi({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: 'red' | 'amber' | 'green' | 'blue' }) {
  const c = tone === 'red' ? 'text-red-600' : tone === 'amber' ? 'text-amber-600' : tone === 'green' ? 'text-emerald-600' : 'text-brand-600'
  return (
    <div className="card p-4">
      <div className="text-xs font-medium text-ink-500">{label}</div>
      <div className={`text-2xl font-bold mt-1 ${c}`}>{value ?? '—'}</div>
      {sub && <div className="text-[11px] text-ink-400 mt-1">{sub}</div>}
    </div>
  )
}

export function Table({ head, children, minW = 640 }: { head: string[]; children: ReactNode; minW?: number }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full" style={{ minWidth: minW }}>
        <thead><tr>{head.map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size))
  return (
    <div className="flex items-center justify-between text-sm text-ink-500 mt-3">
      <span>{total} result{total === 1 ? '' : 's'}</span>
      <div className="flex items-center gap-2">
        <button className="btn-secondary !py-1" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span>Page {page} / {pages}</span>
        <button className="btn-secondary !py-1" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  )
}

export const fmtDate = (d?: string | null) => (d ? new Date(d.length === 10 ? d + 'T00:00:00' : d).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' }) : '—')
export const fmtDateTime = (d?: string | null) => (d ? new Date(d).toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—')
export const pct = (p?: number | null, digits = 1) => (p == null ? '—' : `${(p * 100).toFixed(digits)}%`)

export function Disclaimer() {
  return (
    <p className="text-[11px] text-ink-400 flex items-center gap-1.5">
      <HeartMark size={12} /> Clinical decision-support prototype — not an autonomous diagnostic or treatment system. Demonstration data is synthetic.
    </p>
  )
}

export const RISK_COLORS: Record<string, string> = { low: '#34A877', medium: '#E8A33D', high: '#EE7B3C', critical: '#DC4C4C' }
