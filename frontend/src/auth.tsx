import type { ReactNode } from 'react'
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, onUnauthorized } from './api'

/** Server roles (service/auth.py); the URL spaces are 'candidat' and 'recruteur'. */
export type ServerRole = 'candidate' | 'recruiter' | 'admin'
export type User = { id: string; email: string; name: string; role: ServerRole }
export const SPACE: Record<'candidate' | 'recruiter', string> = { candidate: 'candidat', recruiter: 'recruteur' }
export const ROLE_LABEL: Record<ServerRole, string> = { candidate: 'Candidat·e', recruiter: 'Recruteur·se', admin: 'Administrateur·rice' }

type Auth = { user: User | null; ready: boolean; refresh: () => Promise<User | null>; logout: () => Promise<void> }
const Ctx = createContext<Auth>({ user: null, ready: false, refresh: async () => null, logout: async () => {} })

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)
  const refresh = useCallback(async () => {
    try { const u = await api.get<User>('/api/auth/me'); setUser(u); return u } catch { setUser(null); return null } finally { setReady(true) }
  }, [])
  const logout = useCallback(async () => { try { await api.post('/api/auth/logout', {}) } finally { setUser(null) } }, [])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => { onUnauthorized.fn = () => setUser(null); return () => { onUnauthorized.fn = null } }, [])
  return <Ctx.Provider value={{ user, ready, refresh, logout }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)

/** Renders its children for a signed-in user with one of the roles (admin always passes); otherwise sends
 *  to the sign-in page, which comes back here afterwards. */
export function RequireRole({ roles, children }: { roles: ServerRole[]; children: ReactNode }) {
  const { user, ready } = useAuth()
  const loc = useLocation()
  if (!ready) return <div className="grid min-h-screen place-items-center text-sm text-ink-500">Chargement…</div>
  const want = roles.includes('candidate') ? 'candidate' : 'recruiter'
  if (!user) return <Navigate to={`/connexion?role=${want}&next=${encodeURIComponent(loc.pathname)}`} replace />
  if (user.role !== 'admin' && !roles.includes(user.role)) {
    return <Navigate to={`/connexion?role=${want}&next=${encodeURIComponent(loc.pathname)}&wrong=${user.role}`} replace />
  }
  return <>{children}</>
}
