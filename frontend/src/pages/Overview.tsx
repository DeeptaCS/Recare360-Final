import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from 'recharts'
import { get } from '../api'
import { useAuth } from '../auth'
import { Async, Badge, Card, Field, Kpi, PageHeader, RISK_COLORS, RiskBadge, StatusBadge, Table, fmtDate, pct, useLoad, Empty } from '../components/ui'

export function Filters({ f, setF, depts }: { f: any; setF: (x: any) => void; depts: any[] }) {
  const set = (k: string, v: string) => setF({ ...f, [k]: v })
  return (
    <div className="card p-4 grid grid-cols-2 md:grid-cols-5 gap-3 mb-5">
      <Field label="From (admission)"><input type="date" className="input" value={f.date_from} onChange={(e) => set('date_from', e.target.value)} /></Field>
      <Field label="To"><input type="date" className="input" value={f.date_to} onChange={(e) => set('date_to', e.target.value)} /></Field>
      <Field label="Department"><select className="input" value={f.department_id} onChange={(e) => set('department_id', e.target.value)}><option value="">All</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
      <Field label="Patient category"><select className="input" value={f.patient_category} onChange={(e) => set('patient_category', e.target.value)}><option value="">All current</option><option value="synthetic">Synthetic demo</option><option value="imported">CSV imported</option></select></Field>
      <Field label="Risk category"><select className="input" value={f.risk} onChange={(e) => set('risk', e.target.value)}><option value="">All</option>{['critical', 'high', 'medium', 'low'].map((r) => <option key={r}>{r}</option>)}</select></Field>
    </div>
  )
}
export const clean = (f: any) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ''))

function Priorities({ wl }: { wl: any }) {
  return (
    <Card title="Today's priorities" actions={<Link className="text-sm text-brand-600" to="/worklist">Full worklist</Link>}>
      <Async state={wl}>{(d) => d.items.length === 0 ? <Empty title="No scored patients yet" hint="Score patients from the Patients page." /> : (
        <ol className="divide-y divide-line">{d.items.map((i: any, n: number) => (
          <li key={i.encounter_id} className="py-3 flex gap-3">
            <span className="h-6 w-6 shrink-0 rounded-full bg-brand-50 text-brand-700 text-xs font-bold flex items-center justify-center">{n + 1}</span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2"><Link to={`/patients/${i.patient_id}`} className="font-medium hover:text-brand-600 truncate">{i.patient_name}</Link><div className="flex items-center gap-2 shrink-0"><RiskBadge cat={i.risk_category} /><span className="text-xs font-bold text-brand-700" title="Priority score">{i.priority_score}</span></div></div>
              <div className="text-xs text-ink-500 mt-0.5">{i.reason}</div>
            </div>
          </li>))}</ol>)}</Async>
    </Card>
  )
}

function CoordinatorHome() {
  const tasks = useLoad(() => get('/api/followups', { mine: true, size: 100 }), [])
  const wl = useLoad(() => get('/api/worklist', { size: 5 }), [])
  return (
    <>
      <PageHeader title="My day" subtitle="Your assigned follow-ups and the highest-priority patients." />
      <div className="grid lg:grid-cols-2 gap-5">
        <Priorities wl={wl} />
        <Card title="My open tasks" actions={<Link className="text-sm text-brand-600" to="/coordination">Open coordination</Link>}>
          <Async state={tasks}>{(d) => d.items.length === 0 ? <Empty title="No tasks assigned to you" hint="Approved interventions appear here." /> : (
            <ul className="divide-y divide-line">{d.items.filter((t: any) => !['completed', 'cancelled'].includes(t.status)).slice(0, 8).map((t: any) => (
              <li key={t.id} className="py-2.5 flex items-center justify-between gap-2 text-sm"><div><div className="font-medium">{t.title}</div><div className="text-xs text-ink-500">{t.patient_name} · due {fmtDate(t.due_date)}</div></div><StatusBadge s={t.status} /></li>))}</ul>)}</Async>
        </Card>
      </div>
    </>
  )
}

export default function Overview() {
  const { user } = useAuth()
  if (user!.role === 'coordinator') return <CoordinatorHome />
  return <AdminOverview />
}

