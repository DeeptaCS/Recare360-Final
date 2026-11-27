import { useState } from 'react'
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CheckCircle2, ShieldAlert } from 'lucide-react'
import { put } from '../api'
import { Badge, Field, Modal, RISK_COLORS, StatusBadge, useAction, pct } from './ui'

/** Horizontal SHAP bar chart. Positive = raises the model's predicted risk. */
export function ShapChart({ items, height }: { items: any[]; height?: number }) {
  const data = [...items].map((e) => ({ ...e, name: e.value != null && e.value !== 'nan' ? `${e.label} (${e.value})` : e.label })).sort((a, b) => Math.abs(b.shap_value) - Math.abs(a.shap_value))
  return (
    <div>
      <ResponsiveContainer width="100%" height={height || Math.max(220, data.length * 38)}>
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 4, bottom: 4 }}>
          <XAxis type="number" tick={{ fontSize: 11 }} stroke="#94A3B8" />
          <YAxis type="category" dataKey="name" width={190} tick={{ fontSize: 11 }} stroke="#94A3B8" />
          <Tooltip formatter={(v: number) => [v.toFixed(3), 'SHAP (log-odds)']} contentStyle={{ borderRadius: 8, border: '1px solid #E5EAF0', fontSize: 12 }} />
          <ReferenceLine x={0} stroke="#94A3B8" />
          <Bar dataKey="shap_value" radius={3}>
            {data.map((d, i) => <Cell key={i} fill={d.shap_value >= 0 ? '#DC4C4C' : '#1F9D8B'} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <div className="flex gap-4 text-[11px] text-ink-500 mt-1">
        <span><span className="inline-block w-2.5 h-2.5 rounded-sm bg-[#DC4C4C] mr-1" />raises predicted risk</span>
        <span><span className="inline-block w-2.5 h-2.5 rounded-sm bg-[#1F9D8B] mr-1" />lowers predicted risk</span>
      </div>
    </div>
  )
}

export function ExplanationCards({ items }: { items: any[] }) {
  return (
    <div className="grid sm:grid-cols-2 gap-2">
      {items.slice(0, 6).map((e) => (
        <div key={e.feature} className="rounded-lg border border-line p-3 flex items-center justify-between gap-2">
          <div><div className="text-sm font-medium">{e.label}</div><div className="text-xs text-ink-500">value: {e.value ?? '—'}</div></div>
          <Badge tone={e.shap_value >= 0 ? 'red' : 'teal'}>{e.shap_value >= 0 ? '▲' : '▼'} {Math.abs(e.shap_value).toFixed(2)}</Badge>
        </div>
      ))}
    </div>
  )
}

