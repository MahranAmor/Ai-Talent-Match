import { AlertTriangle, Check, CheckCircle2, Loader2, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useState } from 'react'
import type { Job } from '../api'

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(' ')
}

// ---------------------------------------------------------------- layout blocks

export function Card({ children, className, pad = true }: { children: ReactNode; className?: string; pad?: boolean }) {
  return <div className={cx('rounded-2xl border border-line bg-white shadow-card', pad && 'p-6', className)}>{children}</div>
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full bg-brand-50 px-3 py-1 text-xs font-bold uppercase tracking-wider text-brand-600">
      {children}
    </span>
  )
}

export function PageHeader({ eyebrow, title, lead, children }: { eyebrow: string; title: ReactNode; lead?: ReactNode; children?: ReactNode }) {
  return (
    <div className="hero-bg border-b border-line">
      <div className="mx-auto max-w-6xl px-6 pb-10 pt-12">
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="mt-4 text-4xl font-extrabold tracking-tight text-ink-900 md:text-5xl">{title}</h1>
        {lead && <p className="mt-4 max-w-2xl text-lg leading-relaxed text-ink-500">{lead}</p>}
        {children}
      </div>
    </div>
  )
}

export function SectionTitle({ n, title, lead, right }: { n?: string; title: string; lead?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <div className="flex items-center gap-3">
          {n && <span className="text-sm font-extrabold text-brand-600">{n}</span>}
          <h2 className="text-xl font-bold tracking-tight text-ink-900">{title}</h2>
        </div>
        {lead && <p className="mt-1 text-sm text-ink-500">{lead}</p>}
      </div>
      {right}
    </div>
  )
}

// ---------------------------------------------------------------- controls

type BtnProps = {
  children: ReactNode; onClick?: () => void; variant?: 'primary' | 'secondary' | 'ghost'; disabled?: boolean
  loading?: boolean; icon?: ReactNode; className?: string; type?: 'button' | 'submit'; size?: 'md' | 'sm'
}
export function Button({ children, onClick, variant = 'primary', disabled, loading, icon, className, type = 'button', size = 'md' }: BtnProps) {
  const base = 'inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-100 disabled:cursor-not-allowed disabled:opacity-50'
  const sizes = { md: 'px-4.5 py-2.5 text-sm', sm: 'px-3 py-1.5 text-xs' }
  const variants = {
    primary: 'bg-brand-600 text-white shadow-sm hover:bg-brand-700',
    secondary: 'border border-line bg-white text-ink-900 hover:border-brand-200 hover:bg-brand-50',
    ghost: 'text-brand-600 hover:bg-brand-50',
  }
  return (
    <button type={type} onClick={onClick} disabled={disabled || loading} className={cx(base, sizes[size], variants[variant], className)}>
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </button>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-ink-500">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-ink-500">{hint}</span>}
    </label>
  )
}

export const inputCls =
  'w-full rounded-xl border border-line bg-white px-3.5 py-2.5 text-sm text-ink-900 outline-none transition placeholder:text-ink-300 focus:border-brand-500 focus:ring-4 focus:ring-brand-100'

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" onClick={() => onChange(!checked)} className="inline-flex items-center gap-2.5 text-sm font-medium text-ink-700">
      <span className={cx('relative h-6 w-11 rounded-full transition', checked ? 'bg-brand-600' : 'bg-ink-300/60')}>
        <span className={cx('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition', checked ? 'left-5.5' : 'left-0.5')} />
      </span>
      {label}
    </button>
  )
}

