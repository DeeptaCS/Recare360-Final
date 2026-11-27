import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BellRing } from 'lucide-react'
import { get, post, put } from '../api'
import { useAuth } from '../auth'
import { Async, Badge, Card, Confirm, Empty, Field, Modal, PageHeader, Pager, StatusBadge, Table, fmtDate, fmtDateTime, useAction, useLoad, useToast } from '../components/ui'

const STATUSES = ['scheduled', 'pending', 'contact_attempted', 'patient_reached', 'completed', 'overdue', 'escalated', 'unable_to_contact', 'cancelled']

export default function Coordination() {
  const { user } = useAuth()
  const [f, setF] = useState<any>({ status: '', mine: false, overdue: false, unassigned: false })
  const [page, setPage] = useState(1)
  const [sel, setSel] = useState<any>(null)
  const params: any = { page_no: page, size: 25 }
  if (f.status) params.status = f.status
  if (f.mine) params.mine = true
  if (f.overdue) params.overdue = true
  if (f.unassigned) params.unassigned = true
  const list = useLoad(() => get('/api/followups', params), [JSON.stringify(f), page])
  const { run, busy } = useAction()
  const { toast } = useToast()
  const scan = async () => { const r = await run(() => post('/api/followups/scan')); if (r) { list.reload(); toast('success', `Scan complete: ${r.overdue} newly overdue, ${r.escalated} escalated, ${r.reminders} due-soon reminders, ${(r.patient_messages?.appointment ?? 0) + (r.patient_messages?.check_in ?? 0)} patient messages prepared.`) } }
  const chk = (k: string, l: string) => <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f[k]} onChange={(e) => { setF({ ...f, [k]: e.target.checked }); setPage(1) }} /> {l}</label>

  return (
    <>
      <PageHeader title="Care Coordination" subtitle="Post-discharge follow-up tasks created from clinician-approved plans. Record contact attempts, schedule, escalate and complete."
        actions={<><button className="btn-secondary" disabled={busy} onClick={scan} title="Detect due-soon, overdue and escalation-eligible tasks (also runs automatically every 5 minutes)"><BellRing size={15} /> Run reminder & overdue scan</button></>} />
      <div className="card p-4 mb-4 flex flex-wrap gap-4 items-end">
        <div className="w-48"><Field label="Status"><select className="input" value={f.status} onChange={(e) => { setF({ ...f, status: e.target.value }); setPage(1) }}><option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}</select></Field></div>
        {chk('mine', 'Assigned to me')}{chk('overdue', 'Overdue / escalated')}{chk('unassigned', 'Unassigned')}
      </div>
      <Async state={list}>{(d) => d.items.length === 0 ? <Card><Empty title="No tasks" hint="Tasks are created when a clinician approves an intervention plan. Adjust filters to see more." /></Card> : (
        <>
          <Table head={['Task', 'Patient', 'Assignee', 'Due', 'Priority', 'Status', '']} minW={820}>{d.items.map((t: any) => (
            <tr key={t.id} className="hover:bg-mist"><td className="td font-medium">{t.title}{t.escalated && <Badge tone="red">escalated</Badge>}</td><td className="td"><Link className="text-brand-700 hover:underline" to={`/patients/${t.patient_id}`}>{t.patient_name}</Link></td><td className="td">{t.assignee || <Badge tone="amber">unassigned</Badge>}</td><td className="td">{fmtDate(t.due_date)}</td><td className="td"><Badge tone={t.priority === 'high' ? 'red' : t.priority === 'medium' ? 'amber' : 'grey'}>{t.priority}</Badge></td><td className="td"><StatusBadge s={t.status} /></td><td className="td"><button className="btn-secondary !py-1" onClick={() => setSel(t)}>Manage</button></td></tr>))}</Table>
          <Pager page={d.page} size={d.size} total={d.total} onPage={setPage} />
        </>)}</Async>
      <Outbox />
      {sel && <TaskDrawer task={sel} user={user} onClose={() => setSel(null)} onChanged={(t: any) => { setSel(t); list.reload() }} />}
    </>
  )
}

