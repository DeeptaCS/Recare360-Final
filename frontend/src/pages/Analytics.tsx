import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get } from '../api'
import { Async, Badge, Card, Empty, Field, PageHeader, RISK_COLORS, Table, useLoad } from '../components/ui'
import { Filters, clean } from './Overview'

export default function Analytics() {
  const [f, setF] = useState<any>({ date_from: '', date_to: '', department_id: '', patient_category: '', risk: '' })
  const depts = useLoad(() => get('/api/departments'), [])
  const dp = useLoad(() => get('/api/analytics/departments', clean({ date_from: f.date_from, date_to: f.date_to, patient_category: f.patient_category })), [f.date_from, f.date_to, f.patient_category])
  const rd = useLoad(() => get('/api/analytics/readmissions', clean({ department_id: f.department_id })), [f.department_id])
  const ov = useLoad(() => get('/api/analytics/overview', clean(f)), [JSON.stringify(f)])
  return (
    <>
      <PageHeader title="Analytics" subtitle="Department-level readmission analytics. Observed outcomes (historical UCI data) and model predictions are always shown separately." />
      <Filters f={f} setF={setF} depts={depts.data || []} />
      <Async state={ov}>{(o) => (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
          {[['Follow-up completion', o.current.followup_completion_pct == null ? '—' : o.current.followup_completion_pct + '%', `${o.current.followup_tasks_total} tasks`], ['Overdue interventions', o.current.overdue_interventions, ''], ['Pending approvals', o.current.pending_clinician_approvals, ''], ['Unresolved care gaps', o.current.unresolved_care_gaps, '']].map(([k, v, s]: any) => (
            <div key={k} className="card p-4"><div className="text-xs text-ink-500">{k}</div><div className="text-2xl font-bold text-brand-600 mt-1">{v}</div><div className="text-[11px] text-ink-400">{s}</div></div>))}
        </div>)}</Async>
      <div className="grid lg:grid-cols-2 gap-5">
        <Card title={<>Department: predicted high-risk vs open gaps <Badge tone="blue">current / predicted</Badge></>}>
          <Async state={dp}>{(d) => <ResponsiveContainer width="100%" height={280}><BarChart data={d.items}><CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="department" tick={{ fontSize: 10 }} interval={0} angle={-20} textAnchor="end" height={60} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Legend /><Bar dataKey="high_risk" name="High/critical (predicted)" fill="#EE7B3C" radius={[3, 3, 0, 0]} /><Bar dataKey="open_gaps" name="Open care gaps" fill="#2F7BE5" radius={[3, 3, 0, 0]} /><Bar dataKey="overdue_tasks" name="Overdue tasks" fill="#DC4C4C" radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer>}</Async>
        </Card>
        <Card title={<>Department: observed historical 30-day readmission rate <Badge tone="teal">observed</Badge></>}>
          <Async state={dp}>{(d) => <ResponsiveContainer width="100%" height={280}><BarChart data={d.items.map((x: any) => ({ department: x.department, rate: x.historical_observed_rate == null ? null : +(x.historical_observed_rate * 100).toFixed(1), n: x.historical_encounters }))}><CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="department" tick={{ fontSize: 10 }} interval={0} angle={-20} textAnchor="end" height={60} /><YAxis unit="%" tick={{ fontSize: 11 }} /><Tooltip formatter={(v: any, n: any, p: any) => [`${v}% (n=${p.payload.n})`, 'Observed <30d rate']} /><Bar dataKey="rate" fill="#14B8A6" radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer>}</Async>
          <p className="text-[11px] text-ink-400 mt-1">Source: UCI Diabetes 130-US Hospitals (held-out test-split sample). Not this hospital's outcomes.</p>
        </Card>
        <Card title="Historical observed rate by age band">
          <Async state={rd}>{(r) => r.historical_by_age.length === 0 ? <Empty title="No historical data" /> : <ResponsiveContainer width="100%" height={260}><BarChart data={r.historical_by_age.map((x: any) => ({ band: x.band, rate: +(x.observed_rate * 100).toFixed(1), n: x.encounters }))}><CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="band" tick={{ fontSize: 11 }} /><YAxis unit="%" tick={{ fontSize: 11 }} /><Tooltip formatter={(v: any, n: any, p: any) => [`${v}% (n=${p.payload.n})`, 'Observed']} /><Bar dataKey="rate" fill="#1F66CC" radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer>}</Async>
        </Card>
        <Card title="Model back-test: predicted category vs observed outcome">
          <Async state={rd}>{(r) => (<>
            <Table head={['Predicted category', 'Encounters', 'Mean predicted', 'Observed <30d rate']} minW={420}>{r.historical_backtest_by_predicted_category.map((x: any) => <tr key={x.category}><td className="td"><Badge tone={x.category}>{x.category}</Badge></td><td className="td">{x.encounters}</td><td className="td">{x.mean_predicted == null ? '—' : (x.mean_predicted * 100).toFixed(1) + '%'}</td><td className="td">{x.observed_rate == null ? '—' : (x.observed_rate * 100).toFixed(1) + '%'}</td></tr>)}</Table>
            <p className="text-[11px] text-ink-400 mt-2">{r.backtest_note}</p></>)}</Async>
        </Card>
      </div>
      <Trends deptId={f.department_id} category={f.patient_category} />
      <Capacity deptId={f.department_id} />
    </>
  )
}

