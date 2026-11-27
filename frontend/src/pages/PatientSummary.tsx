import { Link, useParams } from 'react-router-dom'
import { Printer, ArrowLeft } from 'lucide-react'
import { get } from '../api'
import { Logo } from '../components/Logo'
import { Async, Badge, RiskBadge, fmtDate, fmtDateTime, pct, useLoad } from '../components/ui'

const Row = ({ k, v }: { k: string; v: any }) => <div className="flex gap-2"><dt className="w-32 shrink-0 text-ink-500">{k}</dt><dd className="font-medium">{v ?? '—'}</dd></div>
const H = ({ children }: { children: string }) => <h2 className="text-[11px] font-bold uppercase tracking-wide text-brand-700 border-b border-line pb-1 mb-2 mt-4">{children}</h2>

export default function PatientSummary() {
  const { id } = useParams()
  const s = useLoad(() => get(`/api/patients/${id}/summary`), [id])
  return (
    <div className="min-h-screen bg-white">
      <div className="no-print flex items-center justify-between gap-2 px-4 py-3 border-b border-line bg-mist">
        <Link to={`/patients/${id}`} className="btn-secondary"><ArrowLeft size={15} /> Back to patient</Link>
        <button className="btn-primary" onClick={() => window.print()}><Printer size={15} /> Print / Save as PDF</button>
      </div>
      <Async state={s}>{(d) => {
        const p = d.patient, e = d.encounter, r = d.risk
        return (
          <article className="max-w-[820px] mx-auto px-6 py-6 text-[12px] leading-relaxed">
            <header className="flex items-start justify-between border-b-2 border-brand-600 pb-3">
              <div><Logo /><div className="text-[11px] text-ink-500 mt-1">Readmission risk & care-coordination summary</div></div>
              <div className="text-right text-[11px] text-ink-500">Generated {fmtDateTime(d.generated_at)}<br />by {d.generated_by}</div>
            </header>
            <div className="flex items-center gap-2 mt-3"><h1 className="text-lg font-bold">{p.name}</h1>{p.is_synthetic && <Badge tone="teal">synthetic demo patient</Badge>}</div>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-1 mt-1">
              <Row k="MRN / Encounter" v={`${p.mrn} / ${e.code}`} /><Row k="Department" v={e.department} />
              <Row k="Age / Gender" v={`${p.age ?? '—'} / ${p.gender ?? '—'}`} /><Row k="Language" v={p.language} />
              <Row k="Primary diagnosis" v={e.primary_diagnosis} /><Row k="Length of stay" v={e.length_of_stay != null ? `${e.length_of_stay} days` : null} />
              <Row k="Admitted" v={fmtDate(e.admission_date)} /><Row k={e.actual_discharge_date ? 'Discharged' : 'Expected discharge'} v={fmtDate(e.actual_discharge_date || e.expected_discharge_date)} />
              <Row k="Clinician" v={e.clinician} /><Row k="Coordinator" v={e.coordinator} />
            </dl>

            <H>Readmission risk (model estimate)</H>
            {!r ? <p className="text-ink-500">No prediction has been generated for this patient yet.</p> : (
              <>
                <div className="flex items-center gap-3"><span className="text-2xl font-bold">{pct(r.probability)}</span><RiskBadge cat={r.category} /><span className="text-ink-500">30-day readmission · model {r.model_version} · scored {fmtDateTime(r.scored_at)} · data completeness {pct(r.completeness, 0)}</span></div>
                <table className="w-full mt-2 text-[11px]"><thead><tr className="text-left text-ink-500"><th className="py-1 w-6">#</th><th>Main drivers</th><th>Value</th><th>Effect on score</th></tr></thead>
                  <tbody>{r.drivers.map((x: any) => <tr key={x.rank} className="border-t border-line"><td className="py-1">{x.rank}</td><td>{x.label}</td><td>{x.value ?? '—'}</td><td className={x.shap_value > 0 ? 'text-red-700' : 'text-emerald-700'}>{x.shap_value > 0 ? 'raises risk' : 'lowers risk'}</td></tr>)}</tbody></table>
                <p className="mt-1 text-ink-500">{r.narrative}</p>
              </>)}

            <H>Intervention plan and clinician decision</H>
            {d.interventions.length === 0 ? <p className="text-ink-500">No interventions proposed.</p> : (
              <table className="w-full text-[11px]"><thead><tr className="text-left text-ink-500"><th className="py-1">Intervention</th><th>Owner</th><th>Due</th><th>Priority</th><th>Status</th></tr></thead>
                <tbody>{d.interventions.map((i: any, k: number) => <tr key={k} className="border-t border-line align-top"><td className="py-1"><b>{i.title}</b><div className="text-ink-500">{i.reason}</div></td><td className="capitalize">{i.owner}</td><td>{fmtDate(i.due_date)}</td><td>{i.priority}</td><td className="capitalize">{i.approval_status}</td></tr>)}</tbody></table>)}
            <p className="mt-2">{!d.review ? 'No clinician review recorded.' : <><b>Clinician review:</b> <span className="capitalize">{d.review.status}</span>{d.review.clinician && <> by {d.review.clinician}</>}{d.review.decided_at && <> on {fmtDateTime(d.review.decided_at)}</>}{d.review.rejection_reason && <> — reason: {d.review.rejection_reason}</>}{d.review.notes && <> — {d.review.notes}</>}</>}</p>

            <H>Follow-up and care gaps</H>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-1">
              <Row k="Follow-up visit" v={e.followup.date ? `${fmtDate(e.followup.date)} · ${e.followup.provider || ''} (${e.followup.confirmed ? 'confirmed' : 'unconfirmed'})` : 'Not booked'} />
              <Row k="Tasks" v={`${d.tasks.completed}/${d.tasks.total} completed · ${d.tasks.overdue} overdue`} />
              <Row k="30-day window" v={d.window ? `ends ${fmtDate(d.window.window_end)} (${d.window.days_left} days left)` : 'Starts at discharge'} />
              <Row k="Observed outcome" v={e.observed_readmit_30d == null ? 'Not recorded' : e.observed_readmit_30d ? 'Readmitted within 30 days' : 'Not readmitted'} />
            </dl>
            {d.open_gaps.length > 0 && <ul className="list-disc ml-5 mt-2">{d.open_gaps.map((g: any, k: number) => <li key={k}>{g.description} <span className="text-ink-500">— {g.action} ({g.severity})</span></li>)}</ul>}

            <p className="mt-5 pt-2 border-t border-line text-[10px] text-ink-500">{d.disclaimer}</p>
          </article>)
      }}</Async>
    </div>
  )
}
