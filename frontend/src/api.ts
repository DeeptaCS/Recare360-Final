import axios from 'axios'

const TOKEN_KEY = 'recare360.session'   // session auth token only; no business data is stored in the browser

export const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || '' })

export function getToken(): string | null {
  try { return sessionStorage.getItem(TOKEN_KEY) } catch { return null }
}
export function setToken(t: string | null) {
  try { t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY) } catch { /* storage unavailable */ }
}

api.interceptors.request.use((cfg) => {
  const t = getToken()
  if (t) cfg.headers.Authorization = `Bearer ${t}`
  return cfg
})

let onUnauthorized: (() => void) | null = null
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401 && !err.config?.url?.includes('/auth/login')) onUnauthorized?.()
    return Promise.reject(err)
  },
)

/** Turn any axios/FastAPI error into a readable message. */
export function errMsg(e: any): string {
  const d = e?.response?.data?.detail
  if (!e?.response) return 'Cannot reach the server. Check that the backend is running.'
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x: any) => `${(x.loc || []).slice(1).join('.')}: ${x.msg}`).join('; ')
  if (d?.message) return `${d.message}${d.errors ? ': ' + d.errors.join('; ') : ''}`
  return `Request failed (${e.response.status})`
}

export const get = <T = any>(url: string, params?: any) => api.get<T>(url, { params }).then((r) => r.data)
export const post = <T = any>(url: string, body?: any) => api.post<T>(url, body).then((r) => r.data)
export const put = <T = any>(url: string, body?: any) => api.put<T>(url, body).then((r) => r.data)

export async function download(url: string, params: any, filename: string) {
  const r = await api.get(url, { params, responseType: 'blob' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(r.data)
  a.download = filename
  a.click()
  URL.revokeObjectURL(a.href)
}