function TaskDrawer({ task, user, onClose, onChanged }: { task: any; user: any; onClose: () => void; onChanged: (t: any) => void }) {
  const hist = useLoad(() => get(`/api/followups/${task.id}/history`), [task.id, task.status, task.assigned_to])
  const coords = useLoad(() => get('/api/users', { role: 'coordinator' }), [])
  const [contact, setContact] = useState({ channel: 'phone', outcome: 'reached', notes: '' })
  const [sched, setSched] = useState('')
  const [due, setDue] = useState(task.due_date || '')
  const [status, setStatus] = useState('')
  const [esc, setEsc] = useState('')
  const [confirm, setConfirm] = useState<null | 'esc' | 'complete'>(null)
  const { run, busy } = useAction()
  const closed = ['completed', 'cancelled'].includes(task.status)
  const apply = async (fn: () => Promise<any>, msg: string) => { const r = await run(fn, msg); if (r) { onChanged(r.id ? r : task); hist.reload() } }
  const update = (body: any, msg: string) => apply(() => put(`/api/followups/${task.id}`, body), msg)

  return (
    <Modal open onClose={onClose} wide title={`Task: ${task.title}`}>
      <div className="flex flex-wrap gap-2 items-center mb-4 text-sm"><StatusBadge s={task.status} /><span className="text-ink-500">{task.patient_name}</span><span className="text-ink-500">· due {fmtDate(task.due_date)}</span>{task.assignee && <span className="text-ink-500">· {task.assignee}</span>}</div>
      {closed ? <p className="text-sm text-ink-500 mb-4">This task is {task.status.replace('_', ' ')} and can no longer be changed.</p> : (
        <div className="grid md:grid-cols-2 gap-5">
          <div className="space-y-4">
            <div className="rounded-lg border border-line p-3 space-y-3"><div className="text-sm font-semibold">Assign & schedule</div>
              <Field label="Assignee"><select className="input" value={task.assigned_to ?? ''} onChange={(e) => e.target.value && update({ assigned_to: +e.target.value }, 'Task assigned')}><option value="">Unassigned</option>{(coords.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
              <div className="grid grid-cols-2 gap-2"><Field label="Due date"><input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} /></Field><Field label="Schedule contact"><input type="datetime-local" className="input" value={sched} onChange={(e) => setSched(e.target.value)} /></Field></div>
              <button className="btn-secondary" disabled={busy || (!sched && due === task.due_date)} onClick={() => update({ ...(due !== task.due_date ? { due_date: due } : {}), ...(sched ? { scheduled_for: new Date(sched).toISOString() } : {}) }, 'Schedule saved')}>Save schedule</button></div>
            <div className="rounded-lg border border-line p-3 space-y-3"><div className="text-sm font-semibold">Update status</div>
              <div className="flex gap-2"><select className="input" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Choose…</option>{STATUSES.filter((s) => s !== task.status && s !== 'escalated' && s !== 'completed').map((s) => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}</select>
                <button className="btn-secondary" disabled={!status || busy} onClick={() => update({ status }, 'Status updated').then(() => setStatus(''))}>Apply</button></div>
              <div className="flex gap-2"><button className="btn-teal" disabled={busy} onClick={() => setConfirm('complete')}>Mark completed</button><button className="btn-danger" disabled={busy} onClick={() => setConfirm('esc')}>Escalate</button></div></div>
          </div>
          <div className="rounded-lg border border-line p-3 space-y-3"><div className="text-sm font-semibold">Record contact attempt</div>
            <div className="grid grid-cols-2 gap-2"><Field label="Channel"><select className="input" value={contact.channel} onChange={(e) => setContact({ ...contact, channel: e.target.value })}>{['phone', 'visit', 'telehealth', 'message'].map((c) => <option key={c}>{c}</option>)}</select></Field>
              <Field label="Outcome"><select className="input" value={contact.outcome} onChange={(e) => setContact({ ...contact, outcome: e.target.value })}>{['reached', 'no_answer', 'voicemail', 'refused', 'wrong_number'].map((c) => <option key={c} value={c}>{c.replace('_', ' ')}</option>)}</select></Field></div>
            <Field label="Coordinator notes"><textarea className="input" rows={3} value={contact.notes} onChange={(e) => setContact({ ...contact, notes: e.target.value })} /></Field>
            <button className="btn-primary" disabled={busy} onClick={() => apply(() => post(`/api/followups/${task.id}/contact`, contact), 'Contact attempt recorded').then(() => setContact({ ...contact, notes: '' }))}>Log contact</button>
            <p className="text-[11px] text-ink-400">Three unsuccessful attempts automatically mark the task “unable to contact” and escalate it. Patient SMS/email reminders are listed in the outbox below.</p></div>
        </div>)}
      <div className="mt-5"><div className="text-sm font-semibold mb-2">History</div>
        <Async state={hist}>{(h) => (
          <div className="grid md:grid-cols-2 gap-4 text-xs">
            <div><div className="font-medium text-ink-500 mb-1">Contact log ({h.contacts.length})</div>{h.contacts.length === 0 ? <p className="text-ink-400">No contact attempts yet.</p> : <ul className="space-y-1.5">{h.contacts.map((c: any) => <li key={c.id} className="rounded bg-mist p-2"><b>{c.channel}</b> · {c.outcome.replace('_', ' ')} · {c.by} · {fmtDateTime(c.created_at)}{c.notes && <div className="text-ink-500">{c.notes}</div>}</li>)}</ul>}</div>
            <div><div className="font-medium text-ink-500 mb-1">Status history</div><ul className="space-y-1.5">{h.status_history.map((s: any, i: number) => <li key={i} className="rounded bg-mist p-2">{s.from ? s.from.replace(/_/g, ' ') + ' → ' : ''}<b>{s.to.replace(/_/g, ' ')}</b> · {fmtDateTime(s.created_at)}{s.note && <div className="text-ink-500">{s.note}</div>}</li>)}</ul></div>
          </div>)}</Async></div>
      <Confirm open={confirm === 'complete'} title="Mark task completed" message="Completing a task does not change the patient's predicted risk; reassessment is a separate clinical step." busy={busy} confirmLabel="Complete" onCancel={() => setConfirm(null)} onConfirm={async () => { await update({ status: 'completed' }, 'Task completed'); setConfirm(null) }} />
      <Confirm open={confirm === 'esc'} title="Escalate task" danger busy={busy} confirmLabel="Escalate" onCancel={() => setConfirm(null)} message="The assigned clinician and administrators are notified."
        onConfirm={async () => { if (esc.trim().length < 5) return; await apply(() => post(`/api/followups/${task.id}/escalate`, { reason: esc }), 'Task escalated'); setConfirm(null); setEsc('') }}>
        <div className="mt-3"><Field label="Reason *"><textarea className="input" rows={2} value={esc} onChange={(e) => setEsc(e.target.value)} /></Field>{esc.trim().length < 5 && <p className="text-[11px] text-amber-700 mt-1">Enter at least 5 characters.</p>}</div></Confirm>
    </Modal>
  )
}

function Outbox() {
  const st = useLoad(() => get('/api/reminders/status'), [])
  const box = useLoad(() => get('/api/reminders/outbox', { limit: 15 }), [])
  const tone: any = { sent: 'green', failed: 'red', not_configured: 'amber' }
  return (
    <Card className="mt-5" title="Patient reminder outbox" actions={<Async state={st}>{(s) => <div className="flex gap-2"><Badge tone={s.channels.sms ? 'green' : 'grey'}>SMS {s.channels.sms ? 'on' : 'not configured'}</Badge><Badge tone={s.channels.email ? 'green' : 'grey'}>Email {s.channels.email ? 'on' : 'not configured'}</Badge></div>}</Async>}>
      <Async state={box}>{(items) => items.length === 0 ? <Empty title="No patient messages yet" hint="Appointment reminders are prepared automatically 2 days before a confirmed follow-up, and a check-in notice the day after discharge, for patients with a phone or email on file." /> : (
        <Table head={['When', 'Patient', 'Kind', 'Channel', 'Status']} minW={620}>{items.map((m: any) => (
          <tr key={m.id}><td className="td whitespace-nowrap">{fmtDateTime(m.created_at)}</td><td className="td"><Link className="text-brand-700 hover:underline" to={`/patients/${m.patient_id}`}>{m.patient_name}</Link></td><td className="td">{m.kind.replace('_', ' ')}</td><td className="td uppercase text-xs">{m.channel}</td><td className="td"><Badge tone={tone[m.status] || 'grey'}>{m.status.replace('_', ' ')}</Badge></td></tr>))}</Table>)}</Async>
      <p className="text-[11px] text-ink-400 mt-2">“Not configured” = prepared but not delivered (no provider credentials on the server).</p>
    </Card>
  )
}
