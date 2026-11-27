import { useState } from 'react'
import { get, post } from '../api'
import { Async, Badge, Card, Empty, Field, Modal, RiskBadge, Table, fmtDateTime, pct, useAction, useLoad, useToast } from './ui'

const today = () => new Date().toISOString().slice(0, 10)

export function DischargeModal({ open, onClose, pid, admission, onDone }: { open: boolean; onClose: () => void; pid: number; admission?: string | null; onDone: () => void }) {
  const [date, setDate] = useState(today())
  const { run, busy } = useAction()
  const { toast } = useToast()
  const submit = async () => {
    const r = await run(() => post(`/api/patients/${pid}/discharge`, { discharge_date: date }))
    if (r) { toast('success', ['Discharge recorded - the 30-day window has started.', ...(r.warnings || [])].join(' ')); onDone() }
  }
  return (
    <Modal open={open} onClose={onClose} title="Mark patient as discharged" footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy || !date} onClick={submit}>Record discharge</button></>}>
      <p className="text-sm text-ink-500 mb-3">Records the actual discharge. The patient then appears in <b>Likely to Return</b> for 30 days and post-discharge follow-up and reminders apply.</p>
      <Field label="Actual discharge date"><input type="date" className="input" value={date} min={admission || undefined} max={today()} onChange={(e) => setDate(e.target.value)} /></Field>
    </Modal>
  )
}

export function OutcomeModal({ open, onClose, pid, discharge, onDone }: { open: boolean; onClose: () => void; pid: number; discharge?: string | null; onDone: () => void }) {
  const [readmitted, setReadmitted] = useState('true')
  const [date, setDate] = useState(today())
  const { run, busy } = useAction()
  const submit = async () => {
    const r = await run(() => post(`/api/patients/${pid}/outcome`, { readmitted: readmitted === 'true', readmission_date: readmitted === 'true' ? date : null }), 'Observed outcome recorded')
    if (r) onDone()
  }
  return (
    <Modal open={open} onClose={onClose} title="Record observed 30-day outcome" footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy} onClick={submit}>Save outcome</button></>}>
      <p className="text-sm text-ink-500 mb-3">Real outcomes let Analytics compare what the model predicted with what happened. “Not readmitted” can only be recorded after the 30-day window closes.</p>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Outcome"><select className="input" value={readmitted} onChange={(e) => setReadmitted(e.target.value)}><option value="true">Readmitted within 30 days</option><option value="false">Not readmitted</option></select></Field>
        {readmitted === 'true' && <Field label="Readmission date"><input type="date" className="input" value={date} min={discharge || undefined} onChange={(e) => setDate(e.target.value)} /></Field>}
      </div>
    </Modal>
  )
}

export function WhatIfPanel({ pid }: { pid: string | number }) {
  const opts = useLoad(() => get(`/api/predictions/${pid}/what-if/options`), [pid])
  const [vals, setVals] = useState<Record<string, string>>({})
  const [res, setRes] = useState<any>(null)
  const { run, busy } = useAction()
  const go = async (fields: any[]) => {
    const overrides: Record<string, any> = {}
    fields.forEach((f) => { const v = vals[f.feature]; if (v !== undefined && v !== '' && String(v) !== String(f.current)) overrides[f.feature] = f.kind === 'numeric' ? +v : v })
    if (!Object.keys(overrides).length) return
    const r = await run(() => post(`/api/predictions/${pid}/what-if`, { overrides }))
    if (r) setRes(r)
  }
  return (
    <Card title="What-if: how does the model's score respond?" actions={<Badge tone="amber">sensitivity check · nothing saved</Badge>}>
      <Async state={opts}>{(o) => (
        <>
          <p className="text-xs text-ink-500 mb-3">{o.note}</p>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {o.fields.map((f: any) => (
              <Field key={f.feature} label={`${f.label} (now: ${f.current ?? '—'})`}>
                {f.kind === 'numeric'
                  ? <input type="number" min={0} className="input" placeholder={String(f.current ?? '')} value={vals[f.feature] ?? ''} onChange={(e) => setVals({ ...vals, [f.feature]: e.target.value })} />
                  : <select className="input" value={vals[f.feature] ?? ''} onChange={(e) => setVals({ ...vals, [f.feature]: e.target.value })}><option value="">Keep current</option>{f.options.map((x: string) => <option key={x}>{x}</option>)}</select>}
              </Field>))}
          </div>
          <div className="flex gap-2 mt-4"><button className="btn-primary" disabled={busy} onClick={() => go(o.fields)}>Run what-if</button><button className="btn-secondary" onClick={() => { setVals({}); setRes(null) }}>Reset</button></div>
          {res && (
            <div className="mt-5 space-y-4">
              <div className="grid sm:grid-cols-3 gap-4 text-sm">
                <div className="rounded-lg bg-mist p-3"><div className="text-xs text-ink-500">Current</div><div className="text-xl font-bold">{pct(res.baseline.probability)}</div><RiskBadge cat={res.baseline.category} /></div>
                <div className="rounded-lg bg-mist p-3"><div className="text-xs text-ink-500">With the changes</div><div className="text-xl font-bold">{pct(res.scenario.probability)}</div><RiskBadge cat={res.scenario.category} /></div>
                <div className="rounded-lg bg-mist p-3"><div className="text-xs text-ink-500">Difference</div><div className={`text-xl font-bold ${res.delta > 0 ? 'text-red-600' : 'text-emerald-600'}`}>{res.delta > 0 ? '+' : ''}{(res.delta * 100).toFixed(1)} pts</div></div>
              </div>
              <Table head={['Input changed', 'From', 'To']} minW={320}>{res.changed.map((c: any) => <tr key={c.feature}><td className="td">{c.label}</td><td className="td">{String(c.from ?? '—')}</td><td className="td">{String(c.to)}</td></tr>)}</Table>
              <p className="text-[11px] text-ink-400">{res.note}</p>
            </div>)}
        </>)}</Async>
    </Card>
  )
}

