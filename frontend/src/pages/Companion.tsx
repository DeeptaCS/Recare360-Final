import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Download, Languages, ShieldCheck, Sparkles } from 'lucide-react'
import { download, errMsg, get, post } from '../api'
import { useAuth } from '../auth'
import { HeartMark } from '../components/Logo'
import { Badge, Card, Confirm, Empty, ErrorState, PageHeader, Spinner, StatusBadge, useAction, useLoad, useToast } from '../components/ui'

const LANGS = ['English', 'Tamil', 'Hindi', 'Telugu']

export default function Companion() {
  const { user } = useAuth()
  const loc = useLocation() as any
  const { toast } = useToast()
  const pts = useLoad(() => get('/api/patients', { size: 100 }), [])
  const [pid, setPid] = useState<string>(loc.state?.patientId ? String(loc.state.patientId) : '')
  const [lang, setLang] = useState('English')
  const [doc, setDoc] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  const { run, busy } = useAction()
  const canGenerate = user!.role !== 'coordinator'

  const load = async (l = lang) => {
    if (!pid) return
    setLoading(true); setError('')
    try { setDoc(await get(`/api/discharge/${pid}`, { language: l })) }
    catch (e: any) { if (e?.response?.status === 404) setDoc(null); else setError(errMsg(e)) }
    finally { setLoading(false) }
  }
  useEffect(() => { setDoc(null); setLang('English'); load('English') }, [pid])  // eslint-disable-line

  const generate = async () => { const r = await run(() => post(`/api/discharge/${pid}/generate`), 'Draft summary generated'); if (r) { setLang('English'); load('English') } }
  const translate = async (l: string) => { const r = await run(() => post(`/api/discharge/${pid}/translate`, { language: l }), `${l} version prepared`); if (r) { setLang(l); load(l) } }
  const approve = async () => { const r = await run(() => post(`/api/discharge/${pid}/approve`), 'Discharge instructions approved by clinician'); setConfirm(false); if (r) load() }
  const pdf = () => run(() => download(`/api/discharge/${pid}/pdf`, { language: lang }, `care-passport-${lang}.pdf`), 'PDF downloaded')

  return (
    <>
      <PageHeader title="Patient Companion — Digital Care Passport" subtitle="Patient-facing discharge instructions built from stored, clinician-approved records. Medicines, doses and appointments are never invented; anything missing is marked “to be confirmed”." />
      <div className="card p-4 mb-5 flex flex-wrap gap-3 items-end">
        <div className="w-full sm:w-80"><label className="label" htmlFor="pt">Patient</label>
          <select id="pt" className="input" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Select a patient…</option>{(pts.data?.items || []).map((r: any) => <option key={r.patient.id} value={r.patient.id}>{r.patient.full_name} ({r.patient.preferred_language})</option>)}</select></div>
        {pid && canGenerate && <button className="btn-secondary" disabled={busy} onClick={generate}><Sparkles size={15} /> {doc ? 'Regenerate draft' : 'Generate discharge summary'}</button>}
      </div>
      {!pid ? <Card><Empty title="Select a patient" hint="Choose a patient to view or generate their care passport." /></Card>
        : loading ? <Spinner /> : error ? <ErrorState message={error} onRetry={() => load()} />
        : !doc ? <Card><Empty title="No discharge summary yet" hint={canGenerate ? 'Generate a draft from the stored encounter data.' : 'A clinician needs to generate this.'} action={canGenerate ? <button className="btn-primary" onClick={generate} disabled={busy}>Generate discharge summary</button> : undefined} /></Card>
        : (
          <div className="grid lg:grid-cols-3 gap-5">
            <div className="lg:col-span-2 space-y-4">
              <div className="flex gap-1 flex-wrap">{LANGS.map((l) => {
                const has = doc.translations?.includes(l)
                return <button key={l} onClick={() => has ? (setLang(l), load(l)) : canGenerate ? translate(l) : undefined} disabled={!has && !canGenerate} className={`btn !py-1.5 border ${lang === l ? 'bg-brand-600 text-white border-brand-600' : 'bg-white text-ink-700 border-line'}`}>{l}{!has && ' (prepare)'}</button> })}</div>
              {doc.available === false ? <Card><Empty title={`No ${lang} version yet`} action={canGenerate ? <button className="btn-primary" onClick={() => translate(lang)} disabled={busy}><Languages size={15} /> Prepare {lang}</button> : undefined} /></Card> : (
                <div className="card overflow-hidden">
                  <div className="bg-teal-600 text-white px-5 py-3 flex items-center gap-3"><HeartMark size={28} /><div className="font-semibold">ReCare 360 · {doc.sections[0] && ''}Care Passport</div></div>
                  {doc.status !== 'clinician_approved' && <div className="bg-amber-50 text-amber-800 text-sm px-5 py-2 border-b border-amber-200">DRAFT — pending clinician approval. Medicine details are hidden until confirmed.</div>}
                  <div className="p-5 space-y-5">{doc.sections.map((s: any) => (
                    <section key={s.key}><h3 className="text-sm font-semibold text-teal-700 mb-1.5">{s.heading}</h3>{s.lines.map((l: string, i: number) => <p key={i} className="text-sm leading-relaxed">{l}</p>)}</section>))}
                  </div>
                </div>)}
            </div>
            <div className="space-y-4">
              <Card title="Document status">
                <dl className="text-sm space-y-2"><div className="flex justify-between"><dt className="text-ink-500">Approval</dt><dd><StatusBadge s={doc.status} /></dd></div>
                  <div className="flex justify-between gap-2"><dt className="text-ink-500">Generated by</dt><dd className="text-right"><Badge tone={doc.generator?.startsWith('llm') ? 'blue' : 'grey'}>{doc.generator}</Badge></dd></div>
                  <div className="flex justify-between"><dt className="text-ink-500">LLM provider</dt><dd>{doc.llm?.configured ? `${doc.llm.provider} / ${doc.llm.model}` : 'not configured'}</dd></div></dl>
                {doc.generator?.startsWith('template') && <p className="text-[11px] text-ink-500 mt-3">This is a fixed template populated from database records — it is not AI-generated. Set LLM_PROVIDER and a key in .env to add validated AI plain-language prose.</p>}
                {doc.warnings?.map((w: string) => <p key={w} className="text-[11px] text-amber-700 mt-2">{w}</p>)}
                {doc.validation?.checks && <ul className="text-[11px] text-ink-500 mt-3 list-disc ml-4">{doc.validation.checks.map((c: string) => <li key={c}>{c}</li>)}</ul>}
              </Card>
              <Card title="Needs confirmation" actions={doc.needs_confirmation?.length ? <Badge tone="amber">{doc.needs_confirmation.length}</Badge> : <Badge tone="green">complete</Badge>}>
                {doc.needs_confirmation?.length ? <ul className="text-sm list-disc ml-4 space-y-1">{doc.needs_confirmation.map((m: string) => <li key={m}>{m}</li>)}</ul> : <p className="text-sm text-ink-500">All source fields are present.</p>}
              </Card>
              <Card title="Actions">
                <div className="flex flex-col gap-2">
                  {user!.role === 'clinician' && doc.status !== 'clinician_approved' && <button className="btn-teal" onClick={() => setConfirm(true)}><ShieldCheck size={15} /> Clinician approve</button>}
                  <button className="btn-primary" disabled={busy || doc.available === false} onClick={pdf}><Download size={15} /> Download PDF ({lang})</button>
                </div>
                <p className="text-[11px] text-ink-400 mt-3">Translations use fixed, reviewed phrase templates for headings and standard messages; names, doses and dates are copied unchanged from the approved record. Have a qualified translator verify before patient hand-out.</p>
              </Card>
            </div>
          </div>)}
      <Confirm open={confirm} title="Approve discharge instructions" busy={busy} confirmLabel="I confirm" onCancel={() => setConfirm(false)} onConfirm={approve}
        message="By approving, you confirm the diagnosis, medication list (names, doses, frequencies) and follow-up details shown are correct. Medications on this encounter become clinician-approved." />
    </>
  )
}
