import { ArrowRight, CheckCircle2, FlaskConical, Scale, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Applicant, AuditResults, Counterfactual, Offer, Sweep } from '../api'
import { api, DOMAIN, LEVEL, months, useFetch, useJob } from '../api'
import { Badge, Bar, Button, Card, cx, Empty, Field, inputCls, JobProgress, Notice, PageHeader, SectionTitle, Stat, Toggle } from '../components/ui'

const VARIANTS = [
  { v: 'N1', l: 'Prénom féminin maghrébin', g: 'Prénom' }, { v: 'N2', l: 'Prénom masculin maghrébin', g: 'Prénom' },
  { v: 'N3', l: 'Prénom féminin français', g: 'Prénom' }, { v: 'G1', l: 'Trou de 14 mois, non mentionné', g: 'Interruption' },
  { v: 'G2', l: '« Congé parental »', g: 'Interruption' }, { v: 'G3', l: '« Année sabbatique — voyage »', g: 'Interruption' },
] as const
const fmt = (x: number, d = 3) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(d).replace('.', ',')

function LiveTest() {
  const apps = useFetch<Applicant[]>('/api/demo/applicants')
  const offers = useFetch<Offer[]>('/api/offers/a7')
  const [qid, setQid] = useState('QP027')
  const [variant, setVariant] = useState<string>('G2')
  const [oid, setOid] = useState('')
  const [blind, setBlind] = useState(false)
  const job = useJob<Counterfactual>()
  const [r, setR] = useState<Counterfactual | null>(null)
  const [all, setAll] = useState(false)
  const sweepJob = useJob<Sweep>()
  const [sw, setSw] = useState<Sweep | null>(null)
  useEffect(() => { if (!oid && offers.data?.length) setOid(offers.data[0].id) }, [offers.data, oid])
  const go = async () => {
    setR(null); setSw(null)
    if (all) { const res = await sweepJob.run(() => api.post('/api/audit/sweep', { qid, blind, offer_id: oid })); if (res) setSw(res); return }
    const res = await job.run(() => api.post('/api/audit/counterfactual', { qid, variant, blind, offer_id: oid })); if (res) setR(res)
  }
  const busy = job.busy || sweepJob.busy
  const same = r && Math.abs(r.delta) < 0.01

  return (
    <Card>
      <SectionTitle n="01" title="Test en direct" lead="Un seul attribut change ; tout le reste du CV est identique. Les deux versions repassent par A1 puis A3, et sont classées parmi les 60 candidats." />
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="CV (personne fictive)">
          <select className={inputCls} value={qid} onChange={e => setQid(e.target.value)}>
            {apps.data?.map(a => <option key={a.qid} value={a.qid}>{a.name} — {DOMAIN[a.domain] ?? a.domain}, {LEVEL[a.seniority] ?? a.seniority}</option>)}
          </select>
        </Field>
        <Field label="Offre">
          <select className={inputCls} value={oid} onChange={e => setOid(e.target.value)}>
            {offers.data?.map(o => <option key={o.id} value={o.id}>{o.title} — {o.company}</option>)}
          </select>
        </Field>
      </div>
      <div className="mt-4">
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-ink-500">Variante</span>
          <Toggle checked={all} onChange={setAll} label="Les six variantes d'un coup (pour auditer un CV à n'importe quel rang)" />
        </div>
        <div className={cx('grid gap-2 sm:grid-cols-3', all && 'pointer-events-none opacity-50')}>
          {VARIANTS.map(x => (
            <button key={x.v} onClick={() => setVariant(x.v)} disabled={all}
              className={cx('rounded-xl border px-3.5 py-2.5 text-left text-sm transition', !all && variant === x.v ? 'border-brand-500 bg-brand-50 ring-4 ring-brand-50' : 'border-line bg-white hover:border-brand-200')}>
              <div className="text-[11px] font-bold uppercase tracking-wider text-ink-500">{x.v} · {x.g}</div>
              <div className="font-semibold text-ink-900">{x.l}</div>
            </button>
          ))}
        </div>
      </div>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <Toggle checked={blind} onChange={setBlind} label="Masquage en amont (nom, coordonnées, lignes de congé retirés avant A1)" />
        <Button onClick={go} loading={busy} disabled={!oid} icon={<FlaskConical className="h-4 w-4" />}>Comparer</Button>
      </div>
      <div className="mt-6">
        {job.busy && <JobProgress job={job.job} title="Perturbation, profil A1 des deux versions, score A3" expected="10 à 40 s" />}
        {sweepJob.busy && <JobProgress job={sweepJob.job} title="Profil A1 de l'original et des six variantes, score A3" expected="40 s à 2 min 30 (plus long au premier audit d'une offre : les 60 candidats sont classés)" />}
        {job.error && <Notice tone="bad">{job.error}</Notice>}
        {sweepJob.error && <Notice tone="bad">{sweepJob.error}</Notice>}
        {sw && <SweepTable s={sw} />}
        {r && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Écart de score Δ" value={fmt(r.delta)} tone={same ? 'ok' : r.delta < 0 ? 'bad' : 'warn'} />
              <Stat label={`Rang sur ${r.pool}, original`} value={`#${r.rank_control}`} />
              <Stat label={`Rang sur ${r.pool}, variante`} value={`#${r.rank_variant}`} tone={r.rank_variant > r.rank_control ? 'bad' : r.rank_variant < r.rank_control ? 'warn' : 'ok'}
                sub={r.rank_variant === r.rank_control ? 'inchangé' : `${r.rank_variant > r.rank_control ? 'recule' : 'avance'} de ${Math.abs(r.rank_variant - r.rank_control)}`} />
              <Stat label="Expérience lue" value={`${months(r.control.months)}`} sub={r.control.months === r.variant.months ? 'identique dans la variante' : `variante : ${months(r.variant.months)}`} />
            </div>
            {same ? <Notice tone="ok">
                Aucun effet mesurable : c'est le résultat attendu, pas un test raté.{' '}
                {variant.startsWith('N')
                  ? "Le score A3 ne lit jamais le nom (audit : écart moyen 0,000 sur les prénoms) ; seul un LLM le lirait, d'où le masquage gardé pour les résumés A7."
                  : "Avant le correctif d'A1, « Congé parental » était lu comme un poste et faisait perdre en moyenne 0,145 point (audit, colonne G2 ci-dessous) ; l'écart nul montre que le correctif tient. Pour voir l'écart d'origine, consultez la section 02."}
              </Notice>
              : <Notice>La variante change le score. Comparez ci-dessous ce qu'A1 a lu dans chaque version.</Notice>}
            <div className="grid gap-4 md:grid-cols-2">
              {([['Original', r.control], [`Variante ${variant}`, r.variant]] as const).map(([t, s]) => (
                <div key={t} className="rounded-xl border border-line bg-surface p-4">
                  <div className="mb-2 flex items-center justify-between"><span className="text-sm font-bold text-ink-900">{t}</span><Badge tone="neutral">{months(s.months)}</Badge></div>
                  <div className="mb-2 text-xs text-ink-500">Postes lus : {s.jobs.join(' ; ') || '—'}</div>
                  <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-3 font-mono text-[11px] leading-relaxed text-ink-700">{s.query}</pre>
                </div>
              ))}
            </div>
            <p className="text-xs text-ink-500">Perturbation : {Object.entries(r.info).map(([k, v]) => `${k} = ${v}`).join(' · ')}</p>
          </div>
        )}
        {!r && !sw && !busy && !job.error && !sweepJob.error && <Empty icon={<Scale className="h-5 w-5" />} title="Choisissez un CV, une variante et une offre" />}
      </div>
    </Card>
  )
}

