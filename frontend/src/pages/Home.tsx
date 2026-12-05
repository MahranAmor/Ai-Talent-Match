import { ArrowRight, BadgeCheck, Check, ChevronDown, FileSearch, FileText, Lock, Scale, Sparkles, Users, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Bar, Chips, Eyebrow, ScoreRing, cx } from '../components/ui'

function ProductCard() {
  return (
    <div className="relative">
      <div className="absolute -inset-4 -z-10 rounded-[28px] bg-gradient-to-br from-brand-100/70 via-white to-transparent blur-2xl" />
      <div className="rounded-3xl border border-line bg-white p-6 shadow-lift">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-ink-500">Rapport d'adéquation</span>
          <Badge tone="ok" icon={<BadgeCheck className="h-3.5 w-3.5" />}>Phrases vérifiées</Badge>
        </div>
        <div className="mt-4 flex items-center gap-4">
          <ScoreRing value={94} size={92} />
          <div>
            <div className="text-lg font-bold text-ink-900">Data Engineer — Spark / Airflow</div>
            <div className="text-sm text-ink-500">CDI · Tunis · hybride · niveau junior</div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone="ok">Niveau adapté</Badge><Badge tone="warn">2 compétences à combler</Badge>
            </div>
          </div>
        </div>
        <div className="mt-5 space-y-3 text-sm">
          {[['Compétences requises trouvées', 0.78, '7 / 9'], ['Proximité sémantique (BGE-M3)', 0.64, '0,64'], ['Reranker croisé', 0.71, '0,71']].map(([l, v, r]) => (
            <div key={l as string}>
              <div className="mb-1 flex justify-between"><span className="text-ink-700">{l}</span><span className="text-ink-500">{r}</span></div>
              <Bar value={v as number} />
            </div>
          ))}
        </div>
        <div className="mt-4"><Chips items={['Python', 'SQL', 'Airflow', 'Spark']} tone="ok" /><Chips items={['Kafka', 'dbt']} tone="bad" /></div>
        <div className="mt-4 rounded-xl border border-line bg-surface p-3">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-500">Présélection · CV anonymes</div>
          {[['Candidat·e 027', 96], ['Candidat·e 041', 88], ['Candidat·e 012', 81]].map(([n, p], i) => (
            <div key={n} className="flex items-center gap-3 py-1 text-sm">
              <span className="w-5 font-bold text-ink-500">#{i + 1}</span>
              <span className="flex-1 font-medium text-ink-900">{n}</span>
              <span className="w-24"><Bar value={(p as number) / 100} tone="ok" /></span>
            </div>
          ))}
        </div>
      </div>
      <p className="mt-3 text-center text-xs text-ink-500">Illustration. Les vrais rapports se calculent dans les parcours.</p>
    </div>
  )
}

const CANDIDATE = [
  { n: '01', t: 'Profil', d: "Le CV (PDF ou DOCX) devient un profil codé ESCO ; chaque valeur garde sa position dans le texte.", a: 'A1 · Profileur', i: FileSearch },
  { n: '02', t: 'Offres', d: 'Pré-sélection BM25 + e5-esco + niveau sur 600 offres réelles de Tunisie et de France, avec vos filtres.', a: 'A2 · Recherche', i: Sparkles },
  { n: '03', t: 'Adéquation', d: 'Score LightGBM sur 14 signaux, compétences trouvées et manquantes, écart de niveau.', a: 'A3 · Scoring', i: BadgeCheck },
  { n: '04', t: 'Candidature', d: 'Résumé, puces et lettre ; chaque phrase cite le CV et passe un vérificateur NLI.', a: 'A4 · Rédaction', i: FileText },
]
const RECRUITER = [
  { n: '01', t: 'Offre inclusive', d: 'Rédaction depuis un brief, réécriture des termes genrés sans perdre une compétence.', a: 'A6 · Rédacteur', i: FileText },
  { n: '02', t: 'Tri expliqué', d: 'Classement des candidats, compétences et niveau, résumés vérifiés, CV anonymes.', a: 'A7 · Présélection', i: Users },
  { n: '03', t: 'Audit de biais', d: 'Variantes contrefactuelles (prénom, interruption de carrière) et écart de score mesuré.', a: 'A8 · Équité', i: Scale },
]

const KPIS = [
  { a: 'A4', v: '−75 %', l: 'de phrases non étayées : 34,2 % → 8,5 % (cible ≤ 2 % manquée)' },
  { a: 'A6', v: '97,8 %', l: 'des faits du brief gardés ; −47 % de termes genrés (cible −50 %)' },
  { a: 'A7', v: '0,63', l: 'NDCG@5 du tri, meilleur que cosinus et BM25 ; ρ 0,33 (cible 0,6 manquée)' },
  { a: 'A8', v: '−99 %', l: "d'écart de score dû à une interruption de carrière, avec le masquage (cible −50 %)" },
]

