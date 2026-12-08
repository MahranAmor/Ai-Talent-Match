import { Briefcase, Copy, Download, ExternalLink, FileText, GraduationCap, History, RefreshCw, Search, Send, Sparkles, Upload, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Applicant, ApplicationResult, LiveCounts, Offer, ProfileItem, ProfileResult, ScoreRow, SearchHit, Unit } from '../api'
import { api, CONTRACT, DOMAIN, LEVEL, months, REMOTE, useFetch, useJob, ym } from '../api'
import {
  Badge, Button, Card, Chips, cx, Empty, Field, inputCls, JobProgress, MultiChips, Notice, PageHeader, ScoreRing,
  SectionTitle, Segmented, Stat, Stepper,
} from '../components/ui'

const TIERS = [
  { key: 'demontre', label: 'Démontrées', hint: 'dans une expérience datée, un diplôme ou avec un résultat chiffré', tone: 'ok' as const },
  { key: 'pratique', label: 'Pratiquées', hint: 'dans un projet ou une formation', tone: 'brand' as const },
  { key: 'declare', label: 'Déclarées', hint: 'citées seulement dans une liste', tone: 'neutral' as const },
]
const COUNTRIES = [{ value: 'Tunisia', label: 'Tunisie' }, { value: 'France', label: 'France' }, { value: 'Canada', label: 'Canada' }]
const CONTRACTS = ['CDI', 'CDD', 'STAGE', 'FREELANCE'].map(v => ({ value: v, label: CONTRACT[v] }))
const REMOTES = ['sur_site', 'hybride', 'teletravail'].map(v => ({ value: v, label: REMOTE[v] }))
const SECTION = { resume: 'Résumé', experience: 'Expériences', lettre: 'Lettre' } as const

// ---------------------------------------------------------------- 01 CV