export function Segmented<T extends string>({ value, options, onChange }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-xl border border-line bg-surface p-1">
      {options.map(o => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)}
          className={cx('rounded-lg px-3.5 py-1.5 text-sm font-semibold transition',
            value === o.value ? 'bg-white text-ink-900 shadow-sm' : 'text-ink-500 hover:text-ink-900')}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function MultiChips({ options, value, onChange }: { options: { value: string; label: string }[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map(o => {
        const on = value.includes(o.value)
        return (
          <button key={o.value} type="button" onClick={() => onChange(on ? value.filter(x => x !== o.value) : [...value, o.value])}
            className={cx('inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium transition',
              on ? 'border-brand-600 bg-brand-600 text-white' : 'border-line bg-white text-ink-700 hover:border-brand-200')}>
            {on && <Check className="h-3.5 w-3.5" />}{o.label}
          </button>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------- data display

type Tone = 'ok' | 'warn' | 'bad' | 'brand' | 'neutral'
const tones: Record<Tone, string> = {
  ok: 'bg-ok-50 text-ok-700 border-ok-600/20',
  warn: 'bg-warn-50 text-warn-700 border-warn-600/20',
  bad: 'bg-bad-50 text-bad-700 border-bad-600/20',
  brand: 'bg-brand-50 text-brand-700 border-brand-200',
  neutral: 'bg-white text-ink-700 border-line',
}

export function Badge({ children, tone = 'brand', icon }: { children: ReactNode; tone?: Tone; icon?: ReactNode }) {
  return <span className={cx('inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-xs font-semibold', tones[tone])}>{icon}{children}</span>
}

export function Chips({ items, tone = 'neutral', max }: { items: string[]; tone?: Tone; max?: number }) {
  const shown = max ? items.slice(0, max) : items
  return (
    <>
      {shown.map((s, i) => (
        <span key={s + i} className={cx('mb-1.5 mr-1.5 inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium', tones[tone])}>{s}</span>
      ))}
      {max && items.length > max && <span className="text-xs text-ink-500">+{items.length - max}</span>}
    </>
  )
}

export function ScoreRing({ value, size = 84, label = 'percentile' }: { value: number; size?: number; label?: string }) {
  const r = 38, c = 2 * Math.PI * r
  const col = value >= 75 ? '#12A150' : value >= 45 ? '#2457F5' : '#C27C0E'
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" className="shrink-0">
      <circle cx="50" cy="50" r={r} fill="none" stroke="#EEF1F7" strokeWidth="9" />
      <circle cx="50" cy="50" r={r} fill="none" stroke={col} strokeWidth="9" strokeLinecap="round"
        strokeDasharray={`${(c * value) / 100} ${c}`} transform="rotate(-90 50 50)" />
      <text x="50" y="53" textAnchor="middle" fontSize="26" fontWeight="800" fill="#0B1B3F">{value}</text>
      <text x="50" y="69" textAnchor="middle" fontSize="9.5" fill="#5B6B8C">{label}</text>
    </svg>
  )
}

export function Bar({ value, tone = 'brand' }: { value: number; tone?: 'brand' | 'ok' | 'warn' | 'bad' }) {
  const col = { brand: 'bg-brand-600', ok: 'bg-ok-600', warn: 'bg-warn-600', bad: 'bg-bad-600' }[tone]
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-[#EEF1F7]">
      <div className={cx('h-full rounded-full', col)} style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </div>
  )
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: 'ok' | 'warn' | 'bad' }) {
  const col = tone === 'ok' ? 'text-ok-600' : tone === 'warn' ? 'text-warn-600' : tone === 'bad' ? 'text-bad-600' : 'text-ink-900'
  return (
    <div className="rounded-xl border border-line bg-white px-4 py-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-ink-500">{label}</div>
      <div className={cx('mt-1 text-2xl font-extrabold tracking-tight', col)}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-ink-500">{sub}</div>}
    </div>
  )
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'bad' | 'ok' | 'brand'; children: ReactNode }) {
  const Icon = tone === 'ok' ? CheckCircle2 : tone === 'bad' ? X : AlertTriangle
  const cls = { warn: 'bg-warn-50 text-warn-700 border-warn-600/20', bad: 'bg-bad-50 text-bad-700 border-bad-600/20',
    ok: 'bg-ok-50 text-ok-700 border-ok-600/20', brand: 'bg-brand-50 text-brand-700 border-brand-200' }[tone]
  return (
    <div className={cx('flex gap-3 rounded-xl border px-4 py-3 text-sm', cls)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" /><div>{children}</div>
    </div>
  )
}

export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="grid gap-2 sm:grid-cols-4">
      {steps.map((s, i) => {
        const state = i < current ? 'done' : i === current ? 'on' : 'todo'
        return (
          <li key={s} className={cx('flex items-center gap-3 rounded-xl border bg-white px-3.5 py-2.5 text-sm transition',
            state === 'on' ? 'border-brand-500 ring-4 ring-brand-50' : 'border-line')}>
            <span className={cx('grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold',
              state === 'done' ? 'bg-brand-600 text-white' : state === 'on' ? 'bg-brand-50 text-brand-600' : 'bg-surface text-ink-500')}>
              {state === 'done' ? <Check className="h-3.5 w-3.5" /> : String(i + 1).padStart(2, '0')}
            </span>
            <span className={cx('font-semibold', state === 'todo' ? 'text-ink-500' : 'text-ink-900')}>{s}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** Live view of a queued GPU job: its steps as the agents report them, and the elapsed time. */
export function JobProgress<T>({ job, title, expected }: { job: Job<T> | null; title: string; expected?: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(t) }, [])
  const elapsed = job?.started ? Math.max(0, Math.round(now / 1000 - job.started)) : 0
  return (
    <div className="rounded-2xl border border-brand-200 bg-brand-50/60 p-5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Loader2 className="h-5 w-5 animate-spin text-brand-600" />
          <div>
            <div className="font-semibold text-ink-900">{title}</div>
            <div className="text-xs text-ink-500">
              {job?.status === 'queued' ? `En file d'attente (${job.queue_position} avant)` : `${elapsed} s`}
              {expected && ` · durée habituelle ${expected}`}
            </div>
          </div>
        </div>
        <span className="pulse-dot h-2 w-2 rounded-full bg-brand-600" />
      </div>
      {job && job.log.length > 0 && (
        <ul className="mt-4 space-y-1.5 border-t border-brand-100 pt-3">
          {job.log.map((l, i) => (
            <li key={i} className="flex gap-2 text-sm text-ink-700">
              {i < job.log.length - 1 ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-ok-600" /> : <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-brand-600" />}
              <span>{l.msg}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function Empty({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="grid-dots grid place-items-center rounded-2xl border border-dashed border-line px-6 py-12 text-center">
      <div className="grid h-12 w-12 place-items-center rounded-2xl bg-white text-brand-600 shadow-card">{icon}</div>
      <div className="mt-3 font-semibold text-ink-900">{title}</div>
      {children && <div className="mt-1 max-w-md text-sm text-ink-500">{children}</div>}
    </div>
  )
}