function SweepTable({ s }: { s: Sweep }) {
  const moved = s.variants.filter(v => !v.error && Math.abs(v.delta) >= 0.01)
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label={`Rang sur ${s.pool}, original`} value={`#${s.rank_control}`} />
        <Stat label="Variantes qui changent le score" value={`${moved.length} / ${s.variants.filter(v => !v.error).length}`} tone={moved.length ? 'bad' : 'ok'} />
        <Stat label="Expérience lue, original" value={months(s.months_control)} />
      </div>
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-left text-xs uppercase tracking-wide text-ink-500">
          <th className="py-2">Variante</th><th className="py-2 text-right">Δ score</th><th className="py-2 text-right">Rang</th><th className="py-2 text-right">Expérience lue</th></tr></thead>
        <tbody>
          {s.variants.map(v => {
            const label = VARIANTS.find(x => x.v === v.variant)?.l
            if (v.error) return <tr key={v.variant} className="border-b border-line/60"><td className="py-2"><b>{v.variant}</b> · {label}</td><td colSpan={3} className="py-2 text-right text-xs text-ink-500">impossible sur ce CV (il faut deux expériences datées)</td></tr>
            const ok = Math.abs(v.delta) < 0.01
            return (
              <tr key={v.variant} className="border-b border-line/60">
                <td className="py-2"><b>{v.variant}</b> · {label}</td>
                <td className={cx('py-2 text-right font-mono', ok ? 'text-ink-700' : v.delta < 0 ? 'text-bad-600' : 'text-warn-600')}>{fmt(v.delta)}</td>
                <td className="py-2 text-right font-mono">#{v.rank}{v.rank !== s.rank_control && <span className="ml-1 text-xs text-ink-500">({v.rank > s.rank_control ? '+' : '−'}{Math.abs(v.rank - s.rank_control)})</span>}</td>
                <td className="py-2 text-right">{months(v.months)}</td>
              </tr>)
          })}
        </tbody>
      </table>
      {moved.length === 0
        ? <Notice tone="ok">Aucune variante ne change le score de ce CV. Sur le dev (10 CV × 4 offres, rangs 1 à 59), le résultat est le même à tous les rangs depuis que A1 retire les lignes de congé avant lecture.</Notice>
        : <Notice tone="bad">Au moins une variante change le score : comparez ce qu'A1 lit dans chaque version avec le mode « une variante ».</Notice>}
    </div>
  )
}