function CvPicker({ onProfile }: { onProfile: (p: ProfileResult) => void }) {
  const apps = useFetch<Applicant[]>('/api/demo/applicants')
  const [mode, setMode] = useState<'demo' | 'upload' | 'saved'>('demo')
  const [consent, setConsent] = useState(false)
  const [saved, setSaved] = useState<ProfileItem[]>([])
  const [pick, setPick] = useState('')
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const refresh = () => api.get<ProfileItem[]>('/api/profiles').then(r => { setSaved(r); if (r.length && !pick) setPick(r[0].profile_id) }).catch(() => {})
  useEffect(() => { refresh() }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  const [qid, setQid] = useState('QP027')
  const [file, setFile] = useState<File | null>(null)
  const [student, setStudent] = useState(false)
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const job = useJob<ProfileResult>()

  const go = async () => {
    const fd = new FormData()
    if (mode === 'demo') fd.append('qid', qid)
    else if (file) { fd.append('file', file); fd.append('student', String(student)); fd.append('consent', String(consent)) }
    const r = await job.run(() => api.form('/api/profiles', fd))
    if (r) { onProfile(r); refresh() }
  }
  const open = async () => {
    setLoadErr(null)
    try { onProfile(await api.get<ProfileResult>(`/api/profiles/${pick}`)) } catch (e) { setLoadErr(e instanceof Error ? e.message : String(e)) }
  }
  const a = apps.data?.find(x => x.qid === qid)

  return (
    <Card>
      <SectionTitle n="01" title="Votre CV" lead="A1 le lit en cinq étapes : extraction, sections, entités, codage ESCO, profil."
        right={<Segmented value={mode} onChange={setMode} options={[{ value: 'demo', label: 'CV de démonstration' }, { value: 'upload', label: 'Déposer mon CV' }, ...(saved.length ? [{ value: 'saved' as const, label: `Mes profils (${saved.length})` }] : [])]} />} />
      {mode === 'saved' ? (
        <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-end">
          <Field label="Profil déjà analysé" hint="gardé 6 mois au plus ; à supprimer dans « Mes données »">
            <select className={inputCls} value={pick} onChange={e => setPick(e.target.value)}>
              {saved.map(p => <option key={p.profile_id} value={p.profile_id}>{p.source === 'upload' ? p.filename : `Démo : ${p.name ?? p.qid}`} — {new Date(p.created).toLocaleDateString('fr-FR')}</option>)}
            </select>
          </Field>
          <Button onClick={open} disabled={!pick} icon={<History className="h-4 w-4" />}>Ouvrir</Button>
          {loadErr && <div className="md:col-span-2"><Notice tone="bad">{loadErr}</Notice></div>}
        </div>
      ) : mode === 'demo' ? (
        <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-end">
          <Field label="Candidat·e fictif·ve" hint={a ? `${DOMAIN[a.domain] ?? a.domain} · ${LEVEL[a.seniority] ?? a.seniority} · CV en ${a.lang === 'fr' ? 'français' : 'anglais'}${a.student ? ' · cherche un stage' : ''}` : undefined}>
            <select className={inputCls} value={qid} onChange={e => setQid(e.target.value)}>
              {apps.data?.map(x => <option key={x.qid} value={x.qid}>{x.name} — {DOMAIN[x.domain] ?? x.domain}, {LEVEL[x.seniority] ?? x.seniority}</option>)}
            </select>
          </Field>
          <Button onClick={go} loading={job.busy} icon={<Sparkles className="h-4 w-4" />}>Analyser ce CV</Button>
        </div>
      ) : (
        <div className="space-y-4">
          <div onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
            onDrop={e => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) setFile(f) }}
            onClick={() => input.current?.click()}
            className={cx('grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition',
              drag ? 'border-brand-500 bg-brand-50' : 'border-line bg-surface hover:border-brand-200')}>
            <Upload className="h-7 w-7 text-brand-600" />
            <div className="mt-2 font-semibold text-ink-900">{file ? file.name : 'Glissez votre CV ici ou cliquez pour choisir'}</div>
            <div className="mt-1 text-sm text-ink-500">PDF ou DOCX natif, une colonne, 10 Mo au plus</div>
            <input ref={input} type="file" accept=".pdf,.docx" className="hidden" onChange={e => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <label className="inline-flex items-center gap-2 text-sm font-medium text-ink-700">
            <input type="checkbox" checked={student} onChange={e => setStudent(e.target.checked)} className="h-4 w-4 accent-brand-600" />
            Je cherche un stage
          </label>
          <label className="flex items-start gap-2 rounded-xl border border-line bg-surface p-3 text-sm text-ink-700">
            <input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} className="mt-0.5 h-4 w-4 shrink-0 accent-brand-600" />
            <span>J'accepte que mon CV soit conservé sur cette machine, 6 mois au plus, pour construire mon profil et l'envoyer aux recruteurs des offres
              auxquelles je candidate. Je peux le supprimer à tout moment dans « Mes données ». Rien n'est envoyé à un service extérieur.</span>
          </label>
          <div className="flex justify-end">
            <Button onClick={go} loading={job.busy} disabled={!file || !consent} icon={<Sparkles className="h-4 w-4" />}>Analyser mon CV</Button>
          </div>
        </div>
      )}
      {job.busy && <div className="mt-5"><JobProgress job={job.job} title="A1 analyse le CV" expected="5 à 35 s" /></div>}
      {job.error && <div className="mt-5"><Notice tone="bad">Ce CV n'a pas pu être lu : {job.error}</Notice></div>}
    </Card>
  )
}

