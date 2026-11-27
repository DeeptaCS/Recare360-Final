import { useState } from 'react'
import { get, post, put } from '../api'
import { useAuth } from '../auth'
import { Async, Badge, Card, Field, Modal, PageHeader, StatusBadge, Table, fmtDateTime, pct, useAction, useLoad } from '../components/ui'

export default function Settings() {
  const { user } = useAuth()
  const isAdmin = user!.role === 'admin'
  const st = useLoad(() => get('/api/settings'), [])
  const rules = useLoad(() => get('/api/settings/rules'), [])
  const users = useLoad(() => (isAdmin ? get('/api/users') : Promise.resolve([])), [isAdmin])
  const depts = useLoad(() => get('/api/departments'), [])
  const [audit, setAudit] = useState(false)
  const [newUser, setNewUser] = useState(false)
  const [newDept, setNewDept] = useState('')
  const { run, busy } = useAction()

  return (
    <>
      <PageHeader title="Settings" subtitle="Configuration, rules, users and audit trail. Only administrators can change settings; permissions are enforced by the backend." />
      <div className="grid lg:grid-cols-2 gap-5">
        <Card title="Your account"><dl className="text-sm space-y-1.5"><div><span className="text-ink-500">Name:</span> {user!.full_name}</div><div><span className="text-ink-500">Role:</span> {user!.role_label}</div><div><span className="text-ink-500">Email:</span> {user!.email}</div><div><span className="text-ink-500">Department:</span> {user!.department || '—'}</div></dl></Card>
        <Card title="Integrations">
          <Async state={st}>{(s) => (
            <ul className="text-sm space-y-2">
              <li className="flex items-center justify-between"><span>GenAI discharge assistant</span>{s.llm.configured ? <Badge tone="green">{s.llm.provider} · {s.llm.model}</Badge> : <Badge tone="grey">not configured — template mode</Badge>}</li>
              <li className="flex items-center justify-between"><span>In-app notifications</span><Badge tone="green">active</Badge></li>
              <li className="flex items-center justify-between"><span>SMS delivery (Twilio)</span>{s.notification_channels.sms ? <Badge tone="green">configured</Badge> : <Badge tone="grey">not configured</Badge>}</li>
              <li className="flex items-center justify-between"><span>Email delivery (SMTP)</span>{s.notification_channels.email ? <Badge tone="green">configured</Badge> : <Badge tone="grey">not configured</Badge>}</li>
              <li className="text-[11px] text-ink-400">{s.notification_channels.note}</li>
            </ul>)}</Async>
        </Card>
        <Card title="Risk thresholds (read-only here)" actions={<span className="text-xs text-ink-500">Edit on Risk Intelligence</span>}>
          <Async state={st}>{(s) => <p className="text-sm">Medium ≥ {pct(s.risk_thresholds.medium)} · High ≥ {pct(s.risk_thresholds.high)} · Critical ≥ {pct(s.risk_thresholds.critical)}<br /><span className="text-xs text-ink-500">{s.risk_thresholds.source}</span></p>}</Async>
        </Card>
        <Card title="Departments" actions={isAdmin && <div className="flex gap-2"><input className="input !w-44" placeholder="New department" value={newDept} onChange={(e) => setNewDept(e.target.value)} /><button className="btn-secondary" disabled={busy || newDept.length < 2} onClick={async () => { const r = await run(() => post('/api/departments', { name: newDept }), 'Department added'); if (r) { setNewDept(''); depts.reload() } }}>Add</button></div>}>
          <Async state={depts}>{(d) => <div className="flex flex-wrap gap-2">{d.map((x: any) => <Badge key={x.id} tone="blue">{x.name}</Badge>)}</div>}</Async>
        </Card>
      </div>
      <Card className="mt-5" title="Intervention rules (configurable protocol mapping)">
        <Async state={rules}>{(r) => (
          <Table head={['Code', 'Intervention', 'Risk driver', 'Owner', 'Due (days)', 'Priority', 'Protocol reference', 'Active']} minW={980}>{r.map((x: any) => (
            <tr key={x.id}><td className="td text-xs">{x.code}</td><td className="td font-medium">{x.name}</td><td className="td text-xs">{x.driver}</td><td className="td capitalize text-xs">{x.suggested_owner_role}</td><td className="td">{x.due_in_days}</td><td className="td">{x.priority}</td><td className="td text-[11px] text-ink-500 max-w-[220px]">{x.protocol_ref}</td>
              <td className="td"><input type="checkbox" aria-label={`Toggle ${x.code}`} checked={x.is_active} disabled={!isAdmin || busy} onChange={async (e) => { await run(() => put(`/api/settings/rules/${x.id}`, { is_active: e.target.checked }), `Rule ${x.code} ${e.target.checked ? 'enabled' : 'disabled'}`); rules.reload() }} /></td></tr>))}</Table>)}</Async>
        <p className="text-[11px] text-ink-400 mt-2">Rules are configured demo protocols and need local clinical-governance sign-off. No LLM prescribes interventions.</p>
      </Card>
      {isAdmin && <>
        <Card className="mt-5" title="Users" actions={<button className="btn-primary" onClick={() => setNewUser(true)}>Add user</button>}>
          <Async state={users}>{(u) => (
            <Table head={['Name', 'Email', 'Role', 'Department', 'Status', '']} minW={720}>{u.map((x: any) => (
              <tr key={x.id}><td className="td font-medium">{x.full_name}</td><td className="td text-xs">{x.email}</td><td className="td">{x.role_label}</td><td className="td">{x.department || '—'}</td><td className="td"><StatusBadge s={x.is_active ? 'active' : 'cancelled'} /></td>
                <td className="td">{x.id !== user!.id && <button className="btn-secondary !py-1" disabled={busy} onClick={async () => { await run(() => put(`/api/users/${x.id}`, { is_active: !x.is_active }), x.is_active ? 'User deactivated' : 'User reactivated'); users.reload() }}>{x.is_active ? 'Deactivate' : 'Reactivate'}</button>}</td></tr>))}</Table>)}</Async>
        </Card>
        <Card className="mt-5" title="Audit log" actions={<button className="btn-secondary" onClick={() => setAudit(!audit)}>{audit ? 'Hide' : 'Show recent activity'}</button>}>
          {audit ? <AuditLog /> : <p className="text-sm text-ink-500">All important actions (logins, predictions, reviews, decisions, imports, status changes) are recorded.</p>}
        </Card>
        <NewUser open={newUser} onClose={() => setNewUser(false)} depts={depts.data || []} onDone={() => { setNewUser(false); users.reload() }} />
      </>}
    </>
  )
}