function AdminOverview() {
  const [f, setF] = useState<any>({ date_from: '', date_to: '', department_id: '', patient_category: '', risk: '' })
  const depts = useLoad(() => get('/api/departments'), [])
  const ov = useLoad(() => get('/api/analytics/overview', clean(f)), [JSON.stringify(f)])
  const dp = useLoad(() => get('/api/analytics/departments', clean({ date_from: f.date_from, date_to: f.date_to, patient_category: f.patient_category })), [f.date_from, f.date_to, f.patient_category])
  const wl = useLoad(() => get('/api/worklist', { size: 5 }), [])
  return (
    <>
      <PageHeader title="Hospital overview" subtitle="Every figure is computed from persisted records. Predicted values (model output) are kept separate from observed outcomes." />
      <Filters f={f} setF={setF} depts={depts.data || []} />
      <Async state={ov}>{(d) => {
        const c = d.current
        const dist = ['low', 'medium', 'high', 'critical'].map((k) => ({ name: k, count: c.predicted_distribution[k] }))
        return (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-5 gap-3 mb-5">
              <Kpi label="Total patients" value={c.total_patients} sub={`${c.total_encounters} encounters`} />
              <Kpi label="Patients discharged" value={c.discharged} tone="green" />
              <Kpi label="High-risk (predicted)" value={c.high_risk} tone="red" sub="high + critical, model output" />
              <Kpi label="Follow-up completion" value={c.followup_completion_pct == null ? '—' : `${c.followup_completion_pct}%`} sub={`${c.followup_tasks_total} tasks`} tone="green" />
              <Kpi label="Overdue interventions" value={c.overdue_interventions} tone={c.overdue_interventions ? 'red' : 'green'} />
              <Kpi label="Pending clinician approvals" value={c.pending_clinician_approvals} tone="amber" />
              <Kpi label="Unresolved care gaps" value={c.unresolved_care_gaps} tone="amber" />
              <Kpi label="Scored encounters" value={`${c.scored}/${c.total_encounters}`} />
              <Kpi label="Observed 30-day readmissions (recorded)" value={c.observed_30d_readmissions_recorded} sub={`${c.recorded_outcomes} outcomes recorded`} />
              <Kpi label="Historical observed 30-day rate" value={d.historical.observed_rate == null ? '—' : pct(d.historical.observed_rate)} sub={`UCI, n=${d.historical.encounters}`} />
            </div>
            <div className="grid lg:grid-cols-2 gap-5 mb-5">
              <Card title={<>Predicted readmission-risk distribution <Badge tone="blue">predicted</Badge></>}>
                {c.scored === 0 ? <Empty title="No predictions yet" hint="Run predictions from a patient profile or the Patients page." /> : (
                  <ResponsiveContainer width="100%" height={260}><BarChart data={dist}><CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="name" tick={{ fontSize: 12 }} /><YAxis allowDecimals={false} tick={{ fontSize: 12 }} /><Tooltip /><Bar dataKey="count" name="Encounters" radius={[4, 4, 0, 0]}>{dist.map((x) => <Cell key={x.name} fill={RISK_COLORS[x.name]} />)}</Bar></BarChart></ResponsiveContainer>)}
                <p className="text-[11px] text-ink-400 mt-2">{c.label}</p>
              </Card>
              <Priorities wl={wl} />
            </div>
          </>)
      }}</Async>
      <Card title="Department view" actions={<Link className="text-sm text-brand-600" to="/analytics">More analytics</Link>}>
        <Async state={dp}>{(d) => (
          <>
            <div className="grid lg:grid-cols-2 gap-5">
              <div>
                <div className="text-xs font-medium text-ink-500 mb-1">Mean predicted risk (current) vs observed historical 30-day rate</div>
                <ResponsiveContainer width="100%" height={260}>
                  <BarChart data={d.items.map((x: any) => ({ name: x.department, predicted: x.mean_predicted_risk == null ? null : +(x.mean_predicted_risk * 100).toFixed(1), observed: x.historical_observed_rate == null ? null : +(x.historical_observed_rate * 100).toFixed(1) }))}>
                    <CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="name" tick={{ fontSize: 10 }} interval={0} angle={-20} textAnchor="end" height={60} /><YAxis unit="%" tick={{ fontSize: 11 }} /><Tooltip formatter={(v: any) => `${v}%`} /><Legend />
                    <Bar dataKey="predicted" name="Predicted (model, current)" fill="#2F7BE5" radius={[3, 3, 0, 0]} /><Bar dataKey="observed" name="Observed (UCI historical)" fill="#14B8A6" radius={[3, 3, 0, 0]} />
                  </BarChart></ResponsiveContainer>
              </div>
              <Table head={['Department', 'Current', 'High-risk', 'Open gaps', 'Overdue']} minW={420}>{d.items.map((x: any) => (
                <tr key={x.department_id}><td className="td font-medium">{x.department}</td><td className="td">{x.current_encounters}</td><td className="td">{x.high_risk}</td><td className="td">{x.open_gaps}</td><td className="td">{x.overdue_tasks}</td></tr>))}</Table>
            </div>
            <p className="text-[11px] text-ink-400 mt-3">{d.note}. Readmission prevention rates are intentionally not calculated — no controlled outcome data exists for these interventions.</p>
          </>)}</Async>
      </Card>
    </>
  )
}
