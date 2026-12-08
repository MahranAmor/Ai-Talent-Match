import { BriefcaseBusiness, Eye, EyeOff, LogIn, Sparkles, UserPlus, UserRound } from 'lucide-react'
import type { FormEvent } from 'react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { User } from '../auth'
import { ROLE_LABEL, SPACE, useAuth } from '../auth'
import { Logo } from '../components/Layout'
import { Button, Card, cx, Field, inputCls, Notice, Segmented } from '../components/ui'

type Role = 'candidate' | 'recruiter'

export function home(u: User, next?: string | null): string {
  if (next && next.startsWith('/') && !next.startsWith('//')) {
    const space = next.startsWith('/recruteur') ? 'recruiter' : next.startsWith('/candidat') ? 'candidate' : null
    if (!space || u.role === 'admin' || u.role === space) return next
  }
  return u.role === 'recruiter' ? '/recruteur/offre' : u.role === 'admin' ? '/recruteur/offre' : '/candidat'
}

export default function Login() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const { user, refresh, logout } = useAuth()
  const [role, setRole] = useState<Role>(params.get('role') === 'recruiter' ? 'recruiter' : 'candidate')
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [demo, setDemo] = useState(false)
  const next = params.get('next')
  const wrong = params.get('wrong')

  useEffect(() => { api.get<{ demo: boolean }>('/api/auth/config').then(c => setDemo(c.demo)).catch(() => {}) }, [])

  const done = async () => { const u = await refresh(); if (u) nav(home(u, next), { replace: true }) }
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true)
    try {
      if (mode === 'login') await api.post('/api/auth/login', { email, password })
      else await api.post('/api/auth/register', { email, name, password, role })
      await done()
    } catch (x) { setErr(x instanceof Error ? x.message : String(x)) } finally { setBusy(false) }
  }
  const demoLogin = async (r: Role) => {
    setErr(null); setBusy(true)
    try { await api.post('/api/auth/demo', { role: r }); await done() } catch (x) { setErr(x instanceof Error ? x.message : String(x)) } finally { setBusy(false) }
  }

  return (
    <div className="min-h-screen bg-surface">
      <header className="mx-auto flex h-20 max-w-5xl items-center justify-between px-6">
        <Link to="/"><Logo /></Link>
        <Link to="/presentation" className="rounded-xl px-3.5 py-2 text-sm font-semibold text-ink-700 hover:bg-white">Découvrir le projet</Link>
      </header>
      <main className="mx-auto grid max-w-5xl gap-8 px-6 pb-16 pt-6 md:grid-cols-[1fr_1.1fr] md:items-start">
        <div className="pt-4">
          <h1 className="text-4xl font-extrabold tracking-tight text-ink-900">{mode === 'login' ? 'Connexion' : 'Créer un compte'}</h1>
          <p className="mt-3 leading-relaxed text-ink-500">
            Chaque compte ne voit que ses propres données : un·e candidat·e ses CV, profils et candidatures ; un·e recruteur·se
            ses offres et les candidatures reçues. Les comptes administrateur se créent en ligne de commande.
          </p>
          <ul className="mt-6 space-y-2 text-sm text-ink-700">
            <li>· Mot de passe haché (scrypt), jamais stocké en clair</li>
            <li>· Session de 8 h dans un cookie signé, inaccessible au JavaScript</li>
            <li>· CV conservés 6 mois au plus, supprimables à tout moment</li>
          </ul>
        </div>
        <Card>
          {wrong && user && (
            <div className="mb-5"><Notice>
              Vous êtes connecté·e comme {ROLE_LABEL[user.role]} ({user.email}) : cet espace demande un autre rôle.{' '}
              <button className="font-semibold underline" onClick={() => nav(home(user))}>Retour à mon espace</button> ou{' '}
              <button className="font-semibold underline" onClick={() => logout()}>se déconnecter</button>.
            </Notice></div>
          )}
          <div className="mb-5"><Segmented value={mode} onChange={m => { setMode(m); setErr(null) }}
            options={[{ value: 'login', label: 'Se connecter' }, { value: 'register', label: 'Créer un compte' }]} /></div>
          <form onSubmit={submit} className="space-y-4">
            {mode === 'register' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  {([['candidate', 'Je suis candidat·e', <UserRound key="c" className="h-5 w-5" />], ['recruiter', 'Je recrute', <BriefcaseBusiness key="r" className="h-5 w-5" />]] as const).map(([r, l, icon]) => (
                    <button key={r} type="button" onClick={() => setRole(r)}
                      className={cx('flex items-center gap-2.5 rounded-xl border px-3.5 py-3 text-left text-sm font-semibold transition',
                        role === r ? 'border-brand-500 bg-brand-50 text-brand-700 ring-4 ring-brand-50' : 'border-line bg-white text-ink-700 hover:border-brand-200')}>
                      {icon}{l}
                    </button>
                  ))}
                </div>
                <Field label="Nom affiché"><input className={inputCls} value={name} onChange={e => setName(e.target.value)} maxLength={80} autoComplete="name" /></Field>
              </>
            )}
            <Field label="Adresse e-mail"><input className={inputCls} type="email" required value={email} onChange={e => setEmail(e.target.value)} autoComplete="email" /></Field>
            <Field label="Mot de passe" hint={mode === 'register' ? '8 caractères au moins' : undefined}>
              <div className="relative">
                <input className={cx(inputCls, 'pr-11')} type={showPw ? 'text' : 'password'} required minLength={mode === 'register' ? 8 : 1} value={password} onChange={e => setPassword(e.target.value)}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
                <button type="button" onClick={() => setShowPw(v => !v)} aria-label={showPw ? 'Masquer le mot de passe' : 'Afficher le mot de passe'} title={showPw ? 'Masquer' : 'Afficher'}
                  className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-xl text-ink-500 transition hover:text-brand-600 focus:outline-none focus-visible:text-brand-600">
                  {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </Field>
            {err && <Notice tone="bad">{err}</Notice>}
            <Button type="submit" loading={busy} className="w-full" icon={mode === 'login' ? <LogIn className="h-4 w-4" /> : <UserPlus className="h-4 w-4" />}>
              {mode === 'login' ? 'Se connecter' : `Créer mon compte ${role === 'candidate' ? 'candidat·e' : 'recruteur·se'}`}
            </Button>
          </form>
          {demo && (
            <div className="mt-6 border-t border-line pt-5">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-500">Présentation : comptes de démonstration</div>
              <div className="grid grid-cols-2 gap-2">
                {(['candidate', 'recruiter'] as const).map(r => (
                  <Button key={r} variant="secondary" size="sm" disabled={busy} onClick={() => demoLogin(r)} icon={<Sparkles className="h-3.5 w-3.5" />}>
                    Espace {SPACE[r]}
                  </Button>
                ))}
              </div>
            </div>
          )}
        </Card>
      </main>
    </div>
  )
}
