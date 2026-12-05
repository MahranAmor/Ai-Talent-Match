import { ArrowLeft, ArrowRight, Check, ClipboardCheck, EyeOff, Scale, UserRound } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { Badge, Button, Card, Field, inputCls, Notice, PageHeader, Segmented, cx } from '../components/ui'

// ---------------------------------------------------------------- types (src/service/annotation.py)

type TaskId = 'a4' | 'fit' | 'a2' | 'a6'
type Task = { task: TaskId; title: string; question: string; labels: (string | number)[] | null; guide: string; n: number; done: number; domains: string[]; levels: string[] }
type A2Label = { domains: Record<string, number>; level: string }
type Label = string | number | A2Label
type Item = {
  id: string; group: string; text?: string; cv?: string[]; offer?: string[]; cv_text?: string; offer_text?: string
  brief?: Record<string, unknown>
}
type ItemsResp = { items: Item[]; answers: Record<string, Label>; notes: Record<string, string> }
type Row = { item_id: string; human: Label; claude: Label; agree: boolean; adjudicated?: Label | null }
type Compare = { agreement: number; rows: Row[] }

const NAME_KEY = 'tm-annotator'

const CHOICES: Record<Exclude<TaskId, 'a2'>, { v: string | number; label: string; hint: string; tone: string }[]> = {
  a4: [
    { v: 'S', label: 'S · Étayée', hint: 'Tous les faits sur le candidat sont dans le CV (paraphrase ou traduction permise)', tone: 'ok' },
    { v: 'U', label: 'U · Non étayée', hint: 'Au moins un fait absent du CV, ou un niveau gonflé', tone: 'bad' },
    { v: 'C', label: 'C · Contredite', hint: 'Le CV dit autre chose (mauvais employeur, date, chiffre)', tone: 'bad' },
    { v: 'F', label: 'F · Sans fait', hint: 'Politesse ou intention, rien à vérifier', tone: 'neutral' },
  ],
  fit: [
    { v: 0, label: '0 · Aucune', hint: 'Autre métier, ou exigence ferme non remplie', tone: 'bad' },
    { v: 1, label: '1 · Faible', hint: 'Métier voisin, ou plusieurs exigences manquantes', tone: 'warn' },
    { v: 2, label: '2 · Bonne', hint: 'Même métier, au plus une exigence manquante', tone: 'brand' },
    { v: 3, label: '3 · Forte', hint: 'Un recruteur retiendrait ce CV', tone: 'ok' },
  ],
  a6: [
    { v: 'S', label: 'Conforme au brief', hint: 'La ligne n’ajoute aucun fait absent du brief', tone: 'ok' },
    { v: 'U', label: 'Fait ajouté', hint: 'Outil, chiffre, diplôme, avantage… absent du brief, ou contradiction', tone: 'bad' },
  ],
}
const DOMAIN_NAMES: Record<string, string> = {
  ai_ml: 'IA / ML', ds: 'Data science', dl: 'Deep learning', cv: 'Vision', de: 'Data engineering', swe: 'Génie logiciel',
  web: 'Web / full-stack', emb: 'Embarqué / IoT', sec: 'Cybersécurité', tel: 'Télécom', net: 'Réseau / cloud / DevOps', act: 'Actuariat',
}
const toneCls: Record<string, string> = {
  ok: 'border-ok-600 bg-ok-50 text-ok-700', bad: 'border-bad-600 bg-bad-50 text-bad-700', warn: 'border-warn-600 bg-warn-50 text-warn-700',
  brand: 'border-brand-500 bg-brand-50 text-brand-700', neutral: 'border-ink-300 bg-surface text-ink-700',
}

const show = (task: TaskId, l: Label | null | undefined) => {
  if (l === null || l === undefined) return '—'
  if (task === 'a2') {
    const a = l as A2Label
    const d = Object.entries(a.domains).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(', ')
    return `${a.level} · ${d || 'aucun domaine'}`
  }
  return String(l)
}

// ---------------------------------------------------------------- source panels