const FAQ = [
  ['Mon CV est-il envoyé quelque part ?', "Non. Le CV est lu dans un dossier temporaire effacé aussitôt, et le profil n'existe qu'en mémoire pendant deux heures. Les modèles (segmentation, NER, BGE-M3, LightGBM, Qwen 2.5 via Ollama) tournent sur cette machine."],
  ['La candidature peut-elle inventer des faits ?', "Le modèle ne voit que des passages du CV et doit citer leur identifiant. Un vérificateur NLI relit chaque phrase : une phrase non étayée est réécrite une fois depuis les preuves, puis supprimée si elle échoue encore. Sur le jeu de test, 8,5 % des phrases gardées restaient non étayées : relisez avant d'envoyer."],
  ['Pourquoi un percentile et pas un pourcentage d\'adéquation ?', "Le modèle A3 est entraîné à ordonner des offres (objectif lambdarank) : son score n'a pas d'unité absolue. Le cercle indique où ce score se place parmi les 192 couples (candidat, offre) évalués en A7."],
  ['Comment le tri évite-t-il les biais ?', "Le score ne lit ni le nom ni les coordonnées : changer le prénom ne change rien (écart 0,000 sur 180 CV). L'audit a trouvé qu'une mention « congé parental » pénalisait le score ; A1 ne lit plus un congé comme un poste, et le masquage en amont supprime 99 % de l'écart."],
  ['Quels CV sont proposés en démonstration ?', "Les 60 CV synthétiques de l'évaluation A7 : des personnes inventées. Vous pouvez déposer votre propre CV (une colonne, PDF ou DOCX natif)."],
]

function Faq() {
  const [open, setOpen] = useState<number | null>(0)
  return (
    <div className="divide-y divide-line rounded-2xl border border-line bg-white">
      {FAQ.map(([q, a], i) => (
        <div key={q}>
          <button className="flex w-full items-center justify-between gap-4 px-6 py-5 text-left" onClick={() => setOpen(open === i ? null : i)}>
            <span className="font-semibold text-ink-900">{q}</span>
            <ChevronDown className={cx('h-5 w-5 shrink-0 text-ink-500 transition', open === i && 'rotate-180')} />
          </button>
          {open === i && <p className="-mt-1 px-6 pb-5 text-sm leading-relaxed text-ink-500">{a}</p>}
        </div>
      ))}
    </div>
  )
}