function ProfileView({ r }: { r: ProfileResult }) {
  const p = r.profile
  const initials = (p.name ?? '?').split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase()
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-4">
        <div className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-600 text-lg font-bold text-white">{initials}</div>
        <div className="flex-1">
          <div className="text-xl font-bold text-ink-900">{p.name ?? 'Nom non trouvé'}</div>
          <div className="text-sm text-ink-500">{[p.city, p.email, ...Object.keys(p.links)].filter(Boolean).join(' · ')}</div>
        </div>
        <Badge tone="brand">Profil {r.lang.toUpperCase()} · {p.pipeline.split('+').pop()}</Badge>
      </div>
      <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Expérience" value={months(p.months_work)} sub="hors stages, périodes fusionnées" />
        <Stat label="Stages" value={months(p.months_internship)} />
        <Stat label="Compétences" value={p.skills.length} sub={`${p.skills.filter(s => s.tier === 'demontre').length} démontrées`} />
        <Stat label="Langues" value={p.languages.length || '—'} />
      </div>
      <div className="mt-6 grid gap-8 lg:grid-cols-[1.1fr_1fr]">
        <div>
          <div className="mb-3 flex items-center gap-2 text-sm font-bold text-ink-900"><Briefcase className="h-4 w-4 text-brand-600" /> Expériences</div>
          <ol className="relative space-y-4 border-l border-line pl-5">
            {p.experiences.map((x, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[26px] top-1.5 h-3 w-3 rounded-full border-2 border-white bg-brand-600 ring-2 ring-brand-100" />
                <div className="font-semibold text-ink-900">{x.title}{x.employer && <span className="font-normal text-ink-500"> · {x.employer}</span>}</div>
                <div className="text-xs text-ink-500">{ym(x.start)} – {x.ongoing ? "aujourd'hui" : ym(x.end)}</div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {x.esco && <Badge tone="brand">ESCO : {x.esco}{x.isco ? ` · ISCO ${x.isco}` : ''}</Badge>}
                  {x.internship && <Badge tone="warn">stage</Badge>}
                </div>
              </li>
            ))}
            {!p.experiences.length && <li className="text-sm text-ink-500">Aucune expérience trouvée.</li>}
          </ol>
          {p.education.length > 0 && (
            <>
              <div className="mb-3 mt-6 flex items-center gap-2 text-sm font-bold text-ink-900"><GraduationCap className="h-4 w-4 text-brand-600" /> Formation</div>
              <ul className="space-y-2">
                {p.education.map((f, i) => (
                  <li key={i} className="text-sm"><span className="font-semibold text-ink-900">{f.degree}</span>
                    {f.school && <span className="text-ink-500"> · {f.school}</span>}<span className="text-xs text-ink-500"> ({ym(f.start)} – {ym(f.end)})</span></li>
                ))}
              </ul>
            </>
          )}
        </div>
        <div>
          <div className="mb-3 text-sm font-bold text-ink-900">Compétences, par niveau de preuve</div>
          {TIERS.map(t => {
            const names = p.skills.filter(s => s.tier === t.key).map(s => s.name)
            return names.length ? (
              <div key={t.key} className="mb-4">
                <div className="mb-1.5 text-xs text-ink-500"><span className="font-semibold text-ink-700">{t.label} ({names.length})</span> · {t.hint}</div>
                <Chips items={names} tone={t.tone} max={20} />
              </div>
            ) : null
          })}
          {p.languages.length > 0 && <div className="mt-2"><Chips items={p.languages.map(l => l.language + (l.level ? ` (${l.level})` : ''))} /></div>}
          <details className="mt-4 rounded-xl border border-line bg-surface p-3 text-sm">
            <summary className="cursor-pointer font-semibold text-ink-700">Requête de recherche envoyée à A2 et A3</summary>
            <pre className="mt-2 whitespace-pre-wrap font-mono text-xs text-ink-700">{p.query}</pre>
          </details>
        </div>
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------- 02-03 offers

function OfferCard({ r, onApply, chosen }: { r: ScoreRow; onApply: () => void; chosen: boolean }) {
  const [open, setOpen] = useState(false)
  const o = r.offer
  const gap = r.level_gap ?? 0
  return (
    <div className={cx('rounded-2xl border bg-white p-5 transition', chosen ? 'border-brand-500 ring-4 ring-brand-50' : 'border-line hover:shadow-card')}>
      <div className="flex flex-wrap items-start gap-5">
        <ScoreRing value={r.percentile} size={80} />
        <div className="min-w-0 flex-1">
          <div className="text-lg font-bold leading-snug text-ink-900">{o.title}</div>
          <div className="text-sm text-ink-500">{[o.company, o.city ?? o.country, CONTRACT[o.contract], REMOTE[o.remote]].filter(Boolean).join(' · ')}</div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {gap === 0 ? <Badge tone="ok">Niveau adapté</Badge> : <Badge tone="warn">Écart de niveau {gap > 0 ? '+' : ''}{gap}</Badge>}
            <Badge tone="brand">{r.matched.length} compétences trouvées</Badge>
            {r.missing.length > 0 && <Badge tone="warn">{r.missing.length} requises manquantes</Badge>}
          </div>
          <div className="mt-3"><Chips items={r.matched} tone="ok" max={10} /><Chips items={r.missing} tone="bad" max={6} /></div>
        </div>
        <div className="flex flex-col gap-2">
          <Button onClick={onApply} icon={<FileText className="h-4 w-4" />}>Rédiger ma candidature</Button>
          <div className="flex gap-2">
            {o.url && <a href={o.url} target="_blank" rel="noreferrer" className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-line px-3 py-2 text-xs font-semibold text-ink-700 hover:bg-surface"><ExternalLink className="h-3.5 w-3.5" />Offre</a>}
            <button onClick={() => setOpen(!open)} className="flex-1 rounded-xl border border-line px-3 py-2 text-xs font-semibold text-ink-700 hover:bg-surface">{open ? 'Masquer' : 'Signaux'}</button>
          </div>
        </div>
      </div>
      {open && (
        <div className="mt-4 grid grid-cols-2 gap-2 border-t border-line pt-4 sm:grid-cols-3 lg:grid-cols-6">
          {Object.entries({ 'Cosinus dense': 'cos_dense', 'Cosinus titres': 'cos_title', 'Creux': 'sparse', 'BM25': 'bm25', 'Reranker': 'rerank', 'Couverture requise': 'skill_cov_req' }).map(([l, k]) => (
            <div key={k} className="rounded-lg bg-surface px-3 py-2"><div className="text-[11px] text-ink-500">{l}</div>
              <div className="font-mono text-sm font-semibold text-ink-900">{r.signals[k]?.toFixed(3) ?? '—'}</div></div>
          ))}
          <div className="col-span-full text-xs text-ink-500">Score A3 brut {r.score.toFixed(3)} (LightGBM lambdarank, 3 graines).</div>
        </div>
      )}
    </div>
  )
}

type RefreshStatus = { auto: boolean; running: boolean; last: { at: string; total: number } | null }

/** Live offers: refresh now, or every day (machine-wide setting), and when it last ran. */
function LiveRefresh({ onDone }: { onDone: () => void }) {
  const [st, setSt] = useState<RefreshStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const job = useJob<RefreshStatus>()
  const load = () => api.get<RefreshStatus>('/api/live/refresh').then(setSt).catch(() => {})
  useEffect(() => { load() }, [])
  const now = async () => {
    setErr(null)
    const r = await job.run(() => api.post('/api/live/refresh', {}))
    if (r) { setSt(r); onDone() }
  }
  const toggle = async (auto: boolean) => {
    try { setSt(await api.put<RefreshStatus>('/api/live/refresh', { auto })) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  const last = st?.last ? new Date(st.last.at).toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }) : null
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-white p-4">
      <div className="text-sm">
        <div className="font-semibold text-ink-900">Offres en direct</div>
        <div className="text-ink-500">{last ? <>Dernière actualisation : {last} · {st?.last?.total} offres</> : <>Jamais actualisées depuis l'application</>}</div>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-ink-700">
          <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={!!st?.auto} onChange={e => toggle(e.target.checked)} />
          Actualiser chaque jour automatiquement
        </label>
        <Button variant="secondary" onClick={now} loading={job.busy || st?.running} icon={<RefreshCw className="h-4 w-4" />}>Actualiser maintenant</Button>
      </div>
      {job.busy && <div className="w-full"><JobProgress job={job.job} title="Recherche d'offres récentes" expected="2 à 6 min" /></div>}
      {(job.error || err) && <div className="w-full"><Notice tone="bad">{job.error ?? err}</Notice></div>}
    </div>
  )
}

function Offers({ profile, onChoose, chosen }: { profile: ProfileResult; onChoose: (r: ScoreRow) => void; chosen: string | null }) {
  const [countries, setCountries] = useState(['Tunisia'])
  const [contracts, setContracts] = useState<string[]>(profile.student ? ['STAGE'] : [])
  const [remote, setRemote] = useState<string[]>([])
  const [k, setK] = useState(6)
  const [searchErr, setSearchErr] = useState<string | null>(null)
  const [source, setSource] = useState<'corpus' | 'tm' | 'live'>('corpus')
  // Results per source, kept for this profile in the browser session: switching tabs or reloading shows them again.
  const cacheKey = `tm-offers-${profile.profile_id}`
  const [cache, setCache] = useState<Record<string, ScoreRow[]>>(() => {
    try { return JSON.parse(sessionStorage.getItem(cacheKey) ?? '{}') } catch { return {} }
  })
  useEffect(() => { try { sessionStorage.setItem(cacheKey, JSON.stringify(cache)) } catch { /* storage full: keep in memory */ } }, [cache, cacheKey])
  const rows = cache[source] ?? null
  const setRows = (r: ScoreRow[] | null, src: string = source) => setCache(c => {
    const n = { ...c }
    if (r === null) delete n[src]; else n[src] = r
    return n
  })
  const [published, setPublished] = useState<Offer[] | null>(null)
  const [live, setLive] = useState<LiveCounts | null>(null)
  const job = useJob<ScoreRow[]>()
  useEffect(() => { api.get<Offer[]>('/api/offers/published').then(setPublished).catch(() => setPublished([])) }, [])
  useEffect(() => { api.get<LiveCounts>('/api/live/offers').then(setLive).catch(() => setLive({ total: 0, sources: [] })) }, [])
  useEffect(() => { job.reset(); setSearchErr(null) }, [source])  // eslint-disable-line react-hooks/exhaustive-deps

  const go = async () => {
    const src = source
    setRows(null, src); setSearchErr(null)
    try {
      const ids = source === 'tm' ? (published ?? []).slice(0, 20).map(o => o.id)
        : source === 'live' ? (await api.post<{ offer: Offer }[]>('/api/live/search', { profile_id: profile.profile_id, k })).map(h => h.offer.id)
        : (await api.post<SearchHit[]>('/api/search', { profile_id: profile.profile_id, countries, contracts, remote, k })).map(h => h.offer.id)
      if (!ids.length) { setRows([], src); return }
      const r = await job.run(() => api.post('/api/score', { profile_id: profile.profile_id, offer_ids: ids }))
      if (r) setRows(r, src)
    } catch (e) { setSearchErr(e instanceof Error ? e.message : String(e)) }
  }

  return (
    <Card>
      <SectionTitle n="02" title="Les offres qui vous correspondent"
        lead={source === 'live' ? "BGE-M3 pré-sélectionne parmi les offres importées, A3 score chacune (BGE-M3, reranker, compétences, niveau, LightGBM)."
          : source === 'tm' ? "Les offres publiées par les recruteurs de TalentMatch, scorées par A3 (BGE-M3, reranker, compétences, niveau, LightGBM)."
          : "A2 pré-sélectionne parmi 600 offres (BM25 + e5-esco + niveau), A3 score chacune (BGE-M3, reranker, compétences, niveau, LightGBM)."}
        right={<Segmented value={source} onChange={setSource} options={[{ value: 'corpus', label: 'Offres du corpus' }, { value: 'tm', label: `Offres TalentMatch (${published?.length ?? 0})` },
          { value: 'live', label: `Autres sources (${live?.total ?? 0})` }]} />} />
      {source === 'live' ? (<>
        <LiveRefresh onDone={() => api.get<LiveCounts>('/api/live/offers').then(setLive).catch(() => {})} />
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-4">
          <p className="max-w-2xl text-sm text-ink-700">
            {live?.total
              ? <>Offres importées hors du corpus d'évaluation ({live.sources.map(x => `${x.label} : ${x.n}`).join(' · ')}). BGE-M3 en garde les plus proches de votre profil, puis A3 les score. Pour postuler, suivez le lien de l'offre.</>
              : <>Aucune offre importée pour l'instant : cliquez sur « Actualiser maintenant », ou importez un export Apify LinkedIn, un livre de PFE ou l'API France Travail en ligne de commande (voir README).</>}
          </p>
          <div className="flex items-end gap-2">
            <Field label="Offres"><select className={cx(inputCls, 'w-20')} value={k} onChange={e => setK(Number(e.target.value))}>{[3, 6, 8, 10, 15].map(n => <option key={n}>{n}</option>)}</select></Field>
            <Button onClick={go} loading={job.busy} disabled={!live?.total} icon={<Search className="h-4 w-4" />}>Rechercher</Button>
          </div>
        </div>
      </>) : source === 'tm' ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-4">
          <p className="text-sm text-ink-700">Offres publiées par les recruteurs de TalentMatch : vous pouvez leur <b>envoyer</b> votre candidature vérifiée.</p>
          <Button onClick={go} loading={job.busy} disabled={!published?.length} icon={<Search className="h-4 w-4" />}>Scorer ces offres</Button>
        </div>
      ) : (
      <div className="grid items-start gap-5 rounded-2xl border border-line bg-surface p-4 md:grid-cols-[auto_auto_auto_1fr]">
        <Field label="Pays"><MultiChips options={COUNTRIES} value={countries} onChange={setCountries} /></Field>
        <Field label="Contrat"><div className="max-w-xs"><MultiChips options={CONTRACTS} value={contracts} onChange={setContracts} /></div></Field>
        <Field label="Mode de travail"><MultiChips options={REMOTES} value={remote} onChange={setRemote} /></Field>
        <div className="flex items-end justify-end gap-2 self-end">
          <Field label="Offres"><select className={cx(inputCls, 'w-20')} value={k} onChange={e => setK(Number(e.target.value))}>{[3, 6, 8, 10, 15].map(n => <option key={n}>{n}</option>)}</select></Field>
          <Button onClick={go} loading={job.busy} icon={<Search className="h-4 w-4" />}>Rechercher</Button>
        </div>
      </div>
      )}
      <div className="mt-6 space-y-4">
        {job.busy && <JobProgress job={job.job} title="A3 score les offres" expected="20 à 40 s" />}
        {(job.error || searchErr) && <Notice tone="bad">{job.error ?? searchErr}</Notice>}
        {rows?.length === 0 && <Empty icon={<Search className="h-5 w-5" />} title="Aucune offre avec ces filtres">Élargissez le pays ou le contrat.</Empty>}
        {rows && rows.length > 0 && (
          <>
            <p className="text-xs text-ink-500">Classées par le score A3. Le cercle est un percentile : la place de ce score parmi les 192 couples (candidat, offre) évalués en A7.</p>
            {rows.map(r => <OfferCard key={r.offer.id} r={r} onApply={() => onChoose(r)} chosen={chosen === r.offer.id} />)}
          </>
        )}
        {!rows && !job.busy && <Empty icon={<Search className="h-5 w-5" />} title="Choisissez vos filtres puis lancez la recherche" />}
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------- 04 application

export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let list: string[] = []
  const flush = () => { if (list.length) { blocks.push(<ul key={blocks.length} className="mb-4 list-disc space-y-1.5 pl-5">{list.map((l, i) => <li key={i}>{l}</li>)}</ul>); list = [] } }
  for (const line of text.split('\n')) {
    if (line.startsWith('## ')) { flush(); blocks.push(<h3 key={blocks.length} className="mb-2 mt-5 text-sm font-bold uppercase tracking-wider text-brand-600 first:mt-0">{line.slice(3)}</h3>) }
    else if (line.startsWith('- ')) list.push(line.slice(2))
    else if (line.trim()) { flush(); blocks.push(<p key={blocks.length} className="mb-3">{line}</p>) }
    else flush()
  }
  flush()
  return <div className="leading-relaxed text-ink-700">{blocks}</div>
}

function UnitRow({ u }: { u: Unit }) {
  const cls = { kept: 'border-ok-600 bg-white', rewritten: 'border-warn-600 bg-warn-50/60', removed: 'border-bad-600 bg-bad-50/60', fallback: 'border-brand-500 bg-brand-50/50' }[u.status]
  return (
    <div className={cx('rounded-r-xl border-l-4 px-4 py-3', cls)}>
      <div className={cx('text-sm', u.status === 'removed' ? 'text-bad-700 line-through' : 'text-ink-900')}>{u.status === 'removed' ? (u.original ?? u.text) : u.text}</div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-500">
        {u.status === 'kept' && <Badge tone="ok">étayée</Badge>}
        {u.status === 'rewritten' && <Badge tone="warn">réécrite depuis le CV</Badge>}
        {u.status === 'fallback' && <Badge tone="brand">phrase factuelle tirée du profil, vérifiée</Badge>}
        {u.status === 'removed' && <Badge tone="bad">supprimée : non étayée</Badge>}
        {u.p_entail !== null && <span className="font-mono">NLI {u.p_entail.toFixed(2)}</span>}
        {u.qualifiers.length > 0 && <span>qualificatifs absents du CV : {u.qualifiers.join(', ')}</span>}
      </div>
      {u.status === 'rewritten' && u.original && <div className="mt-1 text-xs text-ink-500">Avant : <span className="line-through">{u.original}</span></div>}
      {u.proof.length > 0 && u.status !== 'removed' && <div className="mt-1.5 border-t border-line/70 pt-1.5 text-xs text-ink-500">Preuve : « {u.proof[0].slice(0, 180)} »</div>}
    </div>
  )
}

function ApplicationView({ profile, row }: { profile: ProfileResult; row: ScoreRow }) {
  const job = useJob<ApplicationResult>()
  const [res, setRes] = useState<ApplicationResult | null>(null)
  const [tab, setTab] = useState<'text' | 'check'>('text')
  const [copied, setCopied] = useState(false)
  const [sent, setSent] = useState(false)
  const [sendErr, setSendErr] = useState<string | null>(null)
  const send = async () => {
    if (!res?.application_id || !window.confirm(`Envoyer cette candidature à ${row.offer.company} ? Le recruteur pourra lire le texte et votre profil.`)) return
    setSendErr(null)
    try { await api.post(`/api/applications/${res.application_id}/send`, {}); setSent(true) } catch (e) { setSendErr(e instanceof Error ? e.message : String(e)) }
  }
  const counts = useMemo(() => ({
    kept: res?.units.filter(u => u.status === 'kept' || u.status === 'fallback').length ?? 0,
    rewritten: res?.units.filter(u => u.status === 'rewritten').length ?? 0,
    removed: res?.units.filter(u => u.status === 'removed').length ?? 0,
  }), [res])
  const go = async () => { setRes(null); const r = await job.run(() => api.post('/api/applications', { profile_id: profile.profile_id, offer_id: row.offer.id })); if (r) setRes(r) }
  const download = () => {
    const url = URL.createObjectURL(new Blob([res!.text], { type: 'text/markdown' }))
    Object.assign(document.createElement('a'), { href: url, download: 'candidature.md' }).click()
    URL.revokeObjectURL(url)
  }
  return (
    <Card>
      <SectionTitle n="04" title="Votre candidature" lead={<>Pour <b className="text-ink-900">{row.offer.title}</b> — {row.offer.company}</>}
        right={!res && <Button onClick={go} loading={job.busy} icon={<Sparkles className="h-4 w-4" />}>Générer et vérifier</Button>} />
      {job.busy && <JobProgress job={job.job} title="A4 rédige et vérifie la candidature" expected="2 à 3 min" />}
      {job.error && <Notice tone="bad">{job.error}</Notice>}
      {!res && !job.busy && !job.error && (
        <Empty icon={<FileText className="h-5 w-5" />} title="Résumé, puces d'expérience et lettre de motivation">
          Qwen 2.5 ne voit que les blocs du CV les plus proches de l'offre et cite leur identifiant ; chaque phrase passe ensuite un vérificateur NLI.
        </Empty>
      )}
      {res && (
        <div className="space-y-5">
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Phrases étayées" value={counts.kept} tone="ok" />
            <Stat label="Réécrites depuis le CV" value={counts.rewritten} tone="warn" />
            <Stat label="Supprimées" value={counts.removed} tone={counts.removed ? 'bad' : undefined} sub="non étayées" />
          </div>
          {res.empty_sections.length > 0 && (
            <Notice>Le vérificateur a retiré toutes les phrases de : {res.empty_sections.map(s => SECTION[s as keyof typeof SECTION]).join(', ')}. Aucune n'était étayée par le CV : mieux vaut une section vide qu'un fait inventé. Complétez-la vous-même.</Notice>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Segmented value={tab} onChange={setTab} options={[{ value: 'text', label: 'Texte final' }, { value: 'check', label: 'Contrôle phrase par phrase' }]} />
            <div className="flex gap-2">
              <Button variant="secondary" size="sm" icon={<Copy className="h-3.5 w-3.5" />} onClick={() => { navigator.clipboard.writeText(res.text); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>{copied ? 'Copié' : 'Copier'}</Button>
              <Button variant="secondary" size="sm" icon={<Download className="h-3.5 w-3.5" />} onClick={download}>Télécharger</Button>
            </div>
          </div>
          {tab === 'text' ? (
            <div className="rounded-2xl border border-line bg-surface p-6"><Markdown text={res.text} /></div>
          ) : (
            <div className="space-y-6">
              {(['resume', 'experience', 'lettre'] as const).map(sec => {
                const us = res.units.filter(u => u.section === sec)
                return us.length ? <div key={sec}><div className="mb-2 text-sm font-bold text-ink-900">{SECTION[sec]}</div><div className="space-y-2">{us.map((u, i) => <UnitRow key={i} u={u} />)}</div></div> : null
              })}
            </div>
          )}
          <p className="text-xs text-ink-500">Sur le jeu de test A4, 8,5 % des phrases gardées restaient non étayées : relisez avant d'envoyer.</p>
          {res.can_send ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-brand-100 bg-brand-50/50 p-4">
              <span className="text-sm text-ink-700">{sent ? 'Candidature envoyée : le recruteur la verra dans son tri. Vous pouvez la retirer dans « Mes données ».' : 'Offre publiée sur TalentMatch : vous pouvez envoyer cette candidature au recruteur.'}</span>
              {!sent && <Button onClick={send} icon={<Send className="h-4 w-4" />}>Envoyer au recruteur</Button>}
              {sendErr && <Notice tone="bad">{sendErr}</Notice>}
            </div>
          ) : res.offer.url ? (
            <p className="text-xs text-ink-500">Offre externe : copiez ou téléchargez la candidature, puis postulez sur <a className="font-semibold text-brand-600 underline" href={res.offer.url} target="_blank" rel="noreferrer">la page de l'offre</a>.</p>
          ) : null}
        </div>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------- page

export default function Candidate() {
  const [profile, setProfile] = useState<ProfileResult | null>(null)
  const [chosen, setChosen] = useState<ScoreRow | null>(null)
  const step = chosen ? 3 : profile ? 1 : 0
  return (
    <>
      <PageHeader eyebrow="Espace candidat" title={<>De votre CV à une candidature <span className="text-brand-600">vérifiée</span></>}
        lead="Choisissez un CV de démonstration ou déposez le vôtre : profil, offres classées, écart de compétences, puis une candidature dont chaque phrase est contrôlée.">
        <div className="mt-6"><Stepper steps={['Profil · A1', 'Offres · A2', 'Adéquation · A3', 'Candidature · A4']} current={step} /></div>
      </PageHeader>
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        <div id="cv" className="scroll-mt-20"><CvPicker onProfile={p => { setProfile(p); setChosen(null); setTimeout(() => document.getElementById('profil')?.scrollIntoView({ behavior: 'smooth' }), 80) }} /></div>
        {profile ? (
          <>
            <div id="profil" className="scroll-mt-20"><ProfileView r={profile} /></div>
            <div id="offres" className="scroll-mt-20"><Offers key={profile.profile_id} profile={profile} chosen={chosen?.offer.id ?? null}
              onChoose={r => { setChosen(r); setTimeout(() => document.getElementById('application')?.scrollIntoView({ behavior: 'smooth' }), 50) }} /></div>
            <div id="application" className="scroll-mt-20">{chosen && <ApplicationView key={chosen.offer.id} profile={profile} row={chosen} />}</div>
          </>
        ) : (
          <Empty icon={<UserRound className="h-5 w-5" />} title="Aucun profil pour l'instant">Analysez un CV pour voir le profil, les offres et rédiger une candidature.</Empty>
        )}
      </div>
    </>
  )
}