function Capacity({ deptId }: { deptId: string }) {
  const [p, setP] = useState<any>({ readmissions: '', avg_los: '', beds: 300, occupancy_pct: 80, period_days: 365, reach_pct: 50, reduction_pct: 10 })
  const q = clean({ ...p, department_id: deptId })
  const cap = useLoad(() => get('/api/analytics/capacity', q), [JSON.stringify(q)])
  const num = (k: string, l: string, ph?: string) => <Field label={l}><input type="number" min={0} className="input" placeholder={ph} value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })} /></Field>
  return (
    <Card className="mt-5" title="Bed Capacity Impact Simulator" actions={<Badge tone="amber">hypothetical estimate</Badge>}>
      <div className="grid sm:grid-cols-2 lg:grid-cols-7 gap-3">
        {num('readmissions', 'Historical readmissions', cap.data ? String(cap.data.derived_from_database.historical_readmissions) : 'from DB')}
        {num('avg_los', 'Avg length of stay (days)', cap.data ? String(cap.data.derived_from_database.avg_length_of_stay) : 'from DB')}
        {num('beds', 'Hospital beds')}{num('occupancy_pct', 'Avg occupancy %')}{num('period_days', 'Period (days)')}{num('reach_pct', 'Patients reached by intervention %')}{num('reduction_pct', 'Assumed readmission reduction %')}
      </div>
      <p className="text-[11px] text-ink-400 mt-1">Leave readmissions / length of stay blank to use values derived from the database (historical UCI records in scope).</p>
      <Async state={cap}>{(c) => (
        <div className="mt-4 space-y-4">
          <div className="grid sm:grid-cols-4 gap-3 text-center">
            {[['Readmission-associated bed-days (historical)', c.result.historical_readmission_bed_days], ['Hypothetical avoided bed-days', c.result.hypothetical_avoided_bed_days], ['Equivalent beds freed', c.result.equivalent_beds_freed], ['% of occupied beds', c.result.pct_of_occupied_beds == null ? '—' : c.result.pct_of_occupied_beds + '%']].map(([k, v]: any) => <div key={k} className="rounded-lg bg-mist p-3"><div className="text-xl font-bold text-teal-700">{v}</div><div className="text-[11px] text-ink-500">{k}</div></div>)}
          </div>
          <Table head={['Scenario (relative reduction)', 'Avoided bed-days', 'Beds freed', '% of occupied beds']} minW={460}>{c.scenarios.map((s: any) => <tr key={s.reduction_pct}><td className="td">{s.reduction_pct}% reduction</td><td className="td">{s.hypothetical_avoided_bed_days}</td><td className="td">{s.equivalent_beds_freed}</td><td className="td">{s.pct_of_occupied_beds}%</td></tr>)}</Table>
          <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">{c.disclaimer}</div>
        </div>)}</Async>
    </Card>
  )
}

function Trends({ deptId, category }: { deptId: string; category: string }) {
  const [period, setPeriod] = useState('week')
  const q = clean({ period, department_id: deptId, patient_category: category })
  const tr = useLoad(() => get('/api/analytics/trends', q), [JSON.stringify(q)])
  return (
    <Card className="mt-5" title={<>Readmission trends over time <Badge tone="blue">predicted</Badge> <Badge tone="teal">observed</Badge></>}
      actions={<select className="input !w-32" value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period"><option value="week">Weekly</option><option value="month">Monthly</option></select>}>
      <Async state={tr}>{(t) => t.series.length === 0 ? <Empty title="No dated discharges yet" hint="Trends appear once patients have a recorded discharge date (use Mark discharged on a patient profile)." /> : (
        <>
          <ResponsiveContainer width="100%" height={300}>
            <ComposedChart data={t.series.map((s: any) => ({ period: s.period, discharged: s.discharged, predicted: s.mean_predicted_risk == null ? null : +(s.mean_predicted_risk * 100).toFixed(1), observed: s.observed_rate == null ? null : +(s.observed_rate * 100).toFixed(1) }))}>
              <CartesianGrid vertical={false} stroke="#E5EAF0" /><XAxis dataKey="period" tick={{ fontSize: 10 }} /><YAxis yAxisId="l" allowDecimals={false} tick={{ fontSize: 11 }} /><YAxis yAxisId="r" orientation="right" unit="%" tick={{ fontSize: 11 }} />
              <Tooltip /><Legend />
              <Bar yAxisId="l" dataKey="discharged" name="Discharges" fill="#CFE0F7" radius={[3, 3, 0, 0]} />
              <Line yAxisId="r" dataKey="predicted" name="Mean predicted risk %" stroke="#1F66CC" strokeWidth={2} dot />
              <Line yAxisId="r" dataKey="observed" name="Observed 30-day rate % (recorded outcomes)" stroke="#14B8A6" strokeWidth={2} strokeDasharray="5 3" dot connectNulls={false} />
            </ComposedChart>
          </ResponsiveContainer>
          <Table head={['Department', 'Discharges', 'Mean predicted risk', 'High/critical', 'Outcomes recorded', 'Observed readmissions']} minW={640}>{t.by_department.map((d: any) => (
            <tr key={d.department}><td className="td font-medium">{d.department}</td><td className="td">{d.discharged}</td><td className="td">{d.mean_predicted_risk == null ? '—' : (d.mean_predicted_risk * 100).toFixed(1) + '%'}</td><td className="td">{d.high_risk}</td><td className="td">{d.outcomes_recorded}</td><td className="td">{d.outcomes_recorded ? `${d.recorded_readmissions} (${(d.observed_rate * 100).toFixed(0)}%)` : '—'}</td></tr>))}</Table>
          <p className="text-[11px] text-ink-400 mt-2">{t.label}</p>
        </>)}</Async>
    </Card>
  )
}
