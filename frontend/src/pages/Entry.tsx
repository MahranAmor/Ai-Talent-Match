import { ArrowRight, BriefcaseBusiness, Check, Lock, Scale, Sparkles, UserRound } from 'lucide-react'
import type { MouseEvent as RMouseEvent, ReactNode } from 'react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { HealthPill, Logo } from '../components/Layout'
import { cx } from '../components/ui'

export type Role = 'candidat' | 'recruteur'
export const ROLE_KEY = 'tm-role'
const HOME: Record<Role, string> = { candidat: '/candidat', recruteur: '/recruteur/offre' }
const reduced = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Talent network: blue nodes (candidates) and green nodes (offers) drift; close pairs link, the
 *  cursor pulls nearby nodes and lights their links — the matching the app does, as a background. */
function Network() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current!
    const ctx = cv.getContext('2d')!
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let w = 0, h = 0, raf = 0
    const mouse = { x: -9999, y: -9999 }
    type N = { x: number; y: number; vx: number; vy: number; r: number; kind: 0 | 1 }
    let nodes: N[] = []
    const resize = () => {
      w = cv.clientWidth; h = cv.clientHeight
      cv.width = w * dpr; cv.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const n = Math.round(Math.min(90, (w * h) / 16000))
      nodes = Array.from({ length: n }, (_, i) => ({
        x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - .5) * .35, vy: (Math.random() - .5) * .35,
        r: 1.6 + Math.random() * 2.2, kind: (i % 3 === 0 ? 1 : 0) as 0 | 1,
      }))
    }
    const move = (e: MouseEvent) => { const b = cv.getBoundingClientRect(); mouse.x = e.clientX - b.left; mouse.y = e.clientY - b.top }
    const out = () => { mouse.x = mouse.y = -9999 }
    const LINK = 130
    const frame = () => {
      ctx.clearRect(0, 0, w, h)
      for (const a of nodes) {
        const dx = mouse.x - a.x, dy = mouse.y - a.y, d = Math.hypot(dx, dy)
        if (d < 180) { a.vx += dx / d * .012; a.vy += dy / d * .012 }
        a.vx *= .99; a.vy *= .99
        const sp = Math.hypot(a.vx, a.vy)
        if (sp < .12) { a.vx += (Math.random() - .5) * .04; a.vy += (Math.random() - .5) * .04 }
        a.x += a.vx; a.y += a.vy
        if (a.x < 0 || a.x > w) a.vx *= -1
        if (a.y < 0 || a.y > h) a.vy *= -1
      }
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i], b = nodes[j]
          const d = Math.hypot(a.x - b.x, a.y - b.y)
          if (d > LINK) continue
          const near = Math.hypot(mouse.x - (a.x + b.x) / 2, mouse.y - (a.y + b.y) / 2) < 160
          const match = a.kind !== b.kind
          const alpha = (1 - d / LINK) * (near ? .55 : .18)
          ctx.strokeStyle = match ? `rgba(18,161,80,${alpha})` : `rgba(36,87,245,${alpha})`
          ctx.lineWidth = near && match ? 1.4 : .8
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke()
        }
      }
      for (const a of nodes) {
        ctx.fillStyle = a.kind ? 'rgba(18,161,80,.75)' : 'rgba(36,87,245,.75)'
        ctx.beginPath(); ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2); ctx.fill()
      }
      raf = requestAnimationFrame(frame)
    }
    resize()
    window.addEventListener('resize', resize)
    window.addEventListener('mousemove', move)
    document.addEventListener('mouseleave', out)
    if (reduced()) frame(), cancelAnimationFrame(raf)
    else raf = requestAnimationFrame(frame)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', resize); window.removeEventListener('mousemove', move); document.removeEventListener('mouseleave', out) }
  }, [])
  return <canvas ref={ref} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden />
}

function RotatingWord({ words }: { words: string[] }) {
  const [i, setI] = useState(0)
  useEffect(() => { if (reduced()) return; const t = setInterval(() => setI(x => (x + 1) % words.length), 2400); return () => clearInterval(t) }, [words.length])
  return <span key={i} className="word-in bg-gradient-to-r from-brand-600 to-ok-600 bg-clip-text text-transparent">{words[i]}</span>
}

