import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from 'react'
import { get, post, setToken, getToken, setUnauthorizedHandler } from './api'

export type User = { id: number; email: string; full_name: string; role: 'admin' | 'clinician' | 'coordinator'; role_label: string; department: string | null }

type Ctx = { user: User | null; loading: boolean; login: (e: string, p: string) => Promise<void>; logout: () => Promise<void> }
const AuthCtx = createContext<Ctx>(null as any)
export const useAuth = () => useContext(AuthCtx)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setUnauthorizedHandler(() => { setToken(null); setUser(null) })
    if (!getToken()) { setLoading(false); return }
    get('/api/auth/me').then(setUser).catch(() => setToken(null)).finally(() => setLoading(false))
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const r = await post('/api/auth/login', { email, password })
    setToken(r.access_token)
    setUser(r.user)
  }, [])
  const logout = useCallback(async () => {
    try { await post('/api/auth/logout') } catch { /* token may already be invalid */ }
    setToken(null)
    setUser(null)
  }, [])

  return <AuthCtx.Provider value={{ user, loading, login, logout }}>{children}</AuthCtx.Provider>
}
