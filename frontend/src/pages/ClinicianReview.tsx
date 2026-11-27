import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { get, post } from '../api'
import { useAuth } from '../auth'
import { ExplanationCards, GapList, RiskSummary, ShapChart } from '../components/clinical'
import { Async, Badge, Card, Confirm, Empty, Field, Modal, PageHeader, RiskBadge, StatusBadge, Table, fmtDate, fmtDateTime, pct, useAction, useLoad } from '../components/ui'

export default function ClinicianReview() {
  const { id } = useParams()
  return id ? <ReviewDetail id={id} /> : <Queue />
}

function Queue() {
  const [tab, setTab] = useState(0)
  const pending = useLoad(() => get('/api/reviews/pending'), [])
  const hist = useLoad(() => get('/api/reviews/history'), [])
  return (
    <>
      <PageHeader title="Clinician Review" subtitle="Every high-risk flag and intervention plan requires a clinician decision. Nothing becomes an active task without approval." />
      <div className="flex gap-1 border-b border-line mb-4">{['Pending review', 'Decision history'].map((t, i) => <button key={t} onClick={() => setTab(i)} className={`px-4 py-2.5 text-sm font-medium border-b-2 -mb-px ${tab === i ? 'border-brand-600 text-brand-700' : 'border-transparent text-ink-500'}`}>{t}{i === 0 && pending.data ? ` (${pending.data.length})` : ''}</button>)}</div>
      {tab === 0 ? <Async state={pending}>{(r) => r.length === 0 ? <Card><Empty title="Nothing waiting for review" hint="New predictions with proposed interventions will appear here." /></Card> : (
        <Table head={['Patient', 'Risk', 'Department', 'Proposed interventions', 'Created', '']} minW={760}>{r.map((x: any) => (
          <tr key={x.id} className="hover:bg-mist"><td className="td font-medium">{x.patient_name}<div className="text-xs text-ink-500">{x.mrn}</div></td><td className="td"><RiskBadge cat={x.risk_category} /> <span className="text-xs text-ink-500">{pct(x.probability)}</span></td><td className="td">{x.department}</td><td className="td">{x.interventions.length}</td><td className="td">{fmtDateTime(x.created_at)}</td><td className="td"><Link className="btn-primary !py-1" to={`/review/${x.id}`}>Review</Link></td></tr>))}</Table>)}</Async>
        : <Async state={hist}>{(r) => r.length === 0 ? <Card><Empty title="No decisions yet" /></Card> : (
          <Table head={['Patient', 'Decision', 'Clinician', 'Decided', 'Reason / notes', '']} minW={760}>{r.map((x: any) => (
            <tr key={x.id}><td className="td font-medium">{x.patient_name}</td><td className="td"><StatusBadge s={x.status} /></td><td className="td">{x.clinician || '—'}</td><td className="td">{fmtDateTime(x.decided_at)}</td><td className="td text-xs">{x.rejection_reason || x.notes || '—'}</td><td className="td"><Link className="text-brand-600 text-sm" to={`/review/${x.id}`}>View</Link></td></tr>))}</Table>)}</Async>}
    </>
  )
}