function CountUp({ to, suffix = '', delay = 0 }: { to: number; suffix?: string; delay?: number }) {
  const [v, setV] = useState(reduced() ? to : 0)
  useEffect(() => {
    if (reduced()) return
    let raf = 0
    const start = performance.now() + delay
    const tick = (t: number) => {
      const p = Math.min(1, Math.max(0, (t - start) / 1200))
      setV(Math.round(to * (1 - Math.pow(1 - p, 3))))
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [to, delay])
  return <>{v}{suffix}</>
}

type CardProps = {
  role: Role; title: string; lead: string; features: string[]; cta: string; icon: ReactNode; accent: 'brand' | 'ok'
  last: boolean; chosen: Role | null; onChoose: (r: Role) => void; delay: number; kbd: string
}

/** A role card: tilts toward the cursor, with a spotlight that follows it. */
function RoleCard({ role, title, lead, features, cta, icon, accent, last, chosen, onChoose, delay, kbd }: CardProps) {
  const ref = useRef<HTMLButtonElement>(null)
  const [t, setT] = useState({ rx: 0, ry: 0, x: 50, y: 50, on: false })
  const onMove = (e: RMouseEvent) => {
    if (reduced()) return
    const b = ref.current!.getBoundingClientRect()
    const px = (e.clientX - b.left) / b.width, py = (e.clientY - b.top) / b.height
    setT({ rx: (0.5 - py) * 8, ry: (px - 0.5) * 10, x: px * 100, y: py * 100, on: true })
  }
  const col = accent === 'brand'
    ? { tile: 'bg-brand-600', ring: 'hover:border-brand-300', glow: 'rgba(36,87,245,.14)', text: 'text-brand-600', btn: 'bg-brand-600 group-hover:bg-brand-700' }
    : { tile: 'bg-ok-600', ring: 'hover:border-ok-600/40', glow: 'rgba(18,161,80,.14)', text: 'text-ok-600', btn: 'bg-ok-600 group-hover:bg-ok-700' }
  return (
    <div className="fade-up [perspective:1200px]" style={{ animationDelay: `${delay}ms` }}>
      <button ref={ref} type="button" onClick={() => onChoose(role)} onMouseMove={onMove}
        onMouseLeave={() => setT({ rx: 0, ry: 0, x: 50, y: 50, on: false })}
        style={{ transform: `rotateX(${t.rx}deg) rotateY(${t.ry}deg)`, transition: t.on ? 'transform .08s linear' : 'transform .5s cubic-bezier(.2,.7,.2,1)' }}
        className={cx('group relative block h-full w-full overflow-hidden rounded-3xl border border-line bg-white/85 p-8 text-left shadow-card backdrop-blur-md transition-[border-color,box-shadow] duration-300 hover:shadow-lift focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-100',
          col.ring, chosen === role && 'chosen border-brand-500', chosen && chosen !== role && 'opacity-40')}>
        <span className="pointer-events-none absolute inset-0 transition-opacity duration-300" style={{ opacity: t.on ? 1 : 0, background: `radial-gradient(420px circle at ${t.x}% ${t.y}%, ${col.glow}, transparent 60%)` }} />
        <div className="relative">
          <div className="flex items-start justify-between">
            <span className={cx('grid h-14 w-14 place-items-center rounded-2xl text-white shadow-lg transition duration-300 group-hover:scale-110 group-hover:rotate-3', col.tile)}>{icon}</span>
            <div className="flex items-center gap-2">
              {last && <span className="rounded-full bg-surface px-2.5 py-1 text-[11px] font-semibold text-ink-500">Dernier espace utilisé</span>}
              <kbd className="hidden rounded-md border border-line bg-white px-1.5 py-0.5 font-mono text-[11px] text-ink-500 sm:inline">{kbd}</kbd>
            </div>
          </div>
          <div className="mt-6 text-2xl font-extrabold tracking-tight text-ink-900">{title}</div>
          <p className="mt-2 leading-relaxed text-ink-500">{lead}</p>
          <ul className="mt-6 space-y-2.5">
            {features.map((f, i) => (
              <li key={f} className="flex items-start gap-2.5 text-sm text-ink-700 transition duration-300 group-hover:translate-x-1" style={{ transitionDelay: `${i * 40}ms` }}>
                <Check className={cx('mt-0.5 h-4 w-4 shrink-0', col.text)} />{f}
              </li>
            ))}
          </ul>
          <span className={cx('relative mt-8 inline-flex items-center gap-2 overflow-hidden rounded-xl px-5 py-3 font-semibold text-white shadow-sm transition', col.btn)}>
            <span className="shimmer absolute inset-0" />
            <span className="relative">{cta}</span>
            <ArrowRight className="relative h-4 w-4 transition group-hover:translate-x-1" />
          </span>
        </div>
      </button>
    </div>
  )
}

export default function Entry() {
  const nav = useNavigate()
  const { user } = useAuth()
  const [chosen, setChosen] = useState<Role | null>(null)
  const last = (typeof localStorage !== 'undefined' ? localStorage.getItem(ROLE_KEY) : null) as Role | null

  const choose = (r: Role) => {
    if (chosen) return
    localStorage.setItem(ROLE_KEY, r)
    setChosen(r)
    const server = r === 'candidat' ? 'candidate' : 'recruiter'
    const ok = user && (user.role === server || user.role === 'admin')
    setTimeout(() => nav(ok ? HOME[r] : `/connexion?role=${server}&next=${encodeURIComponent(HOME[r])}`), reduced() ? 0 : 480)
  }
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey) return
      if (e.key.toLowerCase() === 'c') choose('candidat')
      if (e.key.toLowerCase() === 'r') choose('recruteur')
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  })

  return (
    <div className={cx('relative min-h-screen overflow-hidden bg-surface', chosen && 'leave')}>
      <div className="pointer-events-none absolute inset-0">
        <div className="blob absolute -left-32 -top-32 h-[480px] w-[480px] rounded-full bg-brand-200/50 blur-3xl" />
        <div className="blob absolute -right-40 top-20 h-[520px] w-[520px] rounded-full bg-ok-600/10 blur-3xl" style={{ animationDelay: '-6s' }} />
        <div className="blob absolute -bottom-40 left-1/3 h-[460px] w-[460px] rounded-full bg-brand-100/70 blur-3xl" style={{ animationDelay: '-12s' }} />
      </div>
      <Network />

      <div className="relative mx-auto flex min-h-screen max-w-6xl flex-col px-6">
        <header className="fade-up flex h-20 items-center justify-between">
          <Logo />
          <div className="flex items-center gap-3">
            <HealthPill className="hidden sm:inline-flex" />
            <Link to="/presentation" className="rounded-xl px-3.5 py-2 text-sm font-semibold text-ink-700 transition hover:bg-white/70">Découvrir le projet</Link>
            <Link to="/annotation" className="rounded-xl px-3.5 py-2 text-sm font-semibold text-ink-700 transition hover:bg-white/70">Contrôle humain</Link>
          </div>
        </header>

        <main className="flex flex-1 flex-col justify-center py-10">
          <div className="mx-auto max-w-3xl text-center">
            <span className="fade-up inline-flex items-center gap-2 rounded-full border border-brand-100 bg-white/80 px-3.5 py-1.5 text-xs font-bold uppercase tracking-wider text-brand-600 backdrop-blur" style={{ animationDelay: '80ms' }}>
              <Sparkles className="h-3.5 w-3.5" /> Copilote de recrutement bidirectionnel
            </span>
            <h1 className="fade-up mt-6 text-5xl font-extrabold leading-[1.05] tracking-tight text-ink-900 md:text-6xl" style={{ animationDelay: '160ms' }}>
              Le bon match,<br />côté <RotatingWord words={['candidat·e', 'recruteur·se', 'équité']} />
            </h1>
            <p className="fade-up mx-auto mt-5 max-w-xl text-lg leading-relaxed text-ink-500" style={{ animationDelay: '240ms' }}>
              Choisissez votre espace. Chaque étape est faite par un agent mesuré, et tout tourne sur cette machine.
            </p>
          </div>

          <div className="mx-auto mt-12 grid w-full max-w-5xl gap-6 md:grid-cols-2">
            <RoleCard role="candidat" accent="brand" kbd="C" delay={340} last={last === 'candidat'} chosen={chosen} onChoose={choose}
              icon={<UserRound className="h-7 w-7" />} title="Je suis candidat·e" cta="Entrer dans l'espace candidat"
              lead="De votre CV à une candidature vérifiée, phrase par phrase."
              features={['Profil codé ESCO, chaque compétence avec sa preuve', 'Offres classées pour vous, avec ce qui manque',
                'Résumé, puces et lettre contrôlés contre votre CV']} />
            <RoleCard role="recruteur" accent="ok" kbd="R" delay={440} last={last === 'recruteur'} chosen={chosen} onChoose={choose}
              icon={<BriefcaseBusiness className="h-7 w-7" />} title="Je recrute" cta="Entrer dans l'espace recruteur"
              lead="Une offre inclusive, un tri expliqué, un audit de biais."
              features={['Offre rédigée depuis un brief, termes genrés réécrits', 'Candidats classés et expliqués, CV anonymes',
                'Test contrefactuel : prénom, interruption de carrière']} />
          </div>

          <div className="fade-up mx-auto mt-12 grid w-full max-w-4xl grid-cols-2 gap-4 md:grid-cols-4" style={{ animationDelay: '560ms' }}>
            {[[600, '', 'offres réelles indexées'], [60, '', 'candidat·es fictif·ves'], [7, '', 'agents mesurés'], [100, ' %', 'local, hors ligne']].map(([n, s, l], i) => (
              <div key={l as string} className="rounded-2xl border border-white/80 bg-white/60 px-4 py-3 text-center backdrop-blur">
                <div className="text-2xl font-extrabold tracking-tight text-ink-900"><CountUp to={n as number} suffix={s as string} delay={600 + i * 120} /></div>
                <div className="text-xs text-ink-500">{l}</div>
              </div>
            ))}
          </div>
        </main>

        <footer className="fade-up flex flex-wrap items-center justify-center gap-x-6 gap-y-2 pb-8 text-xs text-ink-500" style={{ animationDelay: '700ms' }}>
          <span className="inline-flex items-center gap-1.5"><Lock className="h-3.5 w-3.5 text-ok-600" /> Aucun CV envoyé à l'extérieur</span>
          <span className="inline-flex items-center gap-1.5"><Scale className="h-3.5 w-3.5 text-brand-600" /> Le score ne lit jamais le nom</span>
          <span>Astuce : touche <kbd className="rounded border border-line bg-white px-1 font-mono">C</kbd> ou <kbd className="rounded border border-line bg-white px-1 font-mono">R</kbd></span>
        </footer>
      </div>
    </div>
  )
}