function Steps({ title, items, cols }: { title: string; items: typeof CANDIDATE; cols: string }) {
  return (
    <div>
      <div className="mb-4 text-xs font-bold uppercase tracking-wider text-ink-500">{title}</div>
      <div className={cx('grid gap-4', cols)}>
        {items.map(s => (
          <div key={s.n + s.t} className="group rounded-2xl border border-line bg-white p-5 transition hover:-translate-y-0.5 hover:shadow-card">
            <div className="flex items-center justify-between">
              <span className="text-2xl font-extrabold text-brand-600">{s.n}</span>
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-50 text-brand-600"><s.i className="h-4.5 w-4.5" /></span>
            </div>
            <div className="mt-3 font-bold text-ink-900">{s.t}</div>
            <p className="mt-1 text-sm leading-relaxed text-ink-500">{s.d}</p>
            <span className="mt-3 inline-block rounded-md bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-600">{s.a}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export default function Home() {
  return (
    <>
      <section className="hero-bg border-b border-line">
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-6 py-16 lg:grid-cols-[1.1fr_1fr] lg:py-20">
          <div>
            <Eyebrow>Copilote de recrutement bidirectionnel</Eyebrow>
            <h1 className="mt-5 text-5xl font-extrabold leading-[1.05] tracking-tight text-ink-900 md:text-6xl">
              Des candidatures <span className="text-brand-600">vraies</span>,<br />des classements <span className="text-brand-600">équitables</span>.
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-500">
              TalentMatch lit un CV, trouve les offres qui lui correspondent, explique l'écart et rédige une candidature
              dont chaque phrase est vérifiée contre le CV. Côté recruteur : une offre inclusive, un tri expliqué et un
              audit de biais mesuré.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/candidat" className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-3 font-semibold text-white shadow-sm transition hover:bg-brand-700">
                Je suis candidat·e <ArrowRight className="h-4 w-4" />
              </Link>
              <Link to="/recruteur/offre" className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-5 py-3 font-semibold text-ink-900 transition hover:border-brand-200 hover:bg-brand-50">
                Je recrute <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-ink-500">
              <span className="inline-flex items-center gap-1.5"><Lock className="h-4 w-4 text-ok-600" /> 100 % local</span>
              <span className="inline-flex items-center gap-1.5"><Check className="h-4 w-4 text-ok-600" /> Aucun CV envoyé à un service externe</span>
              <span className="inline-flex items-center gap-1.5"><Check className="h-4 w-4 text-ok-600" /> Chaque chiffre renvoie à un rapport</span>
            </div>
          </div>
          <ProductCard />
        </div>
      </section>

      <section className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-center gap-x-10 gap-y-3 px-6 py-6 text-sm font-semibold text-ink-300">
          <span className="text-xs font-bold uppercase tracking-wider text-ink-500">Sous le capot</span>
          {['ESCO v1.2', 'mDeBERTa-v3 NER', 'multilingual-e5', 'BGE-M3', 'bge-reranker-v2-m3', 'LightGBM lambdarank', 'Qwen 2.5 7B', 'NLI mDeBERTa'].map(x => <span key={x}>{x}</span>)}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-6 py-20">
        <div className="mb-10 max-w-2xl">
          <h2 className="text-3xl font-extrabold tracking-tight text-ink-900 md:text-4xl">Comment ça marche</h2>
          <p className="mt-3 text-ink-500">Deux parcours, sept agents, une seule chaîne de modèles locaux.</p>
        </div>
        <div className="space-y-10">
          <Steps title="Parcours candidat" items={CANDIDATE} cols="md:grid-cols-4" />
          <Steps title="Parcours recruteur" items={RECRUITER} cols="md:grid-cols-3" />
        </div>
      </section>

      <section className="border-y border-line bg-white">
        <div className="mx-auto grid max-w-6xl gap-6 px-6 py-20 md:grid-cols-2">
          <div className="md:col-span-2 mb-2 max-w-2xl">
            <h2 className="text-3xl font-extrabold tracking-tight text-ink-900 md:text-4xl">Ce qui change pour une candidature</h2>
          </div>
          <div className="rounded-2xl border border-line bg-surface p-7">
            <div className="text-sm font-bold uppercase tracking-wider text-ink-500">Rédigée par un LLM seul</div>
            <ul className="mt-5 space-y-3.5 text-ink-700">
              {['Lit tout le CV d\'un bloc, en texte libre', '34,2 % de phrases sans appui dans le CV (test A4)',
                'Aucune trace de la source de chaque phrase', 'Aucun contrôle des faits avant envoi'].map(x => (
                <li key={x} className="flex gap-3"><X className="mt-0.5 h-5 w-5 shrink-0 text-bad-600" />{x}</li>
              ))}
            </ul>
          </div>
          <div className="rounded-2xl border border-brand-200 bg-brand-50/50 p-7">
            <div className="text-sm font-bold uppercase tracking-wider text-brand-600">Avec TalentMatch</div>
            <ul className="mt-5 space-y-3.5 text-ink-700">
              {['Ne voit que les blocs du CV proches de l\'offre, avec leur employeur', '8,5 % de phrases non étayées après vérification NLI',
                'Chaque phrase cite son passage du CV, visible dans le contrôle', 'Une phrase non étayée est réécrite une fois, puis supprimée'].map(x => (
                <li key={x} className="flex gap-3"><Check className="mt-0.5 h-5 w-5 shrink-0 text-ok-600" />{x}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="bg-ink-900">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-3xl font-extrabold tracking-tight text-white">Ce qui a été mesuré</h2>
              <p className="mt-2 text-ink-300">Jeux de test tenus à l'écart, ouverts une seule fois. Les cibles manquées sont affichées comme telles.</p>
            </div>
          </div>
          <div className="grid gap-4 md:grid-cols-4">
            {KPIS.map(k => (
              <div key={k.a} className="rounded-2xl border border-white/10 bg-white/5 p-6">
                <div className="text-xs font-bold tracking-wider text-brand-300">{k.a}</div>
                <div className="mt-2 text-4xl font-extrabold tracking-tight text-white">{k.v}</div>
                <div className="mt-2 text-sm leading-relaxed text-ink-300">{k.l}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-3xl px-6 py-20">
        <h2 className="mb-8 text-center text-3xl font-extrabold tracking-tight text-ink-900">Questions fréquentes</h2>
        <Faq />
      </section>

      <section className="px-6 pb-20">
        <div className="mx-auto flex max-w-6xl flex-col items-center gap-6 rounded-3xl bg-brand-600 px-8 py-14 text-center md:flex-row md:justify-between md:text-left">
          <div>
            <h2 className="text-3xl font-extrabold tracking-tight text-white">Essayez avec un CV de démonstration</h2>
            <p className="mt-2 text-brand-100">Soixante candidat·es fictif·ves, six cents offres réelles, aucun compte à créer.</p>
          </div>
          <div className="flex gap-3">
            <Link to="/candidat" className="rounded-xl bg-white px-5 py-3 font-semibold text-brand-700 transition hover:bg-brand-50">Parcours candidat</Link>
            <Link to="/recruteur/offre" className="rounded-xl border border-white/40 px-5 py-3 font-semibold text-white transition hover:bg-white/10">Parcours recruteur</Link>
          </div>
        </div>
      </section>
    </>
  )
}