const STATUS_TONE: Record<string, string> = { sent: 'green', failed: 'red', not_configured: 'amber' }

export function RemindersPanel({ pid, canSend }: { pid: string | number; canSend: boolean }) {
  const st = useLoad(() => get('/api/reminders/status'), [])
  const box = useLoad(() => get('/api/reminders/outbox', { patient_id: pid }), [pid])
  const { run, busy } = useAction()
  const send = async (kind: string) => { const r = await run(() => post('/api/reminders/send', { patient_id: Number(pid), kind }), 'Reminder processed - see the outbox for its real status'); if (r) box.reload() }
  return (
    <Card title="Patient reminders (SMS / email)" actions={canSend ? <div className="flex gap-2"><button className="btn-secondary" disabled={busy} onClick={() => send('appointment')}>Send appointment reminder</button><button className="btn-secondary" disabled={busy} onClick={() => send('check_in')}>Send check-in notice</button></div> : undefined}>
      <Async state={st}>{(s) => (
        <div className="flex flex-wrap gap-2 mb-3 text-xs">
          <Badge tone={s.channels.sms ? 'green' : 'grey'}>SMS {s.channels.sms ? 'configured' : 'not configured'}</Badge>
          <Badge tone={s.channels.email ? 'green' : 'grey'}>Email {s.channels.email ? 'configured' : 'not configured'}</Badge>
          <span className="text-ink-500">{s.note}</span>
        </div>)}</Async>
      <Async state={box}>{(items) => items.length === 0 ? <Empty title="No reminders yet" hint="Reminders use the patient's phone/email (add them under Update information) and their preferred language. Appointment reminders also go out automatically 2 days before a confirmed follow-up." /> : (
        <Table head={['When', 'Kind', 'Channel', 'To', 'Status', 'Message']} minW={820}>{items.map((m: any) => (
          <tr key={m.id}><td className="td whitespace-nowrap">{fmtDateTime(m.created_at)}</td><td className="td">{m.kind.replace('_', ' ')} <span className="text-[10px] text-ink-400">({m.trigger})</span></td><td className="td uppercase text-xs">{m.channel}</td><td className="td text-xs">{m.recipient}</td>
            <td className="td"><Badge tone={STATUS_TONE[m.status] || 'grey'}>{m.status.replace('_', ' ')}</Badge>{m.error && <div className="text-[11px] text-red-600 max-w-[200px]">{m.error}</div>}</td><td className="td text-xs max-w-[360px]">{m.body}<div className="text-[10px] text-ink-400">{m.language}</div></td></tr>))}</Table>)}</Async>
      <p className="text-[11px] text-ink-400 mt-3">“Not configured” means the message was prepared but nothing was delivered. Message text is a fixed template (facts from the record); non-English templates should be reviewed by a qualified translator.</p>
    </Card>
  )
}
