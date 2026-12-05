import { ArrowRight, EyeOff, FileText, ListOrdered, PenLine, Sparkles, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import type { DraftResult, Offer, RankingResult, RankRow, RewriteItem, RewriteResult, RewriteSummary, SummaryResult } from '../api'
import { api, CONTRACT, DOMAIN, LEVEL, months, REMOTE, useFetch, useJob } from '../api'
import Fairness from './Fairness'
import {
  Badge, Bar, Button, Card, Chips, cx, Empty, Field, inputCls, JobProgress, Notice, PageHeader, SectionTitle, Segmented, Stat, Toggle,
} from '../components/ui'

const REASON: Record<string, string> = { empty: 'aucune proposition', 'agentic term kept': 'terme genré conservé', 'meaning changed': 'sens modifié', 'language changed': 'langue changée', 'skill lost': 'compétence perdue' }
const FACT: Record<string, string> = { title: 'Intitulé', contract: 'Contrat', city: 'Lieu', skill: 'Compétence' }
const SENIORITY = [['Internship', 'Stage'], ['Entry level', 'Débutant'], ['Associate', 'Junior à confirmé'], ['Mid-Senior level', 'Confirmé à senior'], ['Director', 'Direction']]

function Highlight({ text, terms }: { text: string; terms: string[] }) {
  if (!terms.length) return <>{text}</>
  const re = new RegExp(`(${terms.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  return <>{text.split(re).map((p, i) => i % 2 ? <mark key={i} className="rounded bg-warn-50 px-0.5 text-warn-700">{p}</mark> : p)}</>
}

function OfferText({ text }: { text: string }) {
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-ink-700">
      {text.split('\n').map((l, i) => l.startsWith('- ') ? <div key={i} className="flex gap-2 pl-1"><span className="text-brand-600">•</span><span>{l.slice(2)}</span></div>
        : l.trim() ? <p key={i} className={cx(i === 0 && 'text-lg font-bold text-ink-900', /^(Vos missions|Votre profil|Conditions|Your missions|Your profile)$/.test(l) && 'pt-3 text-xs font-bold uppercase tracking-wider text-brand-600')}>{l}</p> : null)}
    </div>
  )
}

function RewriteView({ items, summary, finalText, label }: { items: RewriteItem[]; summary: RewriteSummary; finalText: string; label: string }) {
  const acc = items.filter(i => i.accepted).length
  const dd = summary.after.density - summary.before.density
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Termes « agentiques »" value={`${summary.before.agentic} → ${summary.after.agentic}`} tone={summary.after.agentic < summary.before.agentic ? 'ok' : undefined} />
        <Stat label="Densité / 1 000 mots" value={summary.after.density.toFixed(1)} sub={`${dd <= 0 ? '' : '+'}${dd.toFixed(1)} par rapport à l'original`} tone={dd < 0 ? 'ok' : undefined} />
        <Stat label="Propositions acceptées" value={`${acc} / ${items.length}`} sub="sens, compétences et langue contrôlés" />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-line bg-surface p-5">
          <div className="mb-3 text-xs font-bold uppercase tracking-wider text-ink-500">{label}</div>
          <OfferText text={finalText} />
        </div>
        <div>
          <div className="mb-3 text-xs font-bold uppercase tracking-wider text-ink-500">Phrase par phrase</div>
          {!items.length && <Notice tone="ok">Aucun terme genré détecté : rien à réécrire.</Notice>}
          <div className="space-y-3">
            {items.map((it, i) => (
              <div key={i} className="rounded-xl border border-line bg-white p-4 text-sm">
                <div className="text-ink-500 line-through decoration-bad-600/50"><Highlight text={it.original} terms={it.terms} /></div>
                <div className={cx('mt-1.5', it.accepted ? 'text-ok-700' : 'text-ink-500')}>{it.proposal || '—'}</div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {it.accepted ? <Badge tone="ok">acceptée</Badge> : <Badge tone="bad">refusée : {it.reasons.map(r => REASON[r.split(':')[0]] ?? r).join(', ')}</Badge>}
                  {it.p_fwd !== null && <Badge tone="neutral">NLI {it.p_fwd.toFixed(2)}</Badge>}
                  <Chips items={it.terms} tone="warn" />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- A6

function Writer({ onUse }: { onUse: (id: string, title: string) => void }) {
  const [mode, setMode] = useState<'brief' | 'rewrite'>('brief')
  const [b, setB] = useState({ title: 'Data Engineer', language: 'fr', contract: 'CDI', city: 'Tunis', remote: 'hybride', seniority: 'Entry level', skills: 'Python, SQL, Apache Airflow, Spark, Docker', company: 'Votre entreprise', description: '' })
  const set = (k: string) => (e: { target: { value: string } }) => setB({ ...b, [k]: e.target.value })
  const draft = useJob<DraftResult>()
  const [d, setD] = useState<DraftResult | null>(null)
  const offers = useFetch<Offer[]>('/api/offers/a7')
  const [src, setSrc] = useState('')
  const [text, setText] = useState('')
  const [lang, setLang] = useState<'fr' | 'en'>('fr')
  const rw = useJob<RewriteResult>()
  const [r, setR] = useState<RewriteResult | null>(null)

  useEffect(() => {
    if (!src) return
    api.get<Offer>(`/api/offers/${src}`).then(o => { setText(o.description ?? ''); setLang(o.language === 'en' ? 'en' : 'fr') })
  }, [src])

  const runDraft = async () => {
    setD(null)
    const res = await draft.run(() => api.post('/api/offers/draft', { ...b, skills: b.skills.split(',').map(s => s.trim()).filter(Boolean).slice(0, 5) }))
    if (res) setD(res)
  }
  const runRewrite = async () => { setR(null); const res = await rw.run(() => api.post('/api/offers/rewrite', { text, lang })); if (res) setR(res) }

  return (
    <Card>
      <SectionTitle n="01" title="Rédiger une offre inclusive" lead="A6 rédige depuis un brief, puis réécrit les phrases aux termes genrés ; une proposition n'est gardée que si le sens, les compétences et la langue sont conservés."
        right={<Segmented value={mode} onChange={setMode} options={[{ value: 'brief', label: 'Depuis un brief' }, { value: 'rewrite', label: 'Réécrire une offre' }]} />} />
      {mode === 'brief' ? (
        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-3">
            <Field label="Intitulé du poste"><input className={inputCls} value={b.title} onChange={set('title')} /></Field>
            <Field label="Langue"><select className={inputCls} value={b.language} onChange={set('language')}><option value="fr">Français</option><option value="en">Anglais</option></select></Field>
            <Field label="Contrat"><select className={inputCls} value={b.contract} onChange={set('contract')}>{['CDI', 'CDD', 'STAGE', 'FREELANCE'].map(c => <option key={c} value={c}>{CONTRACT[c]}</option>)}</select></Field>
            <Field label="Ville"><input className={inputCls} value={b.city} onChange={set('city')} /></Field>
            <Field label="Mode de travail"><select className={inputCls} value={b.remote} onChange={set('remote')}>{['sur_site', 'hybride', 'teletravail'].map(c => <option key={c} value={c}>{REMOTE[c]}</option>)}</select></Field>
            <Field label="Niveau"><select className={inputCls} value={b.seniority} onChange={set('seniority')}>{SENIORITY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          </div>
          <div className="grid gap-4 md:grid-cols-[2fr_1fr]">
            <Field label="Compétences clés" hint="5 au plus, séparées par des virgules"><input className={inputCls} value={b.skills} onChange={set('skills')} /></Field>
            <Field label="Entreprise" hint="affichage seulement"><input className={inputCls} value={b.company} onChange={set('company')} /></Field>
          </div>
          <Field label="Description du poste (facultatif)" hint="missions, profil, outils, avantages, salaire… A6 reprend ces faits et n'en invente pas d'autres">
            <textarea className={`${inputCls} min-h-[180px] resize-y`} maxLength={6000} value={b.description} onChange={set('description')}
              placeholder="Écrivez ici l'offre complète ou vos notes : A6 la met en forme (accroche, missions, profil, conditions) puis la rend inclusive." />
          </Field>
          <div className="flex justify-end"><Button onClick={runDraft} loading={draft.busy} icon={<PenLine className="h-4 w-4" />}>Rédiger l'offre</Button></div>
          {draft.busy && <JobProgress job={draft.job} title="A6 rédige puis réécrit l'offre" expected="environ 1 min" />}
          {draft.error && <Notice tone="bad">{draft.error}</Notice>}
          {d && (
            <div className="space-y-5 border-t border-line pt-5">
              <div>
                <div className="mb-2 text-xs font-bold uppercase tracking-wider text-ink-500">Faits du brief présents dans l'offre finale</div>
                <div className="flex flex-wrap gap-1.5">{d.facts.map((f, i) => <Badge key={i} tone={f.ok ? 'ok' : 'bad'}>{FACT[f.fact]} : {f.value}</Badge>)}</div>
              </div>
              <RewriteView items={d.items} summary={d.summary} finalText={d.final_text} label="Offre finale, après réécriture" />
              <div className="flex justify-end">
                <Button onClick={() => onUse(d.offer_id, String(d.brief.title))} icon={<ArrowRight className="h-4 w-4" />}>Trier les candidats pour cette offre</Button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-[2fr_1fr]">
            <Field label="Partir d'une offre du corpus (ou collez un texte ci-dessous)">
              <select className={inputCls} value={src} onChange={e => setSrc(e.target.value)}>
                <option value="">—</option>
                {offers.data?.map(o => <option key={o.id} value={o.id}>{o.title} — {o.company}</option>)}
              </select>
            </Field>
            <Field label="Langue"><select className={inputCls} value={lang} onChange={e => setLang(e.target.value as 'fr' | 'en')}><option value="fr">Français</option><option value="en">Anglais</option></select></Field>
          </div>
          <textarea className={cx(inputCls, 'h-56 font-mono text-xs')} value={text} onChange={e => setText(e.target.value)} placeholder="Texte de l'offre" />
          <div className="flex justify-end"><Button onClick={runRewrite} loading={rw.busy} disabled={text.trim().length < 20} icon={<Sparkles className="h-4 w-4" />}>Réécrire de façon inclusive</Button></div>
          {rw.busy && <JobProgress job={rw.job} title="A6 réécrit l'offre" expected="30 s à 2 min" />}
          {rw.error && <Notice tone="bad">{rw.error}</Notice>}
          {r && <div className="border-t border-line pt-5"><RewriteView items={r.items} summary={r.summary} finalText={r.final_text} label="Texte réécrit" /></div>}
        </div>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------- A7

function Applicant({ a, blind, offerId }: { a: RankRow; blind: boolean; offerId: string }) {
  const [open, setOpen] = useState(a.rank <= 3)
  const job = useJob<SummaryResult>()
  const [s, setS] = useState<SummaryResult | null>(null)
  const gap = a.level_gap ?? 0
  const who = blind ? `Candidat·e ${a.qid.slice(2)}` : a.name
  return (
    <div className="rounded-2xl border border-line bg-white">
      <button onClick={() => setOpen(!open)} className="grid w-full grid-cols-[3rem_1fr_auto] items-center gap-4 px-5 py-4 text-left md:grid-cols-[3rem_1.4fr_1fr_9rem_auto]">
        <span className={cx('grid h-10 w-10 place-items-center rounded-xl text-sm font-extrabold', a.rank <= 3 ? 'bg-brand-600 text-white' : 'bg-surface text-ink-700')}>#{a.rank}</span>
        <div className="min-w-0">
          <div className="truncate font-semibold text-ink-900">{who}</div>
          <div className="truncate text-xs text-ink-500">{DOMAIN[a.domain] ?? a.domain} · {LEVEL[a.seniority] ?? a.seniority} · {months(a.months)}</div>
        </div>
        <div className="hidden flex-wrap gap-1.5 md:flex">
          {gap === 0 ? <Badge tone="ok">Niveau adapté</Badge> : <Badge tone="warn">Écart {gap > 0 ? '+' : ''}{gap}</Badge>}
          <Badge tone="brand">{a.matched.length} compétences</Badge>
        </div>
        <div className="hidden md:block"><div className="mb-1 flex justify-between text-xs"><span className="text-ink-500">percentile</span><span className="font-bold text-ink-900">{a.percentile}</span></div><Bar value={a.percentile / 100} tone={a.percentile >= 75 ? 'ok' : 'brand'} /></div>
        <span className="text-xs font-semibold text-brand-600">{open ? 'Moins' : 'Détails'}</span>
      </button>
      {open && (
        <div className="border-t border-line px-5 py-4">
          <div className="grid gap-4 md:grid-cols-[1fr_auto]">
            <div>
              <div className="mb-1 text-xs font-semibold text-ink-500">Compétences de l'offre présentes</div>
              <Chips items={a.matched} tone="ok" max={14} />
              {a.missing.length > 0 && <><div className="mb-1 mt-2 text-xs font-semibold text-ink-500">Requises, absentes du CV</div><Chips items={a.missing} tone="bad" max={8} /></>}
            </div>
            {a.rank <= 5 && !s && <Button variant="secondary" size="sm" loading={job.busy} onClick={async () => { const r = await job.run(() => api.post('/api/summaries', { qid: a.qid, offer_id: offerId })); if (r) setS(r) }} icon={<FileText className="h-3.5 w-3.5" />}>Résumé vérifié</Button>}
          </div>
          {job.busy && <div className="mt-3"><JobProgress job={job.job} title="Résumé de la candidature, sans le nom" expected="30 à 60 s" /></div>}
          {job.error && <div className="mt-3"><Notice tone="bad">{job.error}</Notice></div>}
          {s && (
            <div className="mt-4 rounded-xl border border-brand-100 bg-brand-50/50 p-4 text-sm">
              <div className="mb-1 text-xs font-bold uppercase tracking-wider text-brand-600">Résumé vérifié</div>
              <p className="text-ink-700">{s.summary || 'Aucune phrase étayée : le vérificateur a tout retiré.'}</p>
              <div className="mt-2 text-xs text-ink-500">{s.units.filter(u => u.supported).length} / {s.units.length} phrases gardées par le vérificateur NLI · le nom n'a jamais été montré au modèle</div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Ranking({ custom }: { custom: { id: string; title: string } | null }) {
  const offers = useFetch<Offer[]>('/api/offers/a7')
  const [oid, setOid] = useState('')
  const [blind, setBlind] = useState(true)
  const [top, setTop] = useState(10)
  const job = useJob<RankingResult>()
  const [res, setRes] = useState<RankingResult | null>(null)
  useEffect(() => { if (custom) setOid(custom.id) }, [custom])
  useEffect(() => { if (!oid && offers.data?.length) setOid(offers.data[0].id) }, [offers.data, oid])
  useEffect(() => { setRes(null); job.reset() }, [oid])  // eslint-disable-line react-hooks/exhaustive-deps
  const go = async () => { const r = await job.run(() => api.post('/api/rankings', { offer_id: oid })); if (r) setRes(r) }

  return (
    <Card>
      <SectionTitle n="02" title="Trier les candidats" lead="A7 classe les 60 CV synthétiques de l'évaluation (personnes fictives) avec le moteur A3 gelé, explique chaque rang et résume les cinq premiers." />
      <div className="grid gap-4 md:grid-cols-[1fr_auto_auto] md:items-end">
        <Field label="Offre">
          <select className={inputCls} value={oid} onChange={e => setOid(e.target.value)}>
            {custom && <option value={custom.id}>★ Offre rédigée : {custom.title}</option>}
            {offers.data?.map(o => <option key={o.id} value={o.id}>{o.title} — {o.company}</option>)}
          </select>
        </Field>
        <div className="pb-2"><Toggle checked={blind} onChange={setBlind} label="CV anonymes" /></div>
        <Button onClick={go} loading={job.busy} disabled={!oid} icon={<ListOrdered className="h-4 w-4" />}>Classer les 60 candidats</Button>
      </div>
      {blind && <p className="mt-3 flex items-center gap-1.5 text-xs text-ink-500"><EyeOff className="h-3.5 w-3.5" />Noms masqués à l'écran. Le score A3 ne lit jamais le nom ni les coordonnées ; les résumés sont générés sans la ligne du nom.</p>}
      <div className="mt-6 space-y-3">
        {job.busy && <JobProgress job={job.job} title="A7 classe les candidats" expected="environ 30 s" />}
        {job.error && <Notice tone="bad">{job.error}</Notice>}
        {!res && !job.busy && <Empty icon={<Users className="h-5 w-5" />} title="Choisissez une offre et lancez le classement" />}
        {res && (
          <>
            {res.applicants.slice(0, top).map(a => <Applicant key={a.qid} a={a} blind={blind} offerId={oid} />)}
            <div className="flex items-center justify-between pt-2">
              <p className="max-w-2xl text-xs text-ink-500">Sur le test A7, ce classement a un NDCG@5 de 0,63 et un ρ de Spearman de 0,33 contre les notes de référence : une aide au tri, pas une décision.</p>
              {top < res.applicants.length && <Button variant="ghost" size="sm" onClick={() => setTop(top + 10)}>Afficher 10 de plus</Button>}
            </div>
          </>
        )}
      </div>
    </Card>
  )
}

export default function Recruiter() {
  const { tab = 'offre' } = useParams()
  const nav = useNavigate()
  const [custom, setCustom] = useState<{ id: string; title: string } | null>(null)
  const work = tab === 'offre' || tab === 'tri'
  return (
    <>
      {/* the three tools stay mounted, so results survive switching between them */}
      <div className={cx(!work && 'hidden')}>
        <PageHeader eyebrow="Espace recruteur" title={<>Une offre <span className="text-brand-600">inclusive</span>, un tri <span className="text-brand-600">expliqué</span></>}
          lead="Rédigez l'offre depuis un brief ou réécrivez une offre existante, puis classez les candidats avec, pour chacun, ce qui correspond et ce qui manque.">
          <div className="mt-6"><Segmented value={tab === 'tri' ? 'tri' : 'offre'} onChange={v => nav(`/recruteur/${v}`)}
            options={[{ value: 'offre', label: "01 · Rédiger l'offre (A6)" }, { value: 'tri', label: '02 · Trier les candidats (A7)' }]} /></div>
        </PageHeader>
        <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
          <div className={cx(tab !== 'offre' && 'hidden')}><Writer onUse={(id, title) => { setCustom({ id, title }); nav('/recruteur/tri') }} /></div>
          <div className={cx(tab !== 'tri' && 'hidden')}><Ranking custom={custom} /></div>
        </div>
      </div>
      <div className={cx(tab !== 'equite' && 'hidden')}><Fairness /></div>
    </>
  )
}