export function RiskSummary({ p }: { p: any }) {
  const c = RISK_COLORS[p.risk_category]
  return (
    <div>
      <div className="flex items-end gap-3 flex-wrap">
        <div className="text-4xl font-bold" style={{ color: c }}>{pct(p.probability)}</div>
        <Badge tone={p.risk_category}>{p.risk_category} risk</Badge>
        <span className="text-xs text-ink-500 mb-1">predicted probability of 30-day readmission</span>
      </div>
      <div className="relative h-2.5 rounded-full bg-slate-100 mt-3 overflow-hidden" aria-hidden>
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.min(100, p.probability * 100 * 2.5)}%`, background: c }} />
        {['medium', 'high', 'critical'].map((k) => <div key={k} className="absolute inset-y-0 w-px bg-slate-400/60" style={{ left: `${Math.min(100, p.thresholds[k] * 100 * 2.5)}%` }} />)}
      </div>
      <div className="text-[11px] text-ink-400 mt-1">Thresholds: medium ≥ {pct(p.thresholds.medium)} · high ≥ {pct(p.thresholds.high)} · critical ≥ {pct(p.thresholds.critical)} (configurable, not clinically validated)</div>
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4 text-sm">
        <div><dt className="text-xs text-ink-500">Model version</dt><dd className="font-medium break-all">{p.model_version}</dd></div>
        <div><dt className="text-xs text-ink-500">Predicted at</dt><dd className="font-medium">{new Date(p.created_at).toLocaleString()}</dd></div>
        <div><dt className="text-xs text-ink-500">Data completeness</dt><dd className="font-medium">{pct(p.completeness, 0)}</dd></div>
        <div><dt className="text-xs text-ink-500">Trigger</dt><dd className="font-medium">{p.trigger?.replace('_', ' ')}</dd></div>
      </dl>
    </div>
  )
}

const SEV: Record<string, string> = { high: 'red', medium: 'amber', low: 'grey' }

/** Care Gap Radar list with real resolve workflow. */
export function GapList({ gaps, onChanged, canResolve = true }: { gaps: any[]; onChanged: () => void; canResolve?: boolean }) {
  const [target, setTarget] = useState<any>(null)
  const [note, setNote] = useState('')
  const [date, setDate] = useState('')
  const [provider, setProvider] = useState('')
  const { run, busy } = useAction()
  const open = (g: any) => { setTarget(g); setNote(''); setDate(''); setProvider('') }
  const submit = async () => {
    const body: any = { note: note || undefined }
    if (target.category === 'followup_appointment') { body.followup_date = date || undefined; body.followup_provider = provider || undefined }
    const r = await run(() => put(`/api/care-gaps/${target.id}/resolve`, body), 'Care gap resolved')
    if (r) { setTarget(null); onChanged() }
  }
  const rank = { high: 0, medium: 1, low: 2 } as any
  const sorted = [...gaps].sort((a, b) => (a.status === b.status ? rank[a.severity] - rank[b.severity] : a.status === 'open' ? -1 : 1))
  return (
    <>
      <ul className="space-y-2">
        {sorted.map((g) => (
          <li key={g.id} className={`rounded-lg border p-3 flex flex-wrap items-start gap-3 ${g.status === 'open' ? 'border-line' : 'border-emerald-100 bg-emerald-50/40'}`}>
            {g.status === 'open' ? <ShieldAlert size={18} className={g.severity === 'high' ? 'text-red-500' : 'text-amber-500'} /> : <CheckCircle2 size={18} className="text-emerald-500" />}
            <div className="flex-1 min-w-[220px]">
              <div className="text-sm font-medium">{g.description}</div>
              <div className="text-xs text-ink-500 mt-0.5">{g.category.replace(/_/g, ' ')} · {g.responsible_department}</div>
              {g.status === 'open' && <div className="text-xs text-ink-700 mt-1">Next: {g.suggested_action}</div>}
              {g.status === 'resolved' && g.resolution_note && <div className="text-xs text-ink-500 mt-1">Note: {g.resolution_note}</div>}
            </div>
            <div className="flex items-center gap-2"><Badge tone={SEV[g.severity]}>{g.severity}</Badge><StatusBadge s={g.status} /></div>
            {g.status === 'open' && canResolve && g.category !== 'clinician_approval' && <button className="btn-secondary !py-1" onClick={() => open(g)}>Resolve</button>}
            {g.status === 'open' && g.category === 'clinician_approval' && <span className="text-[11px] text-ink-400">Closes on clinician decision</span>}
          </li>
        ))}
      </ul>
      <Modal open={!!target} onClose={() => setTarget(null)} title="Resolve care gap"
        footer={<><button className="btn-secondary" onClick={() => setTarget(null)}>Cancel</button><button className="btn-primary" disabled={busy} onClick={submit}>{busy ? 'Saving…' : 'Mark resolved'}</button></>}>
        {target && <div className="space-y-3">
          <p className="text-sm">{target.description}</p>
          <p className="text-xs text-ink-500">Resolving updates the underlying encounter record (e.g. marks medication reconciliation complete) and is audited.</p>
          {target.category === 'followup_appointment' && <>
            <Field label="Follow-up appointment date *"><input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
            <Field label="Doctor / clinic"><input className="input" value={provider} onChange={(e) => setProvider(e.target.value)} /></Field></>}
          <Field label="Resolution note"><textarea className="input" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        </div>}
      </Modal>
    </>
  )
}