function AuditLog() {
  const [q, setQ] = useState('')
  const log = useLoad(() => get('/api/audit-logs', { action: q || undefined, limit: 100 }), [q])
  return (
    <>
      <div className="max-w-xs mb-3"><Field label="Filter by action prefix (e.g. review, task, auth)"><input className="input" value={q} onChange={(e) => setQ(e.target.value)} /></Field></div>
      <Async state={log}>{(l) => (
        <Table head={['When', 'User', 'Action', 'Entity', 'Detail']} minW={780}>{l.map((a: any) => <tr key={a.id}><td className="td text-xs whitespace-nowrap">{fmtDateTime(a.created_at)}</td><td className="td text-xs">{a.user || '—'}</td><td className="td text-xs font-medium">{a.action}</td><td className="td text-xs">{a.entity} {a.entity_id}</td><td className="td text-[11px] text-ink-500 max-w-[280px] truncate" title={JSON.stringify(a.detail)}>{a.detail ? JSON.stringify(a.detail) : ''}</td></tr>)}</Table>)}</Async>
    </>
  )
}

function NewUser({ open, onClose, depts, onDone }: { open: boolean; onClose: () => void; depts: any[]; onDone: () => void }) {
  const [f, setF] = useState<any>({ email: '', full_name: '', password: '', role: 'coordinator', department_id: '' })
  const { run, busy } = useAction()
  const ok = f.email.includes('@') && f.full_name.length >= 2 && f.password.length >= 10
  return (
    <Modal open={open} onClose={onClose} title="Add user" footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!ok || busy} onClick={async () => { const r = await run(() => post('/api/users', { ...f, department_id: f.department_id ? +f.department_id : null }), 'User created'); if (r) { setF({ ...f, email: '', full_name: '', password: '' }); onDone() } }}>Create user</button></>}>
      <div className="space-y-3">
        <Field label="Full name"><input className="input" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Email"><input type="email" className="input" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Temporary password" hint="At least 10 characters"><input type="password" className="input" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="admin">Hospital Administrator</option><option value="clinician">Clinician</option><option value="coordinator">Care Coordinator</option></select></Field>
          <Field label="Department"><select className="input" value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })}><option value="">None</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field></div>
      </div>
    </Modal>
  )
}
