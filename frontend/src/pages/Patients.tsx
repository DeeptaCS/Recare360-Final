import { useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { FileUp, Play, Plus } from 'lucide-react'
import { get, post, api, errMsg } from '../api'
import { useAuth } from '../auth'
import { Async, Badge, Card, Confirm, Empty, Field, Modal, PageHeader, Pager, RiskBadge, SyntheticBadge, Table, fmtDate, pct, useAction, useLoad, useToast } from '../components/ui'

export default function Patients() {
  const { user } = useAuth()
  const [sp, setSp] = useSearchParams()
  const [search, setSearch] = useState(sp.get('search') || '')
  const [dept, setDept] = useState('')
  const [risk, setRisk] = useState('')
  const [hist, setHist] = useState(false)
  const [syn, setSyn] = useState(false)
  const [page, setPage] = useState(1)
  const [showImport, setShowImport] = useState(false)
  const [showAdd, setShowAdd] = useState(false)
  const depts = useLoad(() => get('/api/departments'), [])
  const q = sp.get('search') || ''
  const list = useLoad(() => get('/api/patients', { search: q || undefined, department_id: dept || undefined, risk: risk || undefined, include_historical: hist, synthetic_only: syn, page_no: page, size: 20 }), [q, dept, risk, hist, syn, page])
  const { run, busy } = useAction()
  const canWrite = user!.role !== 'coordinator'

  const { toast } = useToast()
  const scoreAll = async () => {
    const r = await run(() => post('/api/predictions/batch/unscored'))
    if (r) { toast('success', r.scored ? `Scored ${r.scored} patient(s) with the trained model` : 'All current patients already have a prediction'); list.reload() }
  }

  return (
    <>
      <PageHeader title="Patients" subtitle="Patient registry. Historical UCI encounters are hidden by default; synthetic demonstration records are labelled."
        actions={<>
          {canWrite && <button className="btn-secondary" disabled={busy} onClick={scoreAll}><Play size={15} /> {busy ? 'Scoring…' : 'Score unscored'}</button>}
          {user!.role === 'admin' && <button className="btn-secondary" onClick={() => setShowImport(true)}><FileUp size={15} /> Import CSV</button>}
          {canWrite && <button className="btn-primary" onClick={() => setShowAdd(true)}><Plus size={15} /> Add patient</button>}
        </>} />
      <div className="card p-4 grid sm:grid-cols-2 lg:grid-cols-5 gap-3 mb-4">
        <form className="lg:col-span-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setSp(search ? { search } : {}) }}>
          <Field label="Search"><input className="input" placeholder="Name, MRN, encounter" value={search} onChange={(e) => setSearch(e.target.value)} /></Field>
        </form>
        <Field label="Department"><select className="input" value={dept} onChange={(e) => { setDept(e.target.value); setPage(1) }}><option value="">All</option>{(depts.data || []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
        <Field label="Risk"><select className="input" value={risk} onChange={(e) => { setRisk(e.target.value); setPage(1) }}><option value="">All</option>{['critical', 'high', 'medium', 'low'].map((r) => <option key={r}>{r}</option>)}</select></Field>
        <div className="flex flex-col justify-end gap-1.5 text-sm">
          <label className="flex items-center gap-2"><input type="checkbox" checked={syn} onChange={(e) => { setSyn(e.target.checked); setPage(1) }} /> Synthetic only</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={hist} onChange={(e) => { setHist(e.target.checked); setPage(1) }} /> Include UCI historical</label>
        </div>
      </div>
      <Async state={list}>{(d) => d.items.length === 0 ? <Card><Empty title="No patients match" hint="Adjust the filters, import a CSV, or add a patient." /></Card> : (
        <>
          <Table head={['Patient', 'Encounter', 'Department', 'Age', 'Discharge', 'Risk', 'Open gaps']} minW={760}>
            {d.items.map((r: any) => (
              <tr key={r.encounter.id} className="hover:bg-mist">
                <td className="td"><Link to={`/patients/${r.patient.id}`} className="font-medium text-brand-700 hover:underline">{r.patient.full_name}</Link><div className="text-xs text-ink-500 flex gap-1.5 items-center">{r.patient.mrn} {r.patient.is_synthetic && <SyntheticBadge />}{r.encounter.is_historical && <Badge tone="grey">historical UCI</Badge>}</div></td>
                <td className="td text-ink-500">{r.encounter.encounter_code}</td>
                <td className="td">{r.encounter.department || '—'}</td>
                <td className="td">{r.patient.age ?? '—'}</td>
                <td className="td">{fmtDate(r.encounter.actual_discharge_date || r.encounter.expected_discharge_date)}</td>
                <td className="td">{r.prediction ? <div className="flex items-center gap-2"><RiskBadge cat={r.prediction.risk_category} /><span className="text-xs text-ink-500">{pct(r.prediction.probability)}</span></div> : <RiskBadge />}</td>
                <td className="td">{r.encounter.is_historical ? '—' : r.open_gaps}</td>
              </tr>))}
          </Table>
          <Pager page={d.page} size={d.size} total={d.total} onPage={setPage} />
        </>)}</Async>
      <ImportWizard open={showImport} onClose={() => setShowImport(false)} onDone={() => { list.reload() }} />
      <AddPatient open={showAdd} onClose={() => setShowAdd(false)} depts={depts.data || []} onDone={() => list.reload()} />
    </>
  )
}

function ImportWizard({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [prev, setPrev] = useState<any>(null)
  const [res, setRes] = useState<any>(null)
  const [synthetic, setSynthetic] = useState(true)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const { toast } = useToast()
  const ref = useRef<HTMLInputElement>(null)
  const reset = () => { setFile(null); setPrev(null); setRes(null); setErr(''); setConfirm(false); if (ref.current) ref.current.value = '' }
  const send = async (commit: boolean) => {
    setBusy(true); setErr('')
    try {
      const fd = new FormData(); fd.append('file', file!); fd.append('commit', String(commit)); fd.append('synthetic', String(synthetic))
      const r = (await api.post('/api/patients/import', fd)).data
      if (commit) { setRes(r); toast('success', `Imported ${r.imported} encounter(s)`); onDone() } else setPrev(r)
    } catch (e) { setErr(errMsg(e)) } finally { setBusy(false); setConfirm(false) }
  }
  return (
    <Modal open={open} onClose={() => { onClose(); reset() }} title="Import patient CSV" wide
      footer={<>
        <button className="btn-secondary" onClick={() => { onClose(); reset() }}>{res ? 'Close' : 'Cancel'}</button>
        {!res && <button className="btn-secondary" disabled={!file || busy} onClick={() => send(false)}>{busy && !prev ? 'Validating…' : 'Validate & preview'}</button>}
        {!res && prev && <button className="btn-primary" disabled={busy || prev.summary.valid === 0} onClick={() => setConfirm(true)}>Import {prev.summary.valid} valid row(s)</button>}
      </>}>
      <div className="space-y-4">
        <p className="text-sm text-ink-700">Required columns: <code className="text-xs">mrn, encounter_code, full_name, age, department, admission_date, length_of_stay, primary_diagnosis_code</code>. Invalid rows are never imported silently — each is reported below. A sample file is at <code className="text-xs">backend/data/sample_patients.csv</code>.</p>
        <input ref={ref} type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={(e) => { setFile(e.target.files?.[0] || null); setPrev(null); setRes(null) }} className="block text-sm" />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} /> Mark these records as synthetic demonstration data</label>
        {err && <div role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{err}</div>}
        {(prev || res) && (() => { const r = res || prev; return (
          <div>
            <div className="flex gap-2 mb-2 flex-wrap"><Badge tone="green">{r.summary.valid} valid</Badge><Badge tone="red">{r.summary.invalid} invalid</Badge><Badge tone="amber">{r.summary.duplicate} duplicate</Badge>{res && <Badge tone="blue">{res.imported} imported</Badge>}</div>
            {r.unknown_columns?.length > 0 && <p className="text-xs text-amber-700 mb-2">Ignored unknown columns: {r.unknown_columns.join(', ')}</p>}
            <Table head={['Row', 'Status', 'Record', 'Issues']} minW={560}>
              {r.rows.map((x: any) => (
                <tr key={x.row}><td className="td">{x.row}</td><td className="td"><Badge tone={x.status === 'valid' ? 'green' : x.status === 'duplicate' ? 'amber' : 'red'}>{x.status}</Badge></td>
                  <td className="td text-xs">{x.preview.full_name || '—'}<div className="text-ink-400">{x.preview.encounter_code}</div></td>
                  <td className="td text-xs">{[...x.errors, ...x.warnings].map((m: string, i: number) => <div key={i} className={x.errors.includes(m) ? 'text-red-700' : 'text-amber-700'}>{m}</div>)}</td></tr>))}
            </Table>
          </div>) })()}
      </div>
      <Confirm open={confirm} title="Confirm import" message={`Import ${prev?.summary.valid} validated row(s) into the database? Invalid and duplicate rows will be skipped.`} confirmLabel="Import" busy={busy} onConfirm={() => send(true)} onCancel={() => setConfirm(false)} />
    </Modal>
  )
}

function AddPatient({ open, onClose, depts, onDone }: { open: boolean; onClose: () => void; depts: any[]; onDone: () => void }) {
  const nav = useNavigate()
  const { run, busy } = useAction()
  const blank = { mrn: '', full_name: '', age: '', gender: 'Female', preferred_language: 'English', encounter_code: '', department_id: '', admission_date: '', expected_discharge_date: '', length_of_stay: '', primary_diagnosis_code: '', primary_diagnosis_text: '', number_inpatient: '', num_medications: '', number_diagnoses: '', is_synthetic: true }
  const [f, setF] = useState<any>(blank)
  const [errs, setErrs] = useState<Record<string, string>>({})
  const set = (k: string, v: any) => setF({ ...f, [k]: v })
  const submit = async () => {
    const e: Record<string, string> = {}
    ;['mrn', 'full_name', 'encounter_code', 'department_id', 'admission_date', 'primary_diagnosis_code'].forEach((k) => { if (!f[k]) e[k] = 'Required' })
    if (f.age === '' || +f.age < 0 || +f.age > 120) e.age = 'Age 0-120'
    if (f.length_of_stay === '' || +f.length_of_stay < 0) e.length_of_stay = 'Required (≥ 0)'
    setErrs(e)
    if (Object.keys(e).length) return
    const body: any = { ...f, age: +f.age, department_id: +f.department_id, length_of_stay: +f.length_of_stay }
    ;['number_inpatient', 'num_medications', 'number_diagnoses'].forEach((k) => { body[k] = f[k] === '' ? null : +f[k] })
    if (!body.expected_discharge_date) delete body.expected_discharge_date
    const r = await run(() => post('/api/patients', body), 'Patient created')
    if (r) { onClose(); setF(blank); onDone(); nav(`/patients/${r.patient.id}`) }
  }
  const inp = (k: string, label: string, type = 'text') => <Field label={label}><input type={type} className={`input ${errs[k] ? '!border-red-400' : ''}`} value={f[k]} onChange={(e) => set(k, e.target.value)} />{errs[k] && <p className="text-[11px] text-red-600 mt-1">{errs[k]}</p>}</Field>
  return (
    <Modal open={open} onClose={onClose} title="Add patient & encounter" wide footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={busy} onClick={submit}>{busy ? 'Saving…' : 'Create'}</button></>}>
      <div className="grid sm:grid-cols-2 gap-3">
        {inp('mrn', 'MRN *')}{inp('full_name', 'Full name *')}{inp('age', 'Age *', 'number')}
        <Field label="Gender"><select className="input" value={f.gender} onChange={(e) => set('gender', e.target.value)}>{['Female', 'Male', 'Other', 'Unknown'].map((g) => <option key={g}>{g}</option>)}</select></Field>
        <Field label="Preferred language"><select className="input" value={f.preferred_language} onChange={(e) => set('preferred_language', e.target.value)}>{['English', 'Tamil', 'Hindi', 'Telugu'].map((g) => <option key={g}>{g}</option>)}</select></Field>
        {inp('encounter_code', 'Encounter ID *')}
        <Field label="Department *"><select className={`input ${errs.department_id ? '!border-red-400' : ''}`} value={f.department_id} onChange={(e) => set('department_id', e.target.value)}><option value="">Select…</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
        {inp('admission_date', 'Admission date *', 'date')}{inp('expected_discharge_date', 'Expected discharge', 'date')}{inp('length_of_stay', 'Length of stay (days) *', 'number')}
        {inp('primary_diagnosis_code', 'Primary diagnosis ICD-9 code *')}{inp('primary_diagnosis_text', 'Primary diagnosis description')}
        {inp('number_inpatient', 'Prior inpatient admissions', 'number')}{inp('num_medications', 'Number of medications', 'number')}{inp('number_diagnoses', 'Number of diagnoses', 'number')}
        <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={f.is_synthetic} onChange={(e) => set('is_synthetic', e.target.checked)} /> Synthetic demonstration record</label>
      </div>
      <p className="text-xs text-ink-500 mt-3">More fields (medications, barriers, labs) can be added from the patient profile.</p>
    </Modal>
  )
}
