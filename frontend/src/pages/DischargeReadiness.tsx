import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get } from '../api'
import { GapList } from '../components/clinical'
import { Async, Badge, Card, Empty, PageHeader, RiskBadge, fmtDate, useLoad } from '../components/ui'

export default function DischargeReadiness() {
  const wl = useLoad(() => get('/api/worklist', { size: 100 }), [])
  const [sel, setSel] = useState<any>(null)
  const items = [...(wl.data?.items || [])].sort((a, b) => b.open_gaps - a.open_gaps)
  const active = sel || items[0]
  const gaps = useLoad(() => (active ? get(`/api/patients/${active.patient_id}/care-gaps`) : Promise.resolve(null)), [active?.patient_id])
  const refresh = () => { gaps.reload(); wl.reload() }
  const total = items.reduce((s, i) => s + i.open_gaps, 0)

  return (
    <>
      <PageHeader title="Discharge Readiness — Care Gap Radar" subtitle="Unresolved operational discharge requirements, routed to the responsible team. These are operational gaps for clinician review — not a determination that a patient is medically unfit for discharge." />
      <Async state={wl}>{() => items.length === 0 ? <Card><Empty title="No scored patients yet" hint="Care gaps appear once patients are in the system." /></Card> : (
        <div className="grid lg:grid-cols-3 gap-5">
          <Card title="Patients" actions={<Badge tone="amber">{total} open gaps</Badge>} pad={false} className="lg:col-span-1 overflow-hidden">
            <ul className="divide-y divide-line max-h-[620px] overflow-y-auto">
              {items.map((i) => (
                <li key={i.encounter_id}><button onClick={() => setSel(i)} className={`w-full text-left px-5 py-3 hover:bg-mist ${active?.encounter_id === i.encounter_id ? 'bg-brand-50' : ''}`}>
                  <div className="flex items-center justify-between gap-2"><span className="font-medium text-sm">{i.patient_name}</span><Badge tone={i.open_gaps ? (i.open_gaps > 3 ? 'red' : 'amber') : 'green'}>{i.open_gaps} gaps</Badge></div>
                  <div className="flex items-center gap-2 mt-1 text-xs text-ink-500"><RiskBadge cat={i.risk_category} /> discharge {fmtDate(i.actual_discharge_date || i.expected_discharge_date)}</div></button></li>))}
            </ul>
          </Card>
          <Card title={active ? <span>{active.patient_name} <Link className="text-xs text-brand-600 ml-2" to={`/patients/${active.patient_id}`}>open profile</Link></span> : 'Gaps'} className="lg:col-span-2">
            <Async state={gaps}>{(g) => g && (g.gaps.length === 0 ? <Empty title="No care gaps" hint="All tracked discharge requirements are satisfied." /> : (
              <>
                <div className="grid grid-cols-3 gap-3 mb-4 text-center">
                  <div className="rounded-lg bg-mist p-3"><div className="text-2xl font-bold text-amber-600">{g.unresolved}</div><div className="text-xs text-ink-500">unresolved</div></div>
                  <div className="rounded-lg bg-mist p-3"><div className="text-2xl font-bold text-emerald-600">{g.total - g.unresolved}</div><div className="text-xs text-ink-500">resolved</div></div>
                  <div className="rounded-lg bg-mist p-3"><div className="text-2xl font-bold text-ink-700">{g.total}</div><div className="text-xs text-ink-500">total</div></div>
                </div>
                <GapList gaps={g.gaps} onChanged={refresh} />
              </>))}</Async>
          </Card>
        </div>)}</Async>
    </>
  )
}
