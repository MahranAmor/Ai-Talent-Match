import { useCallback, useEffect, useRef, useState } from 'react'

// ---------------------------------------------------------------- types (src/service/api.py)

export type Health = { gpu: string; ollama: boolean; queue: number; offers: number }
export type Applicant = { qid: string; name: string; lang: string; student: boolean; domain: string; seniority: string; months: number | null }
export type Offer = {
  id: string; title: string; company: string; city: string | null; country: string | null; contract: string
  remote: string; language: string; seniority: string | null; url: string; posted_on: string | null; description?: string
  source?: string; published?: boolean; created?: string; applications?: number
}
export type Experience = {
  title: string; esco: string | null; isco: string | null; employer: string | null; start: string | null
  end: string | null; ongoing: boolean; internship: boolean; seniority: string | null
}
export type Skill = { name: string; raw: string; esco_uri: string | null; tier: 'demontre' | 'pratique' | 'declare'; months: number | null }
export type Profile = {
  name: string | null; email: string | null; phone: string | null; city: string | null; links: Record<string, string>
  months_work: number | null; months_internship: number | null; experiences: Experience[]
  education: { degree: string; school: string | null; start: string | null; end: string | null }[]
  skills: Skill[]; languages: { language: string; level: string | null }[]; query: string; pipeline: string
}
export type ProfileResult = { profile_id: string; student: boolean; lang: string; source?: string; profile: Profile }
export type ProfileItem = { profile_id: string; source: 'upload' | 'demo'; filename: string | null; qid: string | null; student: boolean; lang: string; created: string; name: string | null }
export type SearchHit = { rank: number; a2_score: number; offer: Offer }
export type ScoreRow = {
  offer: Offer; score: number; percentile: number; matched: string[]; missing: string[]
  level_gap: number | null; years_gap: number | null; signals: Record<string, number | null>
}
export type Unit = {
  section: 'resume' | 'experience' | 'lettre'; group: number; text: string; original: string | null
  status: 'kept' | 'rewritten' | 'removed' | 'fallback'; p_entail: number | null; qualifiers: string[]; proof: string[]
}
export type ApplicationResult = {
  offer: Offer; lang: string; text: string; units: Unit[]; empty_sections: string[]; seconds: number
  application_id?: string; can_send?: boolean; status?: 'draft' | 'sent'
}
export type MyApplication = { id: string; offer: string; status: 'draft' | 'sent'; created: string; sent: string | null; offer_title: string; company: string }
export type MyData = {
  user: { id: string; email: string; name: string; role: string }; retention_days: number
  cvs: { id: string; filename: string; uploaded: string; consent: string }[]; profiles: number; applications: number; offers: number
}
export type RewriteItem = {
  line: number; pos: number; original: string; proposal: string; terms: string[]; terms_after?: string[]
  accepted: boolean; reasons: string[]; p_fwd: number | null; p_back: number | null
  first_proposal?: string | null; forced?: boolean   // forced: kept by the recruiter after a refusal
}
export type Density = { agentic: number; communal: number; score: number | null; density: number }
export type RewriteSummary = { before: Density; after: Density; words_before: number; words_after: number }
export type RewriteResult = { original: string; final_text: string; items: RewriteItem[]; summary: RewriteSummary }
export type DraftResult = {
  offer_id: string; brief: Record<string, unknown>; draft_text: string; final_text: string
  facts: { fact: string; value: string; ok: boolean }[]; items: RewriteItem[]; summary: RewriteSummary
}
export type RankRow = {
  kind: 'demo' | 'real'; application_id: string | null; rank: number; qid: string | null; name: string; domain: string; seniority: string; months: number | null; student: boolean
  score: number; percentile: number; matched: string[]; missing: string[]; level_gap: number | null
}
export type RankingResult = { offer: Offer; blind: boolean; demo: boolean; applicants: RankRow[] }
export type SummaryResult = { qid: string | null; application_id: string | null; summary: string; units: { text: string; supported: boolean; p_entail: number | null; fallback?: boolean }[] }
export type Side = { months: number | null; query: string; jobs: string[] }
export type Counterfactual = {
  delta: number; score_control: number; score_variant: number; rank_control: number; rank_variant: number
  pool: number; control: Side; variant: Side; info: Record<string, string>
}
export type LiveCounts = { total: number; sources: { source: string; label: string; n: number }[] }
export type Sweep = {
  score_control: number; rank_control: number; pool: number; months_control: number | null
  variants: { variant: string; delta: number; score: number; rank: number; months: number | null; error?: string }[]   // error: the other fields are absent
}
export type AuditResults = {
  source: string; design: string
  gaps: { variant: string; label: string; mean_abs: number; signed: number; ci: [number, number]; rank_changed: string }[]
  groups: { comparison: string; exposure: number; selection: number }[]
  mitigation: { setting: string; exposure: number; ndcg5: number }[]
  target: { metric: string; before: number; after: number; reduction: number; goal: number; met: boolean }
  fix: string
}
export type Job<T> = {
  id: string; kind: string; status: 'queued' | 'running' | 'done' | 'error'; log: { t: number; msg: string }[]
  result: T | null; error: string | null; queue_position: number; started: number | null
}

