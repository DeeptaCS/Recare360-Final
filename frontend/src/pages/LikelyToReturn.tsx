import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get } from '../api'
import { Async, Card, Empty, Field, PageHeader, RiskBadge, Kpi, SyntheticBadge, Table, fmtDate, pct, useLoad } from '../components/ui'

export default function LikelyToReturn() {
  const [category, setCategory] = useState('')
  const [dept, setDept] = useState('')
  const depts = useLoad(() => get('/api/departments'), [])
  const list = useLoad(() => get('/api/likely-to-return', { ...(category && { category }), ...(dept && { department_id: dept }) }), [category, dept])

  return (
    <>
      <PageHeader title="Likely to Return" subtitle="Discharged patients still inside their 30-day readmission window, highest predicted risk first." />
      <div className="card p-4 mb-4 grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <Field label="Risk category"><select className="input" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All</option>{['critical', 'high', 'medium', 'low'].map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
        <Field label="Department"><select className="input" value={dept} onChange={(e) => setDept(e.target.value)}><option value="">All</option>{(depts.data || []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
      </div>
      <Async state={list}>{(d) => (
        <>
          <div className="grid sm:grid-cols-3 gap-4 mb-4">
            <Kpi label="Patients in window" value={d.total} />
            <Kpi label="Expected readmissions (estimate)" value={d.expected_readmissions} />
            <Kpi label="Still admitted (not yet in window)" value={d.still_admitted} />
          </div>
          {d.items.length === 0 ? <Card><Empty title="No discharged patients inside the 30-day window" hint={`Patients appear here after their actual discharge date is recorded and a prediction exists.${d.discharged_unscored ? ` ${d.discharged_unscored} discharged patient(s) are unscored — run predictions from the Patients page.` : ''}`} /></Card> : (
            <Table head={['Patient', 'Risk', 'Dept', 'Discharged', 'Days since', 'Days left', 'Window ends', 'Open gaps', 'Open tasks']} minW={900}>
              {d.items.map((i: any) => (
                <tr key={i.encounter_id} className="hover:bg-mist">
                  <td className="td"><Link className="font-medium text-brand-700 hover:underline" to={`/patients/${i.patient_id}`}>{i.patient_name}</Link><div className="text-xs text-ink-500 flex gap-1.5">{i.mrn} {i.is_synthetic && <SyntheticBadge />}</div></td>
                  <td className="td"><RiskBadge cat={i.risk_category} /> <span className="text-xs text-ink-500">{pct(i.probability)}</span></td>
                  <td className="td text-xs">{i.department}</td>
                  <td className="td">{fmtDate(i.discharge_date)}</td>
                  <td className="td">{i.days_since_discharge}</td>
                  <td className="td font-bold text-brand-700">{i.days_left}</td>
                  <td className="td">{fmtDate(i.window_end)}</td>
                  <td className="td">{i.open_gaps}</td>
                  <td className="td">{i.open_tasks}</td>
                </tr>))}
            </Table>)}
          <p className="text-xs text-ink-500 mt-3">{d.note}</p>
        </>)}</Async>
    </>
  )
}
