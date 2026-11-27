import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { get, put } from '../api'
import { useAuth } from '../auth'
import { Async, Badge, Card, Empty, Field, PageHeader, Pager, RiskBadge, SyntheticBadge, Table, fmtDate, pct, useAction, useLoad } from '../components/ui'

const COMP_LABEL: any = { risk: 'Predicted risk', urgency: 'Discharge urgency', gaps: 'Unresolved care gaps', overdue: 'Overdue follow-ups', deadline: 'Task deadlines' }

export default function Worklist() {
  const { user } = useAuth()
  const [f, setF] = useState<any>({ category: '', department_id: '', discharge_from: '', discharge_to: '', coordinator_id: '', pending_approval: '', overdue_action: '' })
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | null>(null)
  const [w, setW] = useState<any>(null)
  const depts = useLoad(() => get('/api/departments'), [])
  const coords = useLoad(() => get('/api/users', { role: 'coordinator' }), [])
  const params = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ''))
  const list = useLoad(() => get('/api/worklist', { ...params, page_no: page, size: 20 }), [JSON.stringify(f), page])
  const { run, busy } = useAction()
  const set = (k: string, v: string) => { setF({ ...f, [k]: v }); setPage(1) }
  const quick = (c: string) => <button key={c} onClick={() => set('category', f.category === c ? '' : c)} className={`btn !py-1 border ${f.category === c ? 'bg-brand-600 text-white border-brand-600' : 'bg-white text-ink-700 border-line'}`}>{c}</button>

  return (
    <>
      <PageHeader title="Care Worklist" subtitle="Patients ranked by a transparent priority score combining predicted risk, discharge urgency, unresolved care gaps, overdue follow-ups and task deadlines." />
      <div className="card p-4 mb-4 space-y-3">
        <div className="flex flex-wrap gap-2 items-center"><span className="text-xs font-medium text-ink-500 mr-1">Risk:</span>{['critical', 'high', 'medium', 'low'].map(quick)}</div>
        <div className="grid sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <Field label="Department"><select className="input" value={f.department_id} onChange={(e) => set('department_id', e.target.value)}><option value="">All</option>{(depts.data || []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <Field label="Discharge from"><input type="date" className="input" value={f.discharge_from} onChange={(e) => set('discharge_from', e.target.value)} /></Field>
          <Field label="Discharge to"><input type="date" className="input" value={f.discharge_to} onChange={(e) => set('discharge_to', e.target.value)} /></Field>
          <Field label="Coordinator"><select className="input" value={f.coordinator_id} onChange={(e) => set('coordinator_id', e.target.value)}><option value="">Any</option>{(coords.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
          <Field label="Pending approval"><select className="input" value={f.pending_approval} onChange={(e) => set('pending_approval', e.target.value)}><option value="">Any</option><option value="true">Yes</option><option value="false">No</option></select></Field>
          <Field label="Overdue action"><select className="input" value={f.overdue_action} onChange={(e) => set('overdue_action', e.target.value)}><option value="">Any</option><option value="true">Has overdue</option></select></Field>
        </div>
      </div>
      <Async state={list}>{(d) => (
        <>
          {d.items.length === 0 ? <Card><Empty title="No patients on the worklist" hint="Only scored current patients appear here. Run predictions from the Patients page, or relax the filters." /></Card> : (
            <Table head={['', 'Patient', 'Risk', 'Dept', 'Discharge', 'Gaps', 'Overdue', 'Approval', 'Priority']} minW={900}>
              {d.items.map((i: any) => (
                <Fragment key={i.encounter_id}>
                  <tr className="hover:bg-mist">
                    <td className="td w-8"><button aria-label="Show score breakdown" onClick={() => setOpen(open === i.encounter_id ? null : i.encounter_id)}>{open === i.encounter_id ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</button></td>
                    <td className="td"><Link className="font-medium text-brand-700 hover:underline" to={`/patients/${i.patient_id}`}>{i.patient_name}</Link><div className="text-xs text-ink-500 flex gap-1.5">{i.mrn} {i.is_synthetic && <SyntheticBadge />}</div></td>
                    <td className="td"><RiskBadge cat={i.risk_category} /> <span className="text-xs text-ink-500">{pct(i.probability)}</span></td>
                    <td className="td text-xs">{i.department}</td>
                    <td className="td">{fmtDate(i.actual_discharge_date || i.expected_discharge_date)}</td>
                    <td className="td">{i.open_gaps}</td>
                    <td className="td">{i.overdue_tasks ? <Badge tone="red">{i.overdue_tasks}</Badge> : 0}</td>
                    <td className="td">{i.pending_approval ? <Badge tone="amber">pending</Badge> : <span className="text-ink-400">—</span>}</td>
                    <td className="td font-bold text-brand-700">{i.priority_score}</td>
                  </tr>
                  {open === i.encounter_id && (
                    <tr><td colSpan={9} className="bg-mist px-6 py-3 border-t border-line">
                      <div className="text-xs font-medium text-ink-500 mb-2">Score breakdown — weight × component (0–1)</div>
                      <div className="grid sm:grid-cols-5 gap-3">{Object.keys(COMP_LABEL).map((k) => (
                        <div key={k}><div className="text-[11px] text-ink-500">{COMP_LABEL[k]}</div><div className="h-1.5 rounded bg-white border border-line mt-1"><div className="h-full rounded bg-brand-500" style={{ width: `${i.components[k] * 100}%` }} /></div>
                          <div className="text-[11px] mt-1">{i.components[k].toFixed(2)} × {d.weights[k]} = <b>{(i.components[k] * d.weights[k]).toFixed(1)}</b></div></div>))}</div></td></tr>)}
                </Fragment>))}
            </Table>)}
          <Pager page={d.page} size={d.size} total={d.total} onPage={setPage} />
          <Card className="mt-5" title="Prioritization logic" actions={<Badge tone="blue">{user!.role === 'admin' ? 'editable' : 'read-only'}</Badge>}>
            <p className="text-xs text-ink-500 mb-3">{d.explanation} Risk component = probability ÷ critical threshold (capped at 1).</p>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 max-w-3xl">
              {Object.keys(COMP_LABEL).map((k) => <Field key={k} label={`${COMP_LABEL[k]} weight`}><input type="number" min={0} max={100} className="input" disabled={user!.role !== 'admin'} value={(w || d.weights)[k]} onChange={(e) => setW({ ...(w || d.weights), [k]: +e.target.value })} /></Field>)}
            </div>
            {user!.role === 'admin' && <button className="btn-primary mt-3" disabled={busy || !w} onClick={async () => { const r = await run(() => put('/api/worklist/weights', w), 'Priority weights saved'); if (r) { setW(null); list.reload() } }}>Save weights</button>}
          </Card>
        </>)}</Async>
    </>
  )
}
