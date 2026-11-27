import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { Activity, BarChart3, Bell, BookHeart, CalendarCheck, ClipboardList, FileCheck2, LayoutDashboard, LogOut, Menu, Search, Settings as Cog, Stethoscope, Users, X, Radar, Repeat2 } from 'lucide-react'
import { useAuth } from '../auth'
import { get, put } from '../api'
import { Logo } from './Logo'
import { Disclaimer, fmtDateTime, Badge } from './ui'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/patients', label: 'Patients', icon: Users, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/risk', label: 'Risk Intelligence', icon: Activity, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/worklist', label: 'Care Worklist', icon: ClipboardList, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/likely-to-return', label: 'Likely to Return', icon: Repeat2, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/readiness', label: 'Discharge Readiness', icon: Radar, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/review', label: 'Clinician Review', icon: Stethoscope, roles: ['admin', 'clinician'] },
  { to: '/coordination', label: 'Care Coordination', icon: CalendarCheck, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/companion', label: 'Patient Companion', icon: BookHeart, roles: ['admin', 'clinician', 'coordinator'] },
  { to: '/analytics', label: 'Analytics', icon: BarChart3, roles: ['admin', 'clinician'] },
  { to: '/settings', label: 'Settings', icon: Cog, roles: ['admin', 'clinician', 'coordinator'] },
]

function Notifications() {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<any>({ unread: 0, items: [] })
  const nav = useNavigate()
  const ref = useRef<HTMLDivElement>(null)
  const load = () => get('/api/notifications').then(setData).catch(() => {})
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t) }, [])
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  const click = async (n: any) => {
    if (!n.is_read) await put(`/api/notifications/${n.id}/read`)
    setOpen(false); load()
    if (n.link) nav(n.link)
  }
  return (
    <div className="relative" ref={ref}>
      <button className="relative p-2 rounded-lg hover:bg-mist" aria-label={`Notifications (${data.unread} unread)`} onClick={() => { setOpen(!open); load() }}>
        <Bell size={19} className="text-ink-700" />
        {data.unread > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-bold flex items-center justify-center">{data.unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[min(92vw,380px)] card shadow-lg z-40">
          <div className="flex items-center justify-between px-4 py-3 border-b border-line">
            <span className="font-semibold text-sm">Notifications</span>
            <button className="text-xs text-brand-600 disabled:opacity-40" disabled={!data.unread} onClick={async () => { await put('/api/notifications/read-all'); load() }}>Mark all read</button>
          </div>
          <div className="max-h-[360px] overflow-y-auto">
            {data.items.length === 0 && <div className="p-6 text-center text-sm text-ink-500">You're all caught up.</div>}
            {data.items.map((n: any) => (
              <button key={n.id} onClick={() => click(n)} className={`w-full text-left px-4 py-3 border-b border-line last:border-0 hover:bg-mist ${n.is_read ? '' : 'bg-brand-50/50'}`}>
                <div className="flex items-center gap-2"><Badge tone={n.kind === 'overdue' || n.kind === 'escalation' ? 'red' : n.kind === 'approval' ? 'blue' : 'amber'}>{n.kind}</Badge><span className="text-sm font-medium">{n.title}</span></div>
                <div className="text-xs text-ink-500 mt-1">{n.message}</div>
                <div className="text-[10px] text-ink-400 mt-1">{fmtDateTime(n.created_at)}</div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const [drawer, setDrawer] = useState(false)
  const [q, setQ] = useState('')
  const items = NAV.filter((n) => n.roles.includes(user!.role))

  const sidebar = (
    <nav className="flex flex-col h-full" aria-label="Main">
      <div className="px-5 py-5 border-b border-line"><Logo /></div>
      <ul className="flex-1 overflow-y-auto py-3 px-3 space-y-0.5">
        {items.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink to={to} end={to === '/'} onClick={() => setDrawer(false)}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${isActive ? 'bg-brand-50 text-brand-700' : 'text-ink-700 hover:bg-mist'}`}>
              <Icon size={18} /> {label}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="p-4 border-t border-line text-[11px] text-ink-400 leading-snug">Beyond Prediction. Towards Prevention.</div>
    </nav>
  )

  return (
    <div className="h-full flex bg-mist">
      <aside className="hidden lg:block w-64 shrink-0 bg-white border-r border-line">{sidebar}</aside>
      {drawer && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div className="w-64 bg-white border-r border-line">{sidebar}</div>
          <div className="flex-1 bg-slate-900/30" onClick={() => setDrawer(false)} />
        </div>
      )}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="bg-white border-b border-line px-3 sm:px-6 h-16 flex items-center gap-3">
          <button className="lg:hidden p-2 rounded-lg hover:bg-mist" aria-label="Open menu" onClick={() => setDrawer(!drawer)}>{drawer ? <X size={20} /> : <Menu size={20} />}</button>
          <form className="relative flex-1 max-w-md" role="search" onSubmit={(e) => { e.preventDefault(); nav(`/patients?search=${encodeURIComponent(q)}`) }}>
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" />
            <input className="input !pl-9" placeholder="Search patient name, MRN or encounter…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search patients" />
          </form>
          <div className="ml-auto flex items-center gap-1 sm:gap-3">
            <Notifications />
            <div className="hidden sm:block text-right leading-tight">
              <div className="text-sm font-semibold">{user!.full_name}</div>
              <div className="text-[11px] text-ink-500">{user!.role_label}</div>
            </div>
            <div className="h-9 w-9 rounded-full bg-brand-50 text-brand-700 font-bold flex items-center justify-center text-sm">{user!.full_name[0]}</div>
            <button className="p-2 rounded-lg hover:bg-mist" aria-label="Sign out" title="Sign out" onClick={logout}><LogOut size={18} className="text-ink-700" /></button>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto px-3 sm:px-6 py-5"><div className="max-w-[1400px] mx-auto"><Outlet /></div>
          <div className="max-w-[1400px] mx-auto mt-8 pb-4"><Disclaimer /></div>
        </main>
      </div>
    </div>
  )
}
