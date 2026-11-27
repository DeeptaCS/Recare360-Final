import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend, ReferenceLine, ScatterChart, Scatter } from 'recharts'
import { get, put } from '../api'
import { useAuth } from '../auth'
import { ExplanationCards, RiskSummary, ShapChart } from '../components/clinical'
import { Async, Badge, Card, Empty, Field, PageHeader, Table, pct, useAction, useLoad } from '../components/ui'

export default function RiskIntelligence() {
  const { user } = useAuth()
  const info = useLoad(() => get('/api/predictions/model/info'), [])
  const wl = useLoad(() => get('/api/worklist', { size: 100 }), [])
  const [sel, setSel] = useState('')
  const expl = useLoad(() => (sel ? get(`/api/predictions/${sel}/explanations`) : Promise.resolve(null)), [sel])
  const [thr, setThr] = useState<any>(null)
  const { run, busy } = useAction()

  return (
    <>
      <PageHeader title="Risk Intelligence" subtitle="Model transparency: how the readmission model was trained, how it performs on held-out patients, and why an individual patient is flagged." />
      <Async state={info}>{(m) => {
        const t = m.selected_test_metrics
        const cm = t.confusion_matrix
        const th = thr || { medium: m.thresholds.medium, high: m.thresholds.high, critical: m.thresholds.critical }
        return (
          <div className="space-y-5">
            <div className="grid lg:grid-cols-3 gap-5">
              <Card title="Selected model" className="lg:col-span-1">
                <dl className="text-sm space-y-2">
                  <div><dt className="text-xs text-ink-500">Algorithm</dt><dd className="font-semibold capitalize">{m.algorithm.replace('_', ' ')}</dd></div>
                  <div><dt className="text-xs text-ink-500">Version</dt><dd className="font-medium break-all">{m.model_version}</dd></div>
                  <div><dt className="text-xs text-ink-500">Dataset</dt><dd>{m.dataset}</dd></div>
                  <div><dt className="text-xs text-ink-500">Cohort</dt><dd>{m.cohort_rows.toLocaleString()} encounters · {m.unique_patients.toLocaleString()} patients · {pct(m.positive_rate)} positive (&lt;30d)</dd></div>
                  <div><dt className="text-xs text-ink-500">Split</dt><dd>{m.split.method}: {m.split.train_rows.toLocaleString()} / {m.split.validation_rows.toLocaleString()} / {m.split.test_rows.toLocaleString()} (train/val/test)</dd></div>
                  <div><dt className="text-xs text-ink-500">Selected by</dt><dd>{m.selection_metric} — not assumed</dd></div>
                </dl>
              </Card>
              <Card title="Held-out test performance (calibrated)" className="lg:col-span-2">
                <div className="grid grid-cols-3 sm:grid-cols-6 gap-3 text-center">
                  {[['ROC-AUC', t.roc_auc], ['PR-AUC', t.pr_auc], ['Precision', t.precision], ['Recall', t.recall], ['F1', t.f1], ['Brier', t.brier]].map(([k, v]: any) => <div key={k} className="rounded-lg bg-mist p-3"><div className="text-lg font-bold text-brand-700">{v.toFixed(3)}</div><div className="text-[11px] text-ink-500">{k}</div></div>)}
                </div>
                <div className="grid sm:grid-cols-2 gap-5 mt-4">
                  <div><div className="text-xs font-medium text-ink-500 mb-1">Confusion matrix @ threshold {pct(t.threshold)}</div>
                    <div className="grid grid-cols-2 gap-1 text-center text-sm">
                      <div className="rounded bg-emerald-50 p-2"><div className="font-bold">{cm.tn.toLocaleString()}</div><div className="text-[10px] text-ink-500">true negative</div></div>
                      <div className="rounded bg-amber-50 p-2"><div className="font-bold">{cm.fp.toLocaleString()}</div><div className="text-[10px] text-ink-500">false positive</div></div>
                      <div className="rounded bg-red-50 p-2"><div className="font-bold">{cm.fn.toLocaleString()}</div><div className="text-[10px] text-ink-500">false negative</div></div>
                      <div className="rounded bg-emerald-50 p-2"><div className="font-bold">{cm.tp.toLocaleString()}</div><div className="text-[10px] text-ink-500">true positive</div></div></div></div>
                  <div><div className="text-xs font-medium text-ink-500 mb-1">Calibration (observed vs predicted)</div>
                    <ResponsiveContainer width="100%" height={150}><LineChart data={t.calibration.map((c: any) => ({ predicted: +(c.mean_predicted * 100).toFixed(1), observed: +(c.observed_rate * 100).toFixed(1) }))}><CartesianGrid stroke="#E5EAF0" /><XAxis dataKey="predicted" unit="%" tick={{ fontSize: 10 }} /><YAxis unit="%" tick={{ fontSize: 10 }} /><Tooltip /><Line dataKey="observed" stroke="#1F66CC" dot /></LineChart></ResponsiveContainer></div>
                </div>
              </Card>
            </div>
            <Card title="Model comparison (validation selection, test evaluation)">
              <Table head={['Model', 'Val PR-AUC', 'Val ROC-AUC', 'Test PR-AUC', 'Test ROC-AUC', 'Test recall', 'Test precision', 'Test F1']} minW={760}>
                {Object.entries(m.candidates).map(([k, v]: any) => (
                  <tr key={k}><td className="td font-medium capitalize">{k.replace('_', ' ')} {k === m.algorithm && <Badge tone="green">selected</Badge>}</td><td className="td">{v.validation_pr_auc.toFixed(3)}</td><td className="td">{v.validation_roc_auc.toFixed(3)}</td><td className="td">{v.test.pr_auc.toFixed(3)}</td><td className="td">{v.test.roc_auc.toFixed(3)}</td><td className="td">{v.test.recall.toFixed(3)}</td><td className="td">{v.test.precision.toFixed(3)}</td><td className="td">{v.test.f1.toFixed(3)}</td></tr>))}
              </Table>
              <div className="grid md:grid-cols-2 gap-5 mt-4 text-sm">
                <div><div className="font-medium mb-1">Prediction-time features ({m.features.length})</div><p className="text-xs text-ink-500">{m.features.join(', ')}</p>
                  <div className="font-medium mt-3 mb-1">Excluded to prevent leakage</div><ul className="text-xs text-ink-500 list-disc ml-4">{m.excluded_for_leakage.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
                <div><div className="font-medium mb-1">Limitations</div><ul className="text-xs text-ink-500 list-disc ml-4 space-y-1">{m.limitations.map((x: string) => <li key={x}>{x}</li>)}</ul></div>
              </div>
            </Card>
            <Card title="Risk thresholds" actions={<Badge tone="amber">not clinically validated</Badge>}>
              <p className="text-xs text-ink-500 mb-3">Source: {m.thresholds.source}</p>
              <div className="grid grid-cols-3 gap-3 max-w-xl">
                {['medium', 'high', 'critical'].map((k) => <Field key={k} label={`${k} ≥ (probability)`}><input type="number" step="0.005" min="0" max="1" className="input" disabled={user!.role !== 'admin'} value={th[k]} onChange={(e) => setThr({ ...th, [k]: +e.target.value })} /></Field>)}
              </div>
              {user!.role === 'admin' ? <button className="btn-primary mt-3" disabled={busy || !thr} onClick={async () => { const r = await run(() => put('/api/settings/thresholds', th), 'Thresholds saved (applies to new predictions)'); if (r) { setThr(null); info.reload() } }}>Save thresholds</button> : <p className="text-xs text-ink-400 mt-2">Only administrators can change thresholds.</p>}
            </Card>
          </div>)
      }}</Async>
      {user!.role !== 'coordinator' && <Quality />}
      <Card title="Explain a patient" className="mt-5" actions={<select className="input !w-64" value={sel} onChange={(e) => setSel(e.target.value)} aria-label="Select patient"><option value="">Select a scored patient…</option>{(wl.data?.items || []).map((i: any) => <option key={i.patient_id} value={i.patient_id}>{i.patient_name} — {i.risk_category}</option>)}</select>}>
        {!sel ? <Empty title="Choose a patient" hint="See the SHAP explanation behind an individual prediction." /> : <Async state={expl}>{(e) => e && (
          <div className="space-y-4"><RiskSummary p={e} /><div className="rounded-lg bg-mist border border-line p-3 text-sm">{e.narrative}</div>
            <div className="grid lg:grid-cols-2 gap-5"><ShapChart items={e.explanations} /><ExplanationCards items={e.explanations} /></div>
            <Link to={`/patients/${sel}`} className="text-sm text-brand-600">Open patient profile →</Link></div>)}</Async>}
      </Card>
    </>
  )
}

function Quality() {
  const q = useLoad(() => get('/api/analytics/model-quality'), [])
  return (
    <Card className="mt-5" title="Calibration & subgroup performance (back-test)" actions={<Badge tone="teal">real observed outcomes · UCI held-out</Badge>}>
      <Async state={q}>{(d) => !d.available ? <Empty title="Back-test data not loaded" hint={d.reason} /> : (
        <div className="space-y-5">
          <div className="grid lg:grid-cols-2 gap-5">
            <div>
              <div className="text-xs font-medium text-ink-500 mb-1">Does “20% risk” mean about 20%? Predicted vs observed, {d.n.toLocaleString()} encounters in 8 equal groups</div>
              <ResponsiveContainer width="100%" height={260}>
                <ScatterChart margin={{ left: 0, right: 10, top: 10 }}><CartesianGrid stroke="#E5EAF0" /><XAxis type="number" dataKey="p" name="Mean predicted" unit="%" tick={{ fontSize: 11 }} domain={[0, 'auto']} /><YAxis type="number" dataKey="o" name="Observed" unit="%" tick={{ fontSize: 11 }} domain={[0, 'auto']} />
                  <Tooltip formatter={(v: any) => `${v}%`} /><ReferenceLine segment={[{ x: 0, y: 0 }, { x: 30, y: 30 }]} stroke="#94A3B8" strokeDasharray="4 4" label={{ value: 'perfect calibration', fontSize: 10, fill: '#94A3B8' }} />
                  <Scatter name="Risk group" fill="#1F66CC" data={d.reliability.map((b: any) => ({ p: +(b.mean_predicted * 100).toFixed(1), o: +(b.observed_rate * 100).toFixed(1) }))} /></ScatterChart>
              </ResponsiveContainer>
              <p className="text-xs text-ink-500">Overall: observed {pct(d.overall.observed_rate)} vs mean predicted {pct(d.overall.mean_predicted)} · ROC-AUC {d.overall.roc_auc ?? '—'} · Brier {d.overall.brier}</p>
            </div>
            <div className="space-y-4">
              {Object.entries(d.subgroups).map(([name, rows]: any) => (
                <div key={name}><div className="text-xs font-medium text-ink-500 mb-1 capitalize">By {name}</div>
                  <Table head={['Group', 'n', 'Observed', 'Predicted', 'Gap', 'ROC-AUC']} minW={420}>{rows.map((r: any) => (
                    <tr key={r.group} className={r.small_sample ? 'text-ink-400' : ''}><td className="td">{r.group}{r.small_sample && <span className="text-[10px]"> (small sample)</span>}</td><td className="td">{r.n}</td><td className="td">{pct(r.observed_rate)}</td><td className="td">{pct(r.mean_predicted)}</td><td className="td">{r.calibration_gap == null ? '—' : (r.calibration_gap * 100).toFixed(1) + ' pts'}</td><td className="td">{r.roc_auc ?? '—'}</td></tr>))}</Table></div>))}
            </div>
          </div>
          <ul className="text-[11px] text-ink-400 list-disc ml-4 space-y-0.5">{d.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>
        </div>)}</Async>
    </Card>
  )
}
