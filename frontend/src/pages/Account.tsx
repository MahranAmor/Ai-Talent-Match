import { FileText, ShieldCheck, Trash2, UserX } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import type { MyApplication, MyData } from '../api'
import { api } from '../api'
import { ROLE_LABEL, useAuth } from '../auth'
import { Badge, Button, Card, Notice, PageHeader, SectionTitle, Stat } from '../components/ui'

const day = (s: string | null) => (s ? new Date(s).toLocaleDateString('fr-FR') : '—')

export default function Account() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const [data, setData] = useState<MyData | null>(null)
  const [apps, setApps] = useState<MyApplication[]>([])
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const candidate = user?.role === 'candidate' || user?.role === 'admin'

  const load = () => {
    api.get<MyData>('/api/me/data').then(setData).catch(e => setErr(e.message))
    if (candidate) api.get<MyApplication[]>('/api/applications').then(setApps).catch(() => {})
  }
  useEffect(load, [candidate])

  const wipe = async (account: boolean) => {
    const what = account
      ? 'Supprimer votre compte et toutes vos données (CV, profils, candidatures, offres) ? Cette action est définitive.'
      : 'Supprimer toutes vos données (CV, profils, candidatures, offres) en gardant le compte ? Cette action est définitive.'
    if (!window.confirm(what)) return
    setBusy(true); setErr(null)
    try {
      await api.del(`/api/me/data?account=${account}`)
      if (account) { await logout(); nav('/', { replace: true }); return }
      setMsg('Vos données ont été supprimées.'); load()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const dropApp = async (id: string) => {
    if (!window.confirm('Supprimer cette candidature ? Le recruteur ne la verra plus.')) return
    await api.del(`/api/applications/${id}`); load()
  }

  return (
    <>
      <PageHeader eyebrow="Mon compte" title={<>Mes <span className="text-brand-600">données</span></>}
        lead="Ce que l'application garde sur vous, sur cette machine uniquement, et comment l'effacer." />
      <div className="mx-auto max-w-4xl space-y-6 px-6 py-8">
        {msg && <Notice tone="ok">{msg}</Notice>}
        {err && <Notice tone="bad">{err}</Notice>}
        <Card>
          <SectionTitle n="01" title="Compte" />
          {user && (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="font-semibold text-ink-900">{user.name}</span><span className="text-ink-500">{user.email}</span>
              <Badge tone="brand">{ROLE_LABEL[user.role]}</Badge>
            </div>
          )}
          {data && (
            <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="CV déposés" value={data.cvs.length} />
              <Stat label="Profils" value={data.profiles} />
              <Stat label="Candidatures" value={data.applications} />
              <Stat label="Offres" value={data.offers} />
            </div>
          )}
        </Card>
        {candidate && data && (
          <Card>
            <SectionTitle n="02" title="CV déposés" lead={`Chaque CV est gardé ${Math.round(data.retention_days / 30)} mois au plus, puis effacé automatiquement avec son profil et ses candidatures.`} />
            {data.cvs.length ? (
              <ul className="divide-y divide-line text-sm">
                {data.cvs.map(c => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <span className="inline-flex items-center gap-2 font-medium text-ink-900"><FileText className="h-4 w-4 text-brand-600" />{c.filename}</span>
                    <span className="text-xs text-ink-500">déposé le {day(c.uploaded)} · consentement le {day(c.consent)}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-ink-500">Aucun CV déposé. Les CV de démonstration sont ceux de personnes fictives et ne sont pas comptés ici.</p>}
          </Card>
        )}
        {candidate && (
          <Card>
            <SectionTitle n="03" title="Mes candidatures" lead="Un brouillon reste chez vous ; une candidature envoyée est lisible par le recruteur de l'offre." />
            {apps.length ? (
              <ul className="divide-y divide-line text-sm">
                {apps.map(a => (
                  <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <span><span className="font-semibold text-ink-900">{a.offer_title}</span><span className="text-ink-500"> · {a.company}</span></span>
                    <span className="flex items-center gap-2">
                      {a.status === 'sent' ? <Badge tone="ok">envoyée le {day(a.sent)}</Badge> : <Badge tone="neutral">brouillon du {day(a.created)}</Badge>}
                      <button onClick={() => dropApp(a.id)} className="rounded-lg p-1.5 text-ink-500 hover:bg-bad-50 hover:text-bad-600" aria-label="Supprimer"><Trash2 className="h-4 w-4" /></button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-ink-500">Aucune candidature.</p>}
          </Card>
        )}
        <Card>
          <SectionTitle n={candidate ? '04' : '02'} title="Effacer" lead="Les fichiers et les lignes de la base sont supprimés, pas archivés." />
          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" loading={busy} onClick={() => wipe(false)} icon={<Trash2 className="h-4 w-4" />}>Supprimer mes données</Button>
            <Button variant="secondary" loading={busy} onClick={() => wipe(true)} icon={<UserX className="h-4 w-4" />}>Supprimer mon compte</Button>
          </div>
          <p className="mt-4 inline-flex items-start gap-2 text-xs text-ink-500"><ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-ok-600" />
            Tout reste sur cette machine : aucun CV n'est envoyé à un service extérieur, et le texte des CV n'est jamais écrit dans les journaux.</p>
        </Card>
      </div>
    </>
  )
}
