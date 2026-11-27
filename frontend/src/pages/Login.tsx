import { FormEvent, useState } from 'react'
import { useAuth } from '../auth'
import { errMsg } from '../api'
import { HeartMark } from '../components/Logo'
import { Disclaimer } from '../components/ui'

const DEMO = [
  ['admin@recare360.demo', 'Hospital Administrator'],
  ['dr.rao@recare360.demo', 'Clinician'],
  ['dr.iyer@recare360.demo', 'Clinician (Cardiology)'],
  ['priya.coord@recare360.demo', 'Care Coordinator'],
]

export default function Login() {
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (!email.includes('@') || password.length < 1) { setError('Enter your email and password.'); return }
    setBusy(true)
    try { await login(email.trim(), password) } catch (err) { setError(errMsg(err)) } finally { setBusy(false) }
  }

  return (
    <div className="min-h-full bg-mist flex items-center justify-center p-4">
      <div className="w-full max-w-4xl grid md:grid-cols-2 card overflow-hidden">
        <div className="hidden md:flex flex-col justify-between p-10 bg-brand-50/60 border-r border-line">
          <div>
            <HeartMark size={64} />
            <h1 className="text-3xl font-bold mt-5 text-ink-900">ReCare <span className="text-brand-600">360</span></h1>
            <p className="text-brand-700 font-medium mt-1">Beyond Prediction. Towards Prevention.</p>
            <p className="text-sm text-ink-700 mt-5 leading-relaxed">Predict 30-day readmission risk, explain the drivers, spot unresolved discharge care gaps, and coordinate clinician-approved follow-up — in one closed loop.</p>
          </div>
          <div className="text-xs text-ink-500">Predict · Explain · Prevent · Coordinate</div>
        </div>
        <form onSubmit={submit} className="p-6 sm:p-10" aria-label="Sign in">
          <div className="md:hidden flex items-center gap-2 mb-4"><HeartMark size={36} /><span className="font-bold text-lg">ReCare <span className="text-brand-600">360</span></span></div>
          <h2 className="text-xl font-semibold">Sign in</h2>
          <p className="text-sm text-ink-500 mt-1 mb-5">Use your hospital account.</p>
          <label className="label" htmlFor="email">Email</label>
          <input id="email" className="input mb-3" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@hospital.org" />
          <label className="label" htmlFor="password">Password</label>
          <input id="password" className="input mb-3" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          {error && <div role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2 mb-3">{error}</div>}
          <button className="btn-primary w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
          <div className="mt-6">
            <div className="text-xs font-medium text-ink-500 mb-2">Demo accounts (synthetic data) — password is SEED_USER_PASSWORD in .env</div>
            <div className="flex flex-wrap gap-2">
              {DEMO.map(([e, r]) => <button type="button" key={e} className="btn-secondary !py-1 !text-xs" onClick={() => setEmail(e)} title={e}>{r}</button>)}
            </div>
          </div>
          <div className="mt-6"><Disclaimer /></div>
        </form>
      </div>
    </div>
  )
}