function ReviewDetail({ id }: { id: string }) {
  const nav = useNavigate()
  const { user } = useAuth()
  const r = useLoad(() => get(`/api/reviews/${id}`), [id])
  const [dlg, setDlg] = useState<null | 'approve' | 'modify' | 'reject' | 'reassess' | 'note'>(null)
  const [notes, setNotes] = useState('')
  const [reason, setReason] = useState('')
  const [edits, setEdits] = useState<Record<number, any>>({})
  const { run, busy } = useAction()
  const close = () => { setDlg(null); setNotes(''); setReason('') }
  const canDecide = user!.role === 'clinician'

  const act = async (path: string, body: any, msg: string) => {
    const res = await run(() => post(`/api/reviews/${id}/${path}`, body), msg)
    if (res) { close(); path === 'notes' ? r.reload() : nav('/review') }
  }

  return (
    <Async state={r}>{(d) => {
      const pending = d.status === 'pending'
      const pendingIv = d.interventions.filter((i: any) => i.approval_status === 'pending')
      return (
        <>
          <Link to="/review" className="inline-flex items-center gap-1 text-sm text-brand-600 mb-2"><ArrowLeft size={14} /> Review queue</Link>
          <PageHeader title={`Review: ${d.patient_name}`} subtitle={<span className="flex gap-2 items-center flex-wrap">{d.mrn} · {d.department} <StatusBadge s={d.status} /><Link className="text-brand-600" to={`/patients/${d.patient_id}`}>Open patient profile</Link></span>}
            actions={pending && canDecide ? <>
              <button className="btn-secondary" onClick={() => setDlg('note')}>Add note</button>
              <button className="btn-secondary" onClick={() => setDlg('reassess')}>Request reassessment</button>
              <button className="btn-danger" onClick={() => setDlg('reject')}>Reject</button>
              <button className="btn-secondary" onClick={() => { setEdits({}); setDlg('modify') }} disabled={!pendingIv.length}>Modify</button>
              <button className="btn-teal" onClick={() => setDlg('approve')} disabled={!pendingIv.length && !!d.interventions.length}>Approve plan</button></> : undefined} />
          {!pending && <div className="card p-4 mb-5 text-sm bg-mist"><b>Decision:</b> <StatusBadge s={d.status} /> by {d.clinician || '—'} on {fmtDateTime(d.decided_at)}{d.rejection_reason && <div className="mt-1"><b>Reason:</b> {d.rejection_reason}</div>}{d.notes && <div className="mt-1"><b>Notes:</b> {d.notes}</div>}</div>}
          {pending && !canDecide && <div className="card p-3 mb-5 text-sm text-amber-800 bg-amber-50 border-amber-200">Only clinicians can approve, modify or reject. You are viewing this review read-only.</div>}
          <div className="grid lg:grid-cols-2 gap-5">
            <Card title="Model prediction">{d.prediction ? <><RiskSummary p={d.prediction} /><div className="mt-3 rounded-lg bg-mist border border-line p-3 text-sm">{d.prediction.narrative}</div></> : <Empty title="No prediction linked" />}</Card>
            <Card title="Explanation (SHAP)">{d.prediction && <><ShapChart items={d.prediction.explanations} /><p className="text-[11px] text-ink-400 mt-1">{d.prediction.explanation_note}</p></>}</Card>
          </div>
          <Card title="Recommended interventions" className="mt-5">
            {d.interventions.length === 0 ? <Empty title="No interventions proposed" hint="The rules engine found no matching rules." /> : (
              <Table head={['Intervention', 'Reason / rule', 'Driver', 'Owner', 'Due', 'Priority', 'Status']} minW={900}>{d.interventions.map((i: any) => (
                <tr key={i.id}><td className="td font-medium">{i.title}</td><td className="td text-xs max-w-[300px]">{i.reason}<div className="text-ink-400 mt-1">{i.protocol_ref}</div></td><td className="td text-xs">{i.risk_driver}</td><td className="td text-xs capitalize">{i.suggested_owner}</td><td className="td">{fmtDate(i.due_date)}</td><td className="td"><Badge tone={i.priority === 'high' ? 'red' : i.priority === 'medium' ? 'amber' : 'grey'}>{i.priority}</Badge></td><td className="td"><StatusBadge s={i.approval_status} /></td></tr>))}</Table>)}
          </Card>
          <div className="grid lg:grid-cols-2 gap-5 mt-5">
            <Card title="Care gaps for this encounter"><GapList gaps={d.care_gaps} onChanged={r.reload} /></Card>
            <Card title="Clinical notes & approval history">
              {d.clinical_notes ? <pre className="text-xs whitespace-pre-wrap bg-mist rounded-lg p-3 border border-line mb-3 font-sans">{d.clinical_notes}</pre> : <p className="text-sm text-ink-500 mb-3">No clinical notes yet.</p>}
              <ul className="text-sm divide-y divide-line">{d.history.map((h: any) => <li key={h.id} className="py-2 flex items-center justify-between gap-2"><span><StatusBadge s={h.status} /> <span className="text-xs text-ink-500">{h.clinician || 'awaiting'} · {fmtDateTime(h.decided_at)}</span></span><Link to={`/review/${h.id}`} className="text-xs text-brand-600">view</Link></li>)}</ul>
            </Card>
          </div>
          {d.original_recommendation && <Card title="Original vs modified recommendation" className="mt-5"><div className="grid md:grid-cols-2 gap-4 text-xs"><div><div className="font-medium mb-1">Original</div><pre className="bg-mist p-3 rounded-lg overflow-x-auto">{JSON.stringify(d.original_recommendation, null, 2)}</pre></div><div><div className="font-medium mb-1">Modified</div><pre className="bg-mist p-3 rounded-lg overflow-x-auto">{d.modified_recommendation ? JSON.stringify(d.modified_recommendation, null, 2) : '— none —'}</pre></div></div></Card>}

          <Confirm open={dlg === 'approve'} title="Approve care plan" busy={busy} confirmLabel="Approve & create tasks" onCancel={close}
            onConfirm={() => act('approve', { notes: notes || null }, 'Plan approved — coordination tasks created')}
            message={`Approve ${pendingIv.length} intervention(s)? Each becomes an active coordination task for the care team. This decision is audited.`}>
            <div className="mt-3"><Field label="Clinical notes (optional)"><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></div></Confirm>
          <Confirm open={dlg === 'reject'} title="Reject care plan" danger busy={busy} confirmLabel="Reject plan" onCancel={close}
            onConfirm={() => reason.trim().length >= 5 && act('reject', { reason, notes: notes || null }, 'Plan rejected — no tasks created')}
            message="Rejected interventions are cancelled and will not create any tasks. A reason is required.">
            <div className="mt-3 space-y-3"><Field label="Reason for rejection *"><textarea className="input" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />{reason.trim().length < 5 && <p className="text-[11px] text-amber-700 mt-1">Enter at least 5 characters.</p>}</Field>
              <Field label="Notes"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></div></Confirm>
          <Confirm open={dlg === 'reassess'} title="Request risk reassessment" busy={busy} confirmLabel="Re-score patient" onCancel={close}
            onConfirm={() => act('reassess', { notes: notes || null }, 'Reassessment run — new plan awaiting review')}
            message="Closes this review, re-scores the patient from current stored data and creates a new review for the updated plan.">
            <div className="mt-3"><Field label="Notes"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></div></Confirm>
          <Modal open={dlg === 'note'} onClose={close} title="Add clinical note" footer={<><button className="btn-secondary" onClick={close}>Cancel</button><button className="btn-primary" disabled={busy || notes.trim().length < 2} onClick={() => act('notes', { note: notes }, 'Note added')}>Save note</button></>}>
            <Field label="Note"><textarea className="input" rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></Modal>
          <Modal open={dlg === 'modify'} onClose={close} wide title="Modify care plan"
            footer={<><button className="btn-secondary" onClick={close}>Cancel</button><button className="btn-primary" disabled={busy} onClick={() => {
              const changes = Object.entries(edits).map(([k, v]: any) => ({ intervention_id: +k, ...v })).filter((c) => Object.keys(c).length > 1)
              if (!changes.length) return
              act('modify', { changes, notes: notes || null }, 'Plan modified and approved — tasks created')
            }}>Save & approve modified plan</button></>}>
            <p className="text-xs text-ink-500 mb-3">Edit due date or priority, or remove an intervention. Untouched items are approved as proposed. Original and modified versions are both recorded.</p>
            <div className="space-y-3">{pendingIv.map((i: any) => { const e = edits[i.id] || {}; const set = (k: string, v: any) => setEdits({ ...edits, [i.id]: { ...e, [k]: v } })
              return <div key={i.id} className={`rounded-lg border p-3 ${e.remove ? 'border-red-200 bg-red-50' : 'border-line'}`}>
                <div className="flex items-center justify-between gap-2 mb-2"><span className="text-sm font-medium">{i.title}</span><label className="text-xs flex items-center gap-1"><input type="checkbox" checked={!!e.remove} onChange={(ev) => set('remove', ev.target.checked)} /> Remove</label></div>
                <div className="grid grid-cols-2 gap-3"><Field label="Due date"><input type="date" className="input" disabled={e.remove} defaultValue={i.due_date} onChange={(ev) => set('due_date', ev.target.value)} /></Field>
                  <Field label="Priority"><select className="input" disabled={e.remove} defaultValue={i.priority} onChange={(ev) => set('priority', ev.target.value)}>{['low', 'medium', 'high'].map((p) => <option key={p}>{p}</option>)}</select></Field></div></div> })}</div>
            <div className="mt-3"><Field label="Notes"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field></div>
          </Modal>
        </>)
    }}</Async>
  )
}
