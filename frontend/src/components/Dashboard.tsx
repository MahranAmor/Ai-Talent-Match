import { ArrowLeftRight, BookOpen, BriefcaseBusiness, FileSearch, FileText, LogOut, Menu, PenLine, Scale, Search, ShieldCheck, Upload, UserRound, Users, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { ROLE_LABEL, useAuth } from '../auth'
import type { Role } from '../pages/Entry'
import { ROLE_KEY } from '../pages/Entry'
import { HealthPill, Logo } from './Layout'
import { cx } from './ui'

type Item = { label: string; icon: ReactNode; to?: string; anchor?: string; hint?: string }

const ITEMS: Record<Role, Item[]> = {
  candidat: [
    { label: 'Mon CV', icon: <Upload className="h-4.5 w-4.5" />, anchor: 'cv', hint: 'A1' },
    { label: 'Mon profil', icon: <FileSearch className="h-4.5 w-4.5" />, anchor: 'profil', hint: 'A1' },
    { label: 'Offres pour moi', icon: <Search className="h-4.5 w-4.5" />, anchor: 'offres', hint: 'A2 · A3' },
    { label: 'Ma candidature', icon: <FileText className="h-4.5 w-4.5" />, anchor: 'application', hint: 'A4' },
  ],
  recruteur: [
    { label: 'Rédiger une offre', icon: <PenLine className="h-4.5 w-4.5" />, to: '/recruteur/offre', hint: 'A6' },
    { label: 'Trier les candidats', icon: <Users className="h-4.5 w-4.5" />, to: '/recruteur/tri', hint: 'A7' },
    { label: "Audit d'équité", icon: <Scale className="h-4.5 w-4.5" />, to: '/recruteur/equite', hint: 'A8' },
  ],
}
const META: Record<Role, { title: string; sub: string; icon: ReactNode; tile: string }> = {
  candidat: { title: 'Espace candidat', sub: 'Profil, offres, candidature', icon: <UserRound className="h-5 w-5" />, tile: 'bg-brand-600' },
  recruteur: { title: 'Espace recruteur', sub: 'Offre, tri, équité', icon: <BriefcaseBusiness className="h-5 w-5" />, tile: 'bg-ok-600' },
}

function NavItem({ it, onGo }: { it: Item; onGo: () => void }) {
  const base = 'group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition'
  const body = (active: boolean) => (
    <>
      <span className={cx('transition', active ? 'text-brand-600' : 'text-ink-500 group-hover:text-ink-900')}>{it.icon}</span>
      <span className="flex-1 text-left">{it.label}</span>
      {it.hint && <span className={cx('rounded-md px-1.5 py-0.5 text-[10px] font-bold', active ? 'bg-white text-brand-600' : 'bg-surface text-ink-500')}>{it.hint}</span>}
    </>
  )
  if (it.to) {
    return (
      <NavLink to={it.to} onClick={onGo} className={({ isActive }) => cx(base, isActive ? 'bg-brand-50 text-brand-700' : 'text-ink-700 hover:bg-surface')}>
        {({ isActive }) => body(isActive)}
      </NavLink>
    )
  }
  return (
    <button type="button" className={cx(base, 'text-ink-700 hover:bg-surface')}
      onClick={() => { onGo(); const el = document.getElementById(it.anchor!); if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>
      {body(false)}
    </button>
  )
}

function Sidebar({ role, onGo }: { role: Role; onGo: () => void }) {
  const m = META[role]
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const out = async () => { onGo(); await logout(); nav('/', { replace: true }) }
  const loc = useLocation()
  const onPage = loc.pathname.endsWith('/donnees')
  return (
    <div className="flex h-full flex-col">
      <Link to="/" className="flex h-16 items-center px-5" onClick={onGo}><Logo /></Link>
      <div className="mx-4 flex items-center gap-3 rounded-2xl border border-line bg-surface p-3">
        <span className={cx('grid h-10 w-10 place-items-center rounded-xl text-white', m.tile)}>{m.icon}</span>
        <div className="min-w-0">
          <div className="truncate text-sm font-bold text-ink-900">{m.title}</div>
          <div className="truncate text-xs text-ink-500">{m.sub}</div>
        </div>
      </div>
      <nav className="mt-6 flex-1 space-y-1 px-3">
        <div className="px-3 pb-2 text-[11px] font-bold uppercase tracking-wider text-ink-500">{role === 'candidat' ? 'Mon parcours' : 'Outils'}</div>
        {ITEMS[role].map(it => <NavItem key={it.label} it={onPage && it.anchor ? { ...it, anchor: undefined, to: '/candidat' } : it} onGo={onGo} />)}
        <NavItem it={{ label: 'Mes données', icon: <ShieldCheck className="h-4.5 w-4.5" />, to: `/${role}/donnees`, hint: 'RGPD' }} onGo={onGo} />
      </nav>
      <div className="space-y-1 border-t border-line p-3">
        <div className="px-3 pb-2"><HealthPill className="inline-flex" /></div>
        <Link to="/presentation" onClick={onGo} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold text-ink-700 transition hover:bg-surface">
          <BookOpen className="h-4.5 w-4.5 text-ink-500" /> Présentation du projet
        </Link>
        {user?.role === 'admin' && (
          <Link to={role === 'candidat' ? '/recruteur/offre' : '/candidat'} onClick={onGo} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold text-ink-700 transition hover:bg-surface">
            <ArrowLeftRight className="h-4.5 w-4.5 text-ink-500" /> Espace {role === 'candidat' ? 'recruteur' : 'candidat'}
          </Link>
        )}
        {user && (
          <div className="px-3 pt-2 text-xs text-ink-500">
            <div className="truncate font-semibold text-ink-700">{user.name}</div>
            <div className="truncate">{user.email} · {ROLE_LABEL[user.role]}</div>
          </div>
        )}
        <button type="button" onClick={out} className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold text-ink-700 transition hover:bg-surface">
          <LogOut className="h-4.5 w-4.5 text-ink-500" /> Se déconnecter
        </button>
      </div>
    </div>
  )
}

export default function Dashboard({ role }: { role: Role }) {
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { localStorage.setItem(ROLE_KEY, role) }, [role])
  useEffect(() => { window.scrollTo({ top: 0 }) }, [loc.pathname])
  return (
    <div className="min-h-screen bg-surface">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-line bg-white lg:block"><Sidebar role={role} onGo={() => {}} /></aside>
      <div className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-white/90 px-4 backdrop-blur lg:hidden">
        <Link to="/"><Logo /></Link>
        <button onClick={() => setOpen(true)} aria-label="Menu"><Menu /></button>
      </div>
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-ink-900/30" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-white shadow-lift">
            <button className="absolute right-3 top-4" onClick={() => setOpen(false)} aria-label="Fermer"><X /></button>
            <Sidebar role={role} onGo={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <main className="lg:pl-64"><Outlet /></main>
    </div>
  )
}