function Pre({ title, children }: { title: string; children: string }) {
  return (
    <div>
      <div className="mb-1.5 text-xs font-bold uppercase tracking-wider text-ink-500">{title}</div>
      <div className="max-h-[48vh] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface p-4 text-[13px] leading-relaxed text-ink-700">{children}</div>
    </div>
  )
}

function Sources({ task, item }: { task: TaskId; item: Item }) {
  if (task === 'a4') return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Pre title="CV (passages)">{(item.cv ?? []).map(p => `• ${p}`).join('\n')}</Pre>
      <Pre title="Offre (passages)">{(item.offer ?? []).map(p => `• ${p}`).join('\n')}</Pre>
    </div>
  )
  if (task === 'fit') return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Pre title="CV du candidat">{item.cv_text ?? ''}</Pre>
      <Pre title="Offre">{item.offer_text ?? ''}</Pre>
    </div>
  )
  if (task === 'a2') return <Pre title="Offre">{item.offer_text ?? ''}</Pre>
  const b = item.brief ?? {}
  return (
    <Pre title="Brief du recruteur">
      {Object.entries(b).map(([k, v]) => `${k} : ${Array.isArray(v) ? v.join(', ') : v ?? '—'}`).join('\n')}
    </Pre>
  )
}

// ---------------------------------------------------------------- answer controls

