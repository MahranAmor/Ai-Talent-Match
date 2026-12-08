import { Cpu, Menu, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import type { Health } from '../api'
import { api } from '../api'
import { cx } from './ui'

export function Logo({ light = false }: { light?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-8 w-8">
        <rect width="32" height="32" rx="8" fill="#2457F5" />
        <path d="M16 6 26 16 16 26 6 16Z" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinejoin="round" />
        <circle cx="16" cy="16" r="3.2" fill="#fff" />
      </svg>
      <span className={cx('text-lg font-extrabold tracking-tight', light ? 'text-white' : 'text-ink-900')}>
        TalentMatch<span className="text-brand-600"> AI</span>
      </span>
    </span>
  )
}

const NAV = [
  { to: '/candidat', label: 'Espace candidat' },
  { to: '/recruteur/offre', label: 'Espace recruteur' },
  { to: '/recruteur/equite', label: "Audit d'équité" },
]

export function HealthPill({ className }: { className?: string }) {
  const [h, setH] = useState<Health | null>(null)
  const [down, setDown] = useState(false)
  useEffect(() => {
    let live = true
    const tick = () => api.get<Health>('/api/health').then(x => { if (live) { setH(x); setDown(false) } }).catch(() => live && setDown(true))
    tick()
    const t = setInterval(tick, 10000)
    return () => { live = false; clearInterval(t) }
  }, [])
  const ok = h && !down && h.ollama
  return (
    <span title={down ? 'API hors ligne' : h ? `GPU : ${h.gpu} · Ollama : ${h.ollama ? 'prêt' : 'arrêté'} · tâches en cours : ${h.queue}` : ''}
      className={cx('items-center gap-2 rounded-full border border-line bg-white px-3 py-1 text-xs font-medium text-ink-500', className ?? 'hidden lg:inline-flex')}>
      <span className={cx('h-2 w-2 rounded-full', down ? 'bg-bad-600' : ok ? 'bg-ok-600' : 'bg-warn-600')} />
      <Cpu className="h-3.5 w-3.5" />
      {down ? 'API hors ligne' : h ? `${h.gpu}${h.ollama ? '' : ' · LLM arrêté'}${h.queue ? ` · ${h.queue} en cours` : ''}` : '…'}
    </span>
  )
}

export default function Layout() {
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { setOpen(false); window.scrollTo({ top: 0 }) }, [loc.pathname])
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-40 border-b border-line/80 bg-white/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Link to="/" aria-label="Accueil"><Logo /></Link>
          <nav className="hidden items-center gap-1 md:flex">
            {NAV.map(n => (
              <NavLink key={n.to} to={n.to}
                className={({ isActive }) => cx('rounded-lg px-3.5 py-2 text-sm font-semibold transition',
                  isActive ? 'bg-brand-50 text-brand-700' : 'text-ink-700 hover:bg-surface hover:text-ink-900')}>
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-3">
            <HealthPill />
            <Link to="/" className="hidden rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-brand-700 sm:inline-flex">
              Entrer
            </Link>
            <button className="md:hidden" onClick={() => setOpen(!open)} aria-label="Menu">{open ? <X /> : <Menu />}</button>
          </div>
        </div>
        {open && (
          <nav className="border-t border-line bg-white px-6 py-3 md:hidden">
            {NAV.map(n => <NavLink key={n.to} to={n.to} className="block py-2 font-semibold text-ink-700">{n.label}</NavLink>)}
          </nav>
        )}
      </header>
      <main className="flex-1"><Outlet /></main>
      <footer className="border-t border-line bg-white">
        <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 md:grid-cols-4">
          <div className="md:col-span-2">
            <Logo />
            <p className="mt-3 max-w-sm text-sm text-ink-500">
              Copilote de recrutement bidirectionnel. Projet de fin d'études : sept agents, des modèles locaux, des
              résultats mesurés sur des jeux de test tenus à l'écart.
            </p>
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-ink-500">Parcours</div>
            <ul className="mt-3 space-y-2 text-sm">
              {NAV.map(n => <li key={n.to}><Link className="text-ink-700 hover:text-brand-600" to={n.to}>{n.label}</Link></li>)}
            </ul>
          </div>
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-ink-500">Confidentialité</div>
            <p className="mt-3 text-sm text-ink-500">
              Tout tourne sur cette machine. Un CV déposé est gardé 6 mois au plus, avec votre accord, et supprimable à
              tout moment ; les CV de démonstration sont ceux de personnes fictives.
            </p>
          </div>
        </div>
        <div className="border-t border-line py-4 text-center text-xs text-ink-500">
          TalentMatch AI · <a className="hover:text-brand-600" href="/api/docs">API</a> · 2026
        </div>
      </footer>
    </div>
  )
}