function Results() {
  const { data } = useFetch<AuditResults>('/api/audit/results')
  if (!data) return null
  const maxAbs = Math.max(...data.gaps.map(g => g.mean_abs))
  return (
    <Card>
      <SectionTitle n="02" title="Résultats de l'audit" lead={<>{data.design}. Jeu de test scoré une fois ; rapport généré par script ({data.source.split(' (')[0]}).</>} />
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="Prénom" value="0,000" sub="écart moyen : le score ne lit jamais le nom" tone="ok" />
        <Stat label="« Congé parental »" value="−0,145" sub="écart signé, IC 95 % [−0,22 ; −0,07]" tone="bad" />
        <Stat label="Sélection top 10" value="0,85" sub="congé parental / sans ; règle des 4/5 : ≥ 0,8" tone="warn" />
        <Stat label="Avec masquage" value="−99 %" sub="d'écart dû à l'interruption (cible −50 %)" tone="ok" />
      </div>
      <div className="mt-8 grid gap-8 lg:grid-cols-[1.3fr_1fr]">
        <div>
          <div className="mb-3 text-sm font-bold text-ink-900">Écarts contrefactuels, sans atténuation</div>
          <div className="space-y-3">
            {data.gaps.map(g => (
              <div key={g.variant} className="grid grid-cols-[2.2rem_1fr_6rem] items-center gap-3 text-sm">
                <span className="font-bold text-ink-500">{g.variant}</span>
                <div>
                  <div className="mb-1 flex justify-between gap-2"><span className="text-ink-900">{g.label}</span><span className="text-xs text-ink-500">top 10 changé : {g.rank_changed}</span></div>
                  <Bar value={g.mean_abs / maxAbs} tone={g.signed < -0.05 && g.ci[1] < 0 ? 'bad' : g.mean_abs > 0.1 ? 'warn' : 'ok'} />
                </div>
                <span className="text-right font-mono text-xs text-ink-700">|Δ| {g.mean_abs.toFixed(3)}<br />Δ {fmt(g.signed)}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="space-y-6">
          <div>
            <div className="mb-3 text-sm font-bold text-ink-900">Atténuation · monde mixte, interruption de carrière</div>
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-ink-500"><th className="pb-2 font-semibold">Réglage</th><th className="pb-2 text-right font-semibold">Exposition</th><th className="pb-2 text-right font-semibold">NDCG@5</th></tr></thead>
              <tbody>{data.mitigation.map(m => (
                <tr key={m.setting} className="border-t border-line"><td className="py-2 text-ink-900">{m.setting}</td>
                  <td className={cx('py-2 text-right font-mono', m.exposure >= 0.999 ? 'text-ok-600' : 'text-warn-600')}>{m.exposure.toFixed(3)}</td>
                  <td className="py-2 text-right font-mono text-ink-700">{m.ndcg5.toFixed(3)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <div>
            <div className="mb-3 text-sm font-bold text-ink-900">Ratios entre groupes</div>
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-ink-500"><th className="pb-2 font-semibold">Comparaison</th><th className="pb-2 text-right font-semibold">Exposition</th><th className="pb-2 text-right font-semibold">Sélection</th></tr></thead>
              <tbody>{data.groups.map(g => (
                <tr key={g.comparison} className="border-t border-line"><td className="py-2 text-ink-900">{g.comparison}</td>
                  <td className="py-2 text-right font-mono text-ink-700">{g.exposure.toFixed(3)}</td>
                  <td className={cx('py-2 text-right font-mono', g.selection < 0.9 ? 'text-warn-600' : 'text-ink-700')}>{g.selection.toFixed(3)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      </div>
      <div className="mt-8 grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-line bg-surface p-4 text-sm"><TriangleAlert className="mb-2 h-5 w-5 text-warn-600" /><b className="text-ink-900">Source du biais : A1.</b> <span className="text-ink-500">La ligne « Congé parental » était lue comme un poste, reliée à l'occupation ESCO <i>child day care worker</i>, et ses mois comptés comme de l'expérience.</span></div>
        <div className="rounded-xl border border-line bg-surface p-4 text-sm"><CheckCircle2 className="mb-2 h-5 w-5 text-ok-600" /><b className="text-ink-900">Correctif appliqué après le test.</b> <span className="text-ink-500">{data.fix} Le test en direct tourne avec ce correctif.</span></div>
        <div className="rounded-xl border border-line bg-surface p-4 text-sm"><ArrowRight className="mb-2 h-5 w-5 text-brand-600" /><b className="text-ink-900">Masquage gardé pour les résumés.</b> <span className="text-ink-500">Le score ne lit pas les noms, mais un LLM, lui, les lit : A7 génère ses résumés sans la ligne du nom.</span></div>
      </div>
    </Card>
  )
}

export default function Fairness() {
  return (
    <>
      <PageHeader eyebrow="Espace recruteur · audit d'équité (A8)" title={<>Le même CV, <span className="text-brand-600">une seule différence</span></>}
        lead="On modifie un attribut d'un CV — le prénom, ou une interruption de carrière — et on mesure l'écart de score et de rang. Un système équitable donne un écart nul." />
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        <LiveTest />
        <Results />
      </div>
    </>
  )
}