// ---------------------------------------------------------------- HTTP

/** Called on a 401 (session expired): the auth provider sends the user back to the sign-in page. */
export const onUnauthorized: { fn: (() => void) | null } = { fn: null }

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { credentials: 'same-origin', ...init })
  if (r.status === 401 && !path.startsWith('/api/auth/')) onUnauthorized.fn?.()
  if (!r.ok) {
    let msg: unknown = r.statusText
    try { msg = (await r.json()).detail ?? msg } catch { /* not JSON */ }
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  return r.json() as Promise<T>
}

export const api = {
  get: <T,>(path: string) => http<T>(path),
  post: <T,>(path: string, body: unknown) =>
    http<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  put: <T,>(path: string, body: unknown) =>
    http<T>(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  form: <T,>(path: string, body: FormData) => http<T>(path, { method: 'POST', body }),
  del: <T,>(path: string) => http<T>(path, { method: 'DELETE' }),
}

/** GET once on mount (lists, health). */
export function useFetch<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!path) return
    let live = true
    api.get<T>(path).then(d => live && setData(d)).catch(e => live && setError(String(e.message ?? e)))
    return () => { live = false }
  }, [path])
  return { data, error }
}

/** Start a queued job and poll it every second until it is done. */
export function useJob<T>() {
  const [job, setJob] = useState<Job<T> | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])

  const run = useCallback(async (start: () => Promise<{ job_id: string }>): Promise<T | null> => {
    setError(null); setJob(null); setBusy(true)
    try {
      const { job_id } = await start()
      for (;;) {
        const j = await api.get<Job<T>>(`/api/jobs/${job_id}`)
        if (!alive.current) return null
        setJob(j)
        if (j.status === 'done') { setBusy(false); return j.result }
        if (j.status === 'error') { setBusy(false); setError(j.error ?? 'erreur'); return null }
        await new Promise(r => setTimeout(r, 1000))
      }
    } catch (e) {
      setBusy(false); setError(e instanceof Error ? e.message : String(e)); return null
    }
  }, [])
  const reset = useCallback(() => { setJob(null); setError(null); setBusy(false) }, [])
  return { job, error, busy, run, reset }
}

// ---------------------------------------------------------------- labels

export const CONTRACT: Record<string, string> = { CDI: 'CDI', CDD: 'CDD', STAGE: 'Stage', ALTERNANCE: 'Alternance', FREELANCE: 'Freelance', AUTRE: 'Autre' }
export const REMOTE: Record<string, string> = { sur_site: 'Sur site', hybride: 'Hybride', teletravail: 'Télétravail', inconnu: '' }
export const DOMAIN: Record<string, string> = {
  act: 'Actuariat', ai_ml: 'IA / ML', cv: 'Vision', de: 'Data engineering', dl: 'Deep learning', ds: 'Data science',
  emb: 'Embarqué', net: 'Réseaux / DevOps', sec: 'Sécurité', swe: 'Génie logiciel', tel: 'Télécoms', web: 'Web',
}
export const LEVEL: Record<string, string> = { student: 'Étudiant·e', junior: 'Junior', mid: 'Confirmé·e', senior: 'Senior' }

export function months(m: number | null | undefined): string {
  if (m === null || m === undefined) return '—'
  const y = Math.floor(m / 12), r = m % 12
  if (!y) return `${r} mois`
  return r ? `${y} an${y > 1 ? 's' : ''} ${r} mois` : `${y} an${y > 1 ? 's' : ''}`
}

export function ym(s: string | null): string {
  if (!s) return '?'
  const [y, m] = s.split('-')
  return `${m}/${y}`
}