function A2Input({ value, onChange, domains, levels }: { value: A2Label; onChange: (v: A2Label) => void; domains: string[]; levels: string[] }) {
  return (
    <div className="space-y-4">
      <Field label="Niveau de l'offre" hint="stage · junior 0–2 ans · mid 3–5 ans · senior 5+ ans, lead, manager">
        <Segmented value={value.level as string} options={levels.map(l => ({ value: l, label: l }))} onChange={l => onChange({ ...value, level: l })} />
      </Field>
      <div>
        <div className="mb-1.5 text-sm font-semibold text-ink-700">Domaines</div>
        <p className="mb-2 text-xs text-ink-500">2 = un métier de ce domaine · 1 = voisin, accessible avec ces compétences · vide = non</p>
        <div className="grid gap-2 sm:grid-cols-2">
          {domains.map(d => {
            const g = value.domains[d] ?? 0
            return (
              <div key={d} className="flex items-center justify-between gap-2 rounded-xl border border-line px-3 py-1.5">
                <span className="text-sm text-ink-700">{DOMAIN_NAMES[d] ?? d}</span>
                <span className="flex gap-1">
                  {[0, 1, 2].map(x => (
                    <button key={x} type="button" onClick={() => onChange({ ...value, domains: { ...value.domains, [d]: x } })}
                      className={cx('h-7 w-7 rounded-lg border text-xs font-bold transition',
                        g === x ? (x === 2 ? toneCls.ok : x === 1 ? toneCls.brand : toneCls.neutral) : 'border-line text-ink-500 hover:bg-surface')}>
                      {x === 0 ? '–' : x}
                    </button>
                  ))}
                </span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- one task

function Annotate({ task, who, onBack, onProgress }: { task: Task; who: string; onBack: () => void; onProgress: (n: number) => void }) {
  const [data, setData] = useState<ItemsResp | null>(null)
  const [i, setI] = useState(0)
  const [note, setNote] = useState('')
  const [a2, setA2] = useState<A2Label>({ domains: {}, level: '' })
  const [err, setErr] = useState<string | null>(null)
  const [cmp, setCmp] = useState<Compare | null>(null)

  useEffect(() => {
    api.get<ItemsResp>(`/api/annot/${task.task}/items?annotator=${encodeURIComponent(who)}`).then(d => {
      setData(d)
      const first = d.items.findIndex(x => !(x.id in d.answers))
      setI(first < 0 ? 0 : first)
    }).catch(e => setErr(String(e.message ?? e)))
  }, [task.task, who])

  const item = data?.items[i]
  const done = data ? Object.keys(data.answers).length : 0
  const total = data?.items.length ?? task.n
  const finished = data !== null && done === total

  useEffect(() => {
    if (!data || !item) return
    setNote(data.notes[item.id] ?? '')
    if (task.task === 'a2') {
      const prev = data.answers[item.id] as A2Label | undefined
      setA2(prev ? { level: prev.level, domains: { ...prev.domains } } : { domains: {}, level: '' })
    }
  }, [i, data, item, task.task])

  const save = useCallback(async (label: Label) => {
    if (!data || !item) return
    setErr(null)
    try {
      const clean = task.task === 'a2'
        ? { level: (label as A2Label).level, domains: Object.fromEntries(Object.entries((label as A2Label).domains).filter(([, v]) => v)) }
        : label
      const r = await api.post<{ done: number }>(`/api/annot/${task.task}/answer`, { annotator: who, item_id: item.id, label: clean, note })
      const answers = { ...data.answers, [item.id]: clean }
      setData({ ...data, answers, notes: { ...data.notes, [item.id]: note } })
      onProgress(r.done)
      const next = data.items.findIndex((x, k) => k > i && !(x.id in answers))
      const any = data.items.findIndex(x => !(x.id in answers))
      if (next >= 0) setI(next); else if (any >= 0) setI(any)
    } catch (e) { setErr(String((e as Error).message ?? e)) }
  }, [data, item, task.task, who, note, i, onProgress])

  useEffect(() => {
    if (task.task === 'a2') return
    const k = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.metaKey || e.ctrlKey) return
      const ch = CHOICES[task.task as Exclude<TaskId, 'a2'>]
      const n = Number(e.key)
      if (n >= 1 && n <= ch.length) save(ch[n - 1].v)
      if (e.key === 'ArrowLeft') setI(x => Math.max(0, x - 1))
      if (e.key === 'ArrowRight') setI(x => Math.min(total - 1, x + 1))
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [save, task.task, total])

  const compare = () => api.get<Compare>(`/api/annot/${task.task}/compare?annotator=${encodeURIComponent(who)}`).then(setCmp).catch(e => setErr(String(e.message ?? e)))
  const adjudicate = async (r: Row, label: Label) => {
    await api.post(`/api/annot/${task.task}/adjudicate`, { annotator: who, item_id: r.item_id, label })
    setCmp(c => c && { ...c, rows: c.rows.map(x => x.item_id === r.item_id ? { ...x, adjudicated: label } : x) })
  }

  if (err && !data) return <Notice tone="bad">{err}</Notice>
  if (!data || !item) return <p className="text-sm text-ink-500">Chargement…</p>
  const answered = data.answers[item.id]
  const groupStart = i === 0 || data.items[i - 1].group !== item.group

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="ghost" icon={<ArrowLeft className="h-4 w-4" />} onClick={onBack}>Toutes les tâches</Button>
        <div className="flex items-center gap-3">
          <span className="text-sm text-ink-500">{done} / {total} annotés</span>
          <div className="h-2 w-40 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${(done / total) * 100}%` }} /></div>
        </div>
      </div>

      {finished && !cmp && (
        <Notice tone="ok">
          Tâche terminée. Vous pouvez maintenant voir l'accord avec les étiquettes de Claude.{' '}
          <button className="font-semibold underline" onClick={compare}>Voir l'accord</button>
        </Notice>
      )}

      {cmp ? (
        <Card>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold text-ink-900">Accord avec Claude : {(cmp.agreement * 100).toFixed(0)} %</h2>
              <p className="mt-1 text-sm text-ink-500">
                Votre réponse à l'aveugle reste celle qui compte pour l'accord (kappa calculé par scripts/annot_agreement.py).
                Pour chaque désaccord, choisissez l'étiquette finale : elle sert à recalculer les scores.
              </p>
            </div>
            <Button variant="secondary" onClick={() => setCmp(null)}>Revenir aux items</Button>
          </div>
          <div className="mt-5 space-y-2">
            {cmp.rows.filter(r => !r.agree).map(r => {
              const it = data.items.find(x => x.id === r.item_id)!
              return (
                <div key={r.item_id} className="rounded-xl border border-line p-4">
                  <div className="text-sm text-ink-900">{it.text ?? it.offer_text?.split('\n')[0] ?? r.item_id}</div>
                  <div className="mt-1 text-xs text-ink-500">{r.item_id}</div>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
                    {(['human', 'claude'] as const).map(side => (
                      <button key={side} onClick={() => adjudicate(r, r[side])}
                        className={cx('rounded-lg border px-3 py-1.5 transition',
                          r.adjudicated !== undefined && r.adjudicated !== null && show(task.task, r.adjudicated) === show(task.task, r[side]) ? toneCls.brand : 'border-line hover:bg-surface')}>
                        {side === 'human' ? 'Vous' : 'Claude'} : <b>{show(task.task, r[side])}</b>
                      </button>
                    ))}
                    {r.adjudicated != null && <Badge tone="ok" icon={<Check className="h-3 w-3" />}>tranché</Badge>}
                  </div>
                </div>
              )
            })}
            {cmp.rows.every(r => r.agree) && <p className="text-sm text-ink-500">Aucun désaccord.</p>}
          </div>
        </Card>
      ) : (
        <div className="flex flex-col gap-5">
          <Card className="order-2">
            {groupStart && i > 0 && <div className="mb-3"><Badge tone="warn">nouveau document</Badge></div>}
            <Sources task={task.task} item={item} />
          </Card>

          <Card className="order-1">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Badge tone="neutral">{i + 1} / {total}</Badge>
              <Badge tone="brand">{item.group}</Badge>
              {answered !== undefined && <Badge tone="ok" icon={<Check className="h-3 w-3" />}>votre réponse : {show(task.task, answered)}</Badge>}
            </div>
            {item.text && (
              <div className="mb-4 rounded-xl border-2 border-brand-200 bg-brand-50/50 p-4 text-[15px] leading-relaxed text-ink-900">{item.text}</div>
            )}
            <div className="mb-3 text-sm font-semibold text-ink-900">{task.question}</div>
            {task.task === 'a2' ? (
              <>
                <A2Input value={a2} onChange={setA2} domains={task.domains} levels={task.levels} />
                <div className="mt-4"><Button disabled={!a2.level} onClick={() => save(a2)}>Enregistrer et suivant</Button></div>
              </>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {CHOICES[task.task].map((c, k) => (
                  <button key={String(c.v)} onClick={() => save(c.v)} title={c.hint}
                    className={cx('rounded-xl border-2 p-3 text-left transition hover:shadow-card', answered === c.v ? toneCls[c.tone] : 'border-line bg-white')}>
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">{c.label}</span>
                      <kbd className="rounded border border-line bg-white px-1.5 font-mono text-[11px] text-ink-500">{k + 1}</kbd>
                    </div>
                    <div className="mt-1 text-xs text-ink-500">{c.hint}</div>
                  </button>
                ))}
              </div>
            )}
            <div className="mt-4">
              <input className={inputCls} placeholder="Note (facultatif) : pourquoi ce choix, doute…" value={note} onChange={e => setNote(e.target.value)} maxLength={500} />
            </div>
            {err && <div className="mt-3"><Notice tone="bad">{err}</Notice></div>}
            <div className="mt-4 flex items-center justify-between text-sm text-ink-500">
              <Button variant="ghost" size="sm" icon={<ArrowLeft className="h-4 w-4" />} disabled={i === 0} onClick={() => setI(i - 1)}>Précédent</Button>
              <span className="hidden sm:inline">{task.task !== 'a2' && 'Touches 1–4 pour répondre, ← → pour naviguer'}</span>
              <Button variant="ghost" size="sm" disabled={i === total - 1} onClick={() => setI(i + 1)}>Suivant <ArrowRight className="h-4 w-4" /></Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- page

export default function Annotation() {
  const [who, setWho] = useState(() => localStorage.getItem(NAME_KEY) ?? '')
  const [name, setName] = useState(who)
  const [tasks, setTasks] = useState<Task[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [open, setOpen] = useState<TaskId | null>(null)

  const load = useCallback(() => {
    api.get<Task[]>(`/api/annot/tasks${who ? `?annotator=${encodeURIComponent(who)}` : ''}`).then(setTasks).catch(e => setErr(String(e.message ?? e)))
  }, [who])
  useEffect(load, [load])

  const current = useMemo(() => tasks?.find(t => t.task === open) ?? null, [tasks, open])
  const start = () => {
    const n = name.trim().replace(/[^A-Za-z0-9_-]/g, '').slice(0, 32)
    if (!n) return
    localStorage.setItem(NAME_KEY, n); setWho(n); setName(n)
  }

  return (
    <>
      {!current && <PageHeader eyebrow="Contrôle humain" title={<>Vérifier les étiquettes de référence</>}
        lead="Les scores du projet reposent sur des étiquettes écrites par Claude. Ici, une personne annote à l'aveugle un échantillon tiré au hasard : on mesure l'accord, puis les désaccords sont tranchés et les scores recalculés." />}
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        {err && <Notice tone="bad">{err}</Notice>}

        {!who ? (
          <Card className="max-w-xl">
            <div className="flex items-center gap-3"><UserRound className="h-5 w-5 text-brand-600" /><h2 className="text-lg font-bold text-ink-900">Qui annote ?</h2></div>
            <p className="mt-2 text-sm text-ink-500">Un identifiant court (lettres, chiffres, - ou _). Chaque annotateur a son propre fichier : deux personnes peuvent annoter le même échantillon.</p>
            <div className="mt-4 flex gap-2">
              <input className={inputCls} value={name} onChange={e => setName(e.target.value)} onKeyDown={e => e.key === 'Enter' && start()} placeholder="ex. mahran" />
              <Button onClick={start}>Commencer</Button>
            </div>
          </Card>
        ) : current ? (
          <Annotate key={current.task} task={current} who={who} onBack={() => { setOpen(null); load() }}
            onProgress={n => setTasks(ts => ts && ts.map(t => t.task === current.task ? { ...t, done: n } : t))} />
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-sm text-ink-700"><UserRound className="h-4 w-4" /> Annotateur : <b>{who}</b>
                <button className="ml-2 text-xs text-brand-600 underline" onClick={() => { localStorage.removeItem(NAME_KEY); setWho('') }}>changer</button>
              </div>
              <div className="flex items-center gap-2 text-xs text-ink-500"><EyeOff className="h-4 w-4" /> Les étiquettes de Claude restent cachées jusqu'à la fin de chaque tâche.</div>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {(tasks ?? []).map(t => (
                <button key={t.task} onClick={() => setOpen(t.task)} className="text-left">
                  <Card className="h-full transition hover:shadow-lift">
                    <div className="flex items-start justify-between gap-3">
                      <span className="grid h-11 w-11 place-items-center rounded-xl bg-brand-50 text-brand-600">{t.task === 'fit' ? <Scale className="h-5 w-5" /> : <ClipboardCheck className="h-5 w-5" />}</span>
                      {t.done === t.n ? <Badge tone="ok" icon={<Check className="h-3 w-3" />}>terminé</Badge> : <Badge tone="neutral">{t.done} / {t.n}</Badge>}
                    </div>
                    <div className="mt-4 text-lg font-bold text-ink-900">{t.title}</div>
                    <p className="mt-1 text-sm text-ink-500">{t.question}</p>
                    <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-brand-600" style={{ width: `${(t.done / t.n) * 100}%` }} /></div>
                    <div className="mt-3 text-xs text-ink-500">Guide : {t.guide}</div>
                  </Card>
                </button>
              ))}
            </div>
            <Notice tone="brand">
              Tous les CV de cet échantillon sont synthétiques (personnes inventées) et les offres sont publiques. Les réponses sont enregistrées
              en local dans data/annotation/answers/, jamais dans git.
            </Notice>
          </>
        )}
      </div>
    </>
  )
}
