// Page Contrôle (admins et développeurs), plein écran, une seule colonne :
// fuseau horaire du site, planning des relevés (fin estimée, conflits, heures calmes),
// alertes personnalisées, relecteurs, comptes à problème, historique.
import { useCallback, useEffect, useMemo, useState } from "react"
import { AlertTriangle, Globe, Plus, Trash2, X } from "lucide-react"
import { toast } from "sonner"

import { Avatar } from "@/components/Avatar"
import { ChampNombre } from "@/components/ChampNombre"
import { BlocPubsSuivies } from "@/components/BlocPubsSuivies"
import { ChampHeure } from "@/components/ChampHeure"
import { Interrupteur } from "@/components/Interrupteur"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { type Alerte, CHAMPS_TEXTE, COULEURS_ALERTE, JOURS, ROLES_ALERTE, TYPES_ALERTE, type TypeAlerte, resumeAlerte } from "@/lib/alertes"
import { ETATS_RELECTEUR, type EtatRelecteur, duree } from "@/lib/collecte"
import { compact, dateHeure, decalage, heure, ilYa, nombre } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useTempsReel } from "@/lib/tempsReel"

type Historique = { id: number; debut: string; fin: string | null; lance_par: string | null; automatique: boolean; comptes: number; erreurs: number; erreur: string | null; total: number }
type Planning = {
  actif: boolean
  heures: { heure: string; fin: string | null; probleme: string | null; minutes: number | null }[]
  estimation: { par_heure: number; simultanes: number; nb_comptes: number; minutes_tournee: number | null }
  heures_calmes: { actif: boolean; debut: string; fin: string }
}
type Relance = {
  id: number
  pk: string
  username: string
  code: string
  type: string
  publie_le: string
  vues: number | null
  vues_depart: number | null
  minutes_depart: number | null
  prochain: string | null
  faites: number
  total: number
  intervalle: number
  alerte_nom: string
  couleur: string
}
type DonneesControle = {
  fuseau: string
  planning: Planning
  alertes: Alerte[]
  relances: Relance[]
  relecteurs: { username: string; etat: EtatRelecteur; actif: boolean; releves_24h: number }[]
  releve: { en_cours: boolean; restants: number; en_service: number }
  releve_auto: { actif: boolean; heures: string[] }
  droits: { reglages_globaux: boolean }
  serveurs_admin: { id: number; nom: string }[]
  historique: Historique[]
  a_probleme: { username: string; photo: string | null; proprietaire_nom: string | null; motif: string; detail: string | null }[]
}

function dureeHisto(h: Historique) {
  if (!h.fin) return "en cours"
  const s = Math.round((new Date(h.fin).getTime() - new Date(h.debut).getTime()) / 1000)
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${String(Math.round((s % 3600) / 60)).padStart(2, "0")}`
}

function Bloc({ titre, sousTitre, droite, children, className }: { titre: string; sousTitre?: React.ReactNode; droite?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("panneau", className)}>
      <div className="panneau-tete">
        <h3>{titre}</h3>
        {sousTitre && <span className="text-xs text-muted-foreground">{sousTitre}</span>}
        <span className="flex-1" />
        {droite}
      </div>
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Controle({ version, ouvrirCompte }: { version: number; ouvrirCompte: (username: string) => void }) {
  const [d, setD] = useState<DonneesControle | null>(null)
  const [edition, setEdition] = useState<Alerte | "nouvelle" | "decolle" | null>(null)
  const [nouvelleHeure, setNouvelleHeure] = useState("12:00")
  const [test, setTest] = useState<string | null>(null)

  const charger = useCallback(() => {
    api<DonneesControle>("/controle").then(setD).catch((e) => toast.error(e.message))
  }, [])
  useEffect(charger, [charger, version])
  useEffect(() => {
    const id = setInterval(charger, 120000) // secours si le temps réel est coupé
    return () => clearInterval(id)
  }, [charger])
  useTempsReel(["releve", "controle", "relecteurs", "notifications"], charger, 5000)

  async function action<T>(promesse: Promise<T>, succes?: string): Promise<T | null> {
    try {
      const r = await promesse
      if (succes) toast.success(succes)
      charger()
      return r
    } catch (e) {
      toast.error((e as Error).message)
      charger()
      return null
    }
  }

  if (!d) return <Skeleton className="m-6 h-96" />

  const p = d.planning
  const auto = d.releve_auto
  const global = d.droits.reglages_globaux
  const changerAuto = (valeur: { actif: boolean; heures: string[] }) => action(api("/controle/releve-auto", { methode: "PUT", corps: valeur }))
  const calmes = p.heures_calmes
  const changerCalmes = (v: Partial<Planning["heures_calmes"]>) =>
    action(api("/controle/heures-calmes", { methode: "PUT", corps: { ...calmes, ...v } }))
  const problemes = p.heures.filter((h) => h.probleme)
  const urgentsAujourdhui = d.alertes.filter((a) => a.actif).reduce((t, a) => t + a.aujourdhui, 0)

  return (
    <div className="page">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Contrôle</h2>
          <p className="description-page">Planning des relevés, alertes et pubs suivies.</p>
        </div>
        <ChoixFuseau actuel={d.fuseau} modifiable={global} changer={(f) => action(api("/controle/fuseau", { methode: "PUT", corps: { fuseau: f } }), "Fuseau horaire changé : tout le site le suit").then((r) => r !== null && location.reload())} />
      </div>

      {/* Planning */}
      <Bloc
        titre="Planning des relevés"
        sousTitre={
          p.estimation.par_heure
            ? `${nombre(p.estimation.nb_comptes)} comptes · ≈ ${nombre(Math.round(p.estimation.par_heure))} / heure · une tournée ≈ ${duree(p.estimation.minutes_tournee)}`
            : "Aucun compte relecteur prêt : la durée ne peut pas être estimée."
        }
        droite={
          <label className="flex items-center gap-2 text-sm">
            {global && <Interrupteur actif={auto.actif} onChange={(v) => changerAuto({ ...auto, actif: v })} label="Relevé automatique" />}
            {auto.actif ? "Activé" : "Désactivé"}
          </label>
        }
      >
        {!global && (
          <p className="mb-3 text-xs text-muted-foreground">Le planning, les heures calmes et le fuseau valent pour tous les serveurs : seuls les développeurs les changent.</p>
        )}
        <div className={cn("flex flex-wrap gap-2", !auto.actif && "opacity-60")}>
          {p.heures.map((h) => (
            <div
              key={h.heure}
              className={cn(
                "group relative flex min-w-24 flex-col items-center gap-0.5 rounded-lg border px-3 py-2",
                h.probleme && "border-amber-500/50 bg-amber-500/10",
              )}
              title={h.probleme ?? undefined}
            >
              <span className={cn("font-semibold tabular-nums", h.probleme && "text-amber-300")}>{h.heure}</span>
              <span className={cn("text-xs text-muted-foreground", h.probleme && "text-amber-300")}>
                {h.probleme ? (h.probleme.startsWith("dans") ? "heures calmes" : "trop proche") : h.fin ? `fin ~${h.fin} · ${duree(h.minutes)}` : "—"}
              </span>
              <button
                hidden={!global}
                className={cn("absolute -top-2 -right-2 hidden rounded-full border bg-background p-0.5 text-muted-foreground hover:text-foreground", global && "group-hover:block")}
                aria-label={`Retirer ${h.heure}`}
                onClick={() => changerAuto({ ...auto, heures: auto.heures.filter((x) => x !== h.heure) })}
              >
                <X className="size-3" />
              </button>
            </div>
          ))}
          <form
            hidden={!global}
            className="flex min-w-24 flex-col items-center justify-center gap-1 rounded-lg border border-dashed px-2 py-1.5"
            onSubmit={(e) => {
              e.preventDefault()
              if (nouvelleHeure && !auto.heures.includes(nouvelleHeure)) changerAuto({ ...auto, heures: [...auto.heures, nouvelleHeure] })
            }}
          >
            <ChampHeure valeur={nouvelleHeure} onChange={setNouvelleHeure} />
            <button type="submit" className="flex items-center gap-1 text-xs text-sky-400 hover:underline">
              <Plus className="size-3" /> Ajouter
            </button>
          </form>
        </div>
        {problemes.map((h) => (
          <p key={h.heure} className="mt-2 flex items-center gap-1.5 text-xs text-amber-300">
            <AlertTriangle className="size-3.5" /> {h.heure} : {h.probleme}
          </p>
        ))}
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3 text-sm">
          {global && <Interrupteur actif={calmes.actif} onChange={(v) => changerCalmes({ actif: v })} label="Heures calmes" />}
          <span>Heures calmes{!global && (calmes.actif ? " (activées)" : " (désactivées)")} : aucun relevé de</span>
          <ChampHeure disabled={!global} valeur={calmes.debut} onChange={(v) => v !== calmes.debut && changerCalmes({ debut: v })} />
          <span>à</span>
          <ChampHeure disabled={!global} valeur={calmes.fin} onChange={(v) => v !== calmes.fin && changerCalmes({ fin: v })} />
        </div>
      </Bloc>

      {/* Alertes */}
      <Bloc titre="Alertes" sousTitre={`Chaque alerte : sa couleur, son seuil, qui la voit · ${urgentsAujourdhui} notification(s) aujourd'hui`}>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-6">
          {d.alertes.filter((a) => a.type !== "decolle").map((a) => (
            <div key={a.id} className={cn("relative flex flex-col gap-1.5 overflow-hidden rounded-lg border bg-background/40 p-3 pl-4", !a.actif && "opacity-55")}>
              <span className="absolute inset-y-0 left-0 w-1" style={{ background: a.couleur }} />
              <div className="flex items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-sm font-medium">{a.nom}</span>
                {a.modifiable ? (
                  <Interrupteur actif={a.actif} onChange={(v) => action(api(`/controle/alertes/${a.id}`, { methode: "PATCH", corps: { actif: v } }))} label={`Activer ${a.nom}`} />
                ) : (
                  <span className="text-[11px] text-muted-foreground">{a.actif ? "active" : "coupée"}</span>
                )}
              </div>
              <span className="text-xs text-muted-foreground">{resumeAlerte(a)}</span>
              <div className="flex flex-wrap gap-1">
                <span className="rounded bg-sky-500/10 px-1.5 text-[10px] text-sky-300">{a.serveur_id ? (a.serveur_nom ?? "Serveur") : "Tous les serveurs"}</span>
                {ROLES_ALERTE.filter((r) => a.roles.includes(r.v)).map((r) => (
                  <span key={r.v} className="rounded bg-muted px-1.5 text-[10px] text-muted-foreground">{r.texte}</span>
                ))}
                {a.cible.type !== "tous" && (
                  <span className="rounded bg-muted px-1.5 text-[10px] text-muted-foreground">
                    {a.cible.ids?.length ?? 0} {a.cible.type === "equipes" ? "équipe(s)" : a.cible.type === "va" ? "VA" : "compte(s)"}
                  </span>
                )}
              </div>
              <div className="mt-auto flex items-baseline gap-1.5">
                <span className="text-xl font-semibold tabular-nums">{a.aujourdhui}</span>
                <span className="text-xs text-muted-foreground">aujourd'hui</span>
                {a.modifiable && (
                  <button className="ml-auto text-xs text-sky-400 hover:underline" onClick={() => setEdition(a)}>
                    Modifier
                  </button>
                )}
              </div>
            </div>
          ))}
          <button
            onClick={() => setEdition("nouvelle")}
            className="flex min-h-28 flex-col items-center justify-center gap-1 rounded-lg border border-dashed text-sm text-sky-400 hover:bg-muted/40"
          >
            <Plus className="size-5" /> Ajouter une alerte
          </button>
        </div>
      </Bloc>

      {/* Pubs suivies : juste après les alertes */}
      <Bloc titre="Pubs suivies" sousTitre="choisies par les VA : la pub seule est relevée à 1 h, 3 h et 24 h, puis relancée si elle décolle">
        <BlocPubsSuivies modifiable={global} version={version} />
      </Bloc>

      {/* Pubs qui décollent */}
      <Bloc
        titre="Pubs qui décollent"
        sousTitre="automatique, sur toutes les pubs : N vues en X heures → alerte, puis le compte est relevé de nouveau"
        droite={
          <Button size="sm" variant="outline" onClick={() => setEdition("decolle")}>
            <Plus /> Ajouter une règle
          </Button>
        }
      >
        <div className="flex flex-col gap-3">
          {d.alertes.filter((a) => a.type === "decolle").length === 0 && (
            <p className="text-sm text-muted-foreground">Aucune règle. Exemple : 10 000 vues en 3 h, relevé de nouveau toutes les 30 min, 6 fois.</p>
          )}
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {d.alertes
              .filter((a) => a.type === "decolle")
              .map((a) => (
                <div key={a.id} className={cn("relative flex flex-col gap-1.5 overflow-hidden rounded-lg border bg-background/40 p-3 pl-4", !a.actif && "opacity-55")}>
                  <span className="absolute inset-y-0 left-0 w-1" style={{ background: a.couleur }} />
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{a.nom}</span>
                    {a.modifiable && (
                      <Interrupteur actif={a.actif} onChange={(v) => action(api(`/controle/alertes/${a.id}`, { methode: "PATCH", corps: { actif: v } }))} label={`Activer ${a.nom}`} />
                    )}
                  </div>
                  <span className="text-sm">{resumeAlerte(a)}</span>
                  <div className="flex items-baseline gap-1.5">
                    <span className="rounded bg-sky-500/10 px-1.5 text-[10px] text-sky-300">{a.serveur_id ? (a.serveur_nom ?? "Serveur") : "Tous les serveurs"}</span>
                    <span className="text-xs text-muted-foreground">{a.aujourdhui} aujourd'hui</span>
                    {a.modifiable && (
                      <button className="ml-auto text-xs text-sky-400 hover:underline" onClick={() => setEdition(a)}>
                        Modifier
                      </button>
                    )}
                  </div>
                </div>
              ))}
          </div>
          {d.relances.length > 0 && (
            <div className="text-sm">
              <div className="grid grid-cols-[minmax(0,1fr)_repeat(3,5.5rem)] items-center gap-x-2 pb-1.5 text-xs text-muted-foreground">
                <span>Pub</span>
                <span className="text-center">Vues</span>
                <span className="text-center">Prochain</span>
                <span className="text-center">Relances</span>
              </div>
              {d.relances.map((r) => (
                <div
                  key={r.id}
                  className={cn("grid grid-cols-[minmax(0,1fr)_repeat(3,5.5rem)] items-center gap-x-2 border-t py-2", !r.prochain && "opacity-60")}
                >
                  <div className="min-w-0">
                    <a
                      href={`https://www.instagram.com/${r.type === "reel" ? "reel" : "p"}/${r.code}/`}
                      target="_blank"
                      rel="noreferrer"
                      className="block truncate hover:underline"
                    >
                      <span className="text-muted-foreground">@{r.username} · </span>
                      {r.type}
                    </a>
                    <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <span className="size-1.5 rounded-full" style={{ background: r.couleur }} />
                      <span className="tabular-nums">
                        {new Date(r.publie_le).toDateString() === new Date().toDateString() ? heure(r.publie_le) : dateHeure(r.publie_le)}
                      </span>
                      <span className="truncate">{r.alerte_nom}</span>
                    </div>
                  </div>
                  <span className="text-center tabular-nums">
                    <b className="font-medium">{compact(r.vues)}</b>
                    {r.vues != null && r.vues_depart != null && r.vues > r.vues_depart && (
                      <span className="block text-[11px] text-emerald-400">+{compact(r.vues - r.vues_depart)}</span>
                    )}
                  </span>
                  <span className={cn("text-center text-xs tabular-nums", !r.prochain && "text-muted-foreground")}>
                    {r.prochain ? heure(r.prochain) : "terminé"}
                  </span>
                  <span className="text-center text-xs tabular-nums text-muted-foreground">
                    {r.faites} / {r.total}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </Bloc>

      {/* Relecteurs */}
      <Bloc
        titre="Relecteurs"
        sousTitre={d.releve.en_cours ? `${d.releve.restants} compte(s) dans la file, ${d.releve.en_service} au travail` : "File vide"}
        droite={
          <span className="flex items-center gap-2">
            {test && <span className="text-xs text-muted-foreground">{test}</span>}
            <Button
              size="sm"
              variant="outline"
              disabled={!d.relecteurs.length}
              onClick={async () => {
                setTest("Test…")
                const r = await action(api<{ message: string }>("/controle/tester-session", { methode: "POST" }))
                setTest(r?.message ?? null)
              }}
            >
              Tester les comptes
            </Button>
          </span>
        }
      >
        {d.relecteurs.length === 0 ? (
          <p className="text-sm text-red-400">Aucun compte relecteur : un développeur doit en ajouter dans Administration.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {d.relecteurs.map((r) => (
              <span key={r.username} className="flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm">
                @{r.username}
                <span className={cn("rounded-md px-2 py-0.5 text-xs", r.actif ? ETATS_RELECTEUR[r.etat].couleur : "bg-muted text-muted-foreground")}>
                  {r.actif ? ETATS_RELECTEUR[r.etat].texte : "En pause"}
                </span>
                <span className="text-xs text-muted-foreground">{r.releves_24h} en 24 h</span>
              </span>
            ))}
          </div>
        )}
      </Bloc>

      {/* Comptes à problème */}
      <Bloc titre="Comptes à problème" sousTitre={d.a_probleme.length ? `${d.a_probleme.length}` : "aucun"}>
        {d.a_probleme.length === 0 ? (
          <p className="text-sm text-muted-foreground">Tout va bien.</p>
        ) : (
          <div className="flex flex-col">
            {d.a_probleme.map((c) => (
              <button key={c.username} onClick={() => ouvrirCompte(c.username)} className="flex items-center gap-3 rounded-md px-2 py-2 text-left text-sm hover:bg-muted/60">
                <Avatar username={c.username} photo={c.photo} taille={28} />
                <span className="flex-1 truncate">@{c.username}</span>
                <span className="text-xs text-muted-foreground">{c.proprietaire_nom}</span>
                <Badge variant="outline" className={c.motif === "Relevé raté" ? "border-red-500/50 text-red-400" : ""} title={c.detail ?? undefined}>
                  {c.motif}
                </Badge>
              </button>
            ))}
          </div>
        )}
      </Bloc>

      {/* Historique */}
      <Bloc titre="Historique des tournées" sousTitre="les 20 dernières">
        {d.historique.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucune tournée pour l'instant.</p>
        ) : (
          <div className="text-sm">
            <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_90px_90px_70px] gap-3 border-b pb-2 text-xs text-muted-foreground">
              <span>Quand</span>
              <span>Lancée par</span>
              <span className="text-right">Durée</span>
              <span className="text-right">Comptes</span>
              <span className="text-right">Erreurs</span>
            </div>
            {d.historique.map((h) => (
              <div key={h.id} className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_90px_90px_70px] gap-3 border-b py-2 last:border-b-0" title={h.erreur ?? undefined}>
                <span className="truncate">
                  {ilYa(h.debut)} <span className="text-xs text-muted-foreground">({dateHeure(h.debut)})</span>
                </span>
                <span className="truncate">{h.automatique ? <Badge variant="secondary">{h.lance_par ?? "Automatique"}</Badge> : h.lance_par}</span>
                <span className="text-right tabular-nums">{dureeHisto(h)}</span>
                <span className="text-right tabular-nums">{h.fin ? h.comptes : `${h.comptes}/${h.total}`}</span>
                <span className={cn("text-right tabular-nums", (h.erreurs > 0 || h.erreur) && "text-red-400")}>{h.erreur ? "échec" : h.erreurs}</span>
              </div>
            ))}
          </div>
        )}
      </Bloc>

      {edition && (
        <FenetreAlerte
          alerte={typeof edition === "string" ? null : edition}
          typeInitial={edition === "decolle" ? "decolle" : undefined}
          serveurs={d.serveurs_admin}
          dev={global}
          fermer={() => setEdition(null)}
          apres={charger}
        />
      )}
    </div>
  )
}

/** Choix du fuseau horaire : liste avec recherche. */
function ChoixFuseau({ actuel, modifiable, changer }: { actuel: string; modifiable: boolean; changer: (f: string) => void }) {
  const [liste, setListe] = useState<string[]>([])
  const [recherche, setRecherche] = useState("")
  const [ouvert, setOuvert] = useState(false)
  useEffect(() => {
    if (ouvert && !liste.length) api<string[]>("/controle/fuseaux").then(setListe).catch(() => {})
  }, [ouvert, liste.length])
  const visibles = useMemo(
    () => liste.filter((f) => f.toLowerCase().replace(/_/g, " ").includes(recherche.toLowerCase())).slice(0, 80),
    [liste, recherche],
  )
  if (!modifiable)
    return (
      <span className="flex items-center gap-2 text-sm text-muted-foreground" title="Réglé par un développeur">
        <Globe className="size-4" /> {actuel.replace(/_/g, " ")} ({decalage(actuel)})
      </span>
    )
  return (
    <Popover open={ouvert} onOpenChange={setOuvert}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" className="gap-2">
          <Globe /> {actuel.replace(/_/g, " ")} ({decalage(actuel)})
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80">
        <p className="mb-2 text-xs text-muted-foreground">
          Fuseau horaire du site : heures de relevé, « aujourd'hui », alertes et affichage le suivent, pour tout le monde.
        </p>
        <Input autoFocus value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher (Paris, New York, Dubai…)" className="mb-1 h-8" />
        <div className="max-h-72 overflow-y-auto">
          {!liste.length && <p className="px-2 py-2 text-xs text-muted-foreground">Chargement…</p>}
          {visibles.map((f) => (
            <button
              key={f}
              onClick={() => {
                setOuvert(false)
                if (f !== actuel) changer(f)
              }}
              className={cn("flex w-full justify-between rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted", f === actuel && "bg-muted")}
            >
              <span className="truncate">{f.replace(/_/g, " ")}</span>
              <span className="text-xs text-muted-foreground">{decalage(f)}</span>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  )
}

type Cibles = {
  comptes: { id: number; username: string }[]
  equipes: { id: number; nom: string; serveur: string | null }[]
  va: { id: number; nom: string }[]
}
type RouteDiscord = { admins: boolean; utilisateurs: boolean; mention: boolean }
type EtatDiscord = { salons: Partial<Record<"admins" | "utilisateurs", unknown>>; alertes: ({ id: number } & RouteDiscord)[] }

/** Créer ou modifier une alerte : type, seuil ou créneau, comptes visés, couleur, rôles. */
function FenetreAlerte({
  alerte,
  typeInitial,
  serveurs,
  dev,
  fermer,
  apres,
}: {
  alerte: Alerte | null
  typeInitial?: TypeAlerte
  serveurs: { id: number; nom: string }[]
  dev: boolean
  fermer: () => void
  apres: () => void
}) {
  const [f, setF] = useState<Omit<Alerte, "id" | "aujourdhui">>(
    alerte ?? {
      nom: typeInitial === "decolle" ? "Pub qui décolle" : TYPES_ALERTE[0].texte,
      type: typeInitial ?? "sans_pub",
      params: typeInitial === "decolle" ? { vues: 10000, heures: 3, delai: 30, intervalle: 30, relances: 6 } : { jours: 1 },
      couleur: COULEURS_ALERTE[0],
      roles: ["tl", "admin", "dev"],
      cible: { type: "tous", ids: [] },
      actif: true,
      serveur_id: dev ? null : (serveurs[0]?.id ?? null),
    },
  )
  const [cibles, setCibles] = useState<Cibles | null>(null)
  const [recherche, setRecherche] = useState("")
  const [texte, setTexte] = useState("")
  useEffect(() => {
    api<Cibles>(`/controle/cibles${f.serveur_id ? `?serveur_id=${f.serveur_id}` : ""}`).then(setCibles).catch(() => {})
  }, [f.serveur_id])
  // Transmettre au serveur (Discord) : réglé pour le serveur de l'alerte ; une alerte de tous les serveurs
  // l'applique à chaque serveur dont on est admin.
  const [discord, setDiscord] = useState<EtatDiscord | null>(null)
  const [route, setRoute] = useState<RouteDiscord>({ admins: false, utilisateurs: false, mention: false })
  const serveurDiscord = f.serveur_id ?? serveurs[0]?.id ?? null
  const transmettre = route.admins || route.utilisateurs
  useEffect(() => {
    setDiscord(null)
    if (!serveurDiscord) return
    api<EtatDiscord>(`/integrations/${serveurDiscord}`)
      .then((d) => {
        setDiscord(d)
        const r = alerte && d.alertes.find((x) => x.id === alerte.id)
        setRoute(r ? { admins: r.admins, utilisateurs: r.utilisateurs, mention: r.mention } : { admins: false, utilisateurs: false, mention: false })
      })
      .catch(() => {})
  }, [serveurDiscord, alerte])

  function choisirType(t: TypeAlerte) {
    const defauts: Record<TypeAlerte, Alerte["params"]> = {
      sans_pub: { jours: 1 },
      creneau: { debut: "20:00", fin: "21:00", jours_semaine: [0, 1, 2, 3, 4, 5, 6] },
      nouvelle_pub: {},
      vues_baisse: { pct: 40 },
      releve_rate: {},
      prive: {},
      va_min: { minimum: 5 },
      decolle: { vues: 10000, heures: 3, delai: 30, intervalle: 30, relances: 6 },
      sans_story: { heures: 24 },
      texte_requis: { textes: [], mode: "un", champs: ["username", "biographie"] },
    }
    const nomParDefaut = TYPES_ALERTE.find((x) => x.v === f.type)?.texte
    const cibleOk = t === "va_min" ? f.cible.type !== "comptes" : f.cible.type !== "va"
    setF({
      ...f,
      type: t,
      params: defauts[t],
      cible: cibleOk ? f.cible : { type: "tous", ids: [] },
      nom: !f.nom || f.nom === nomParDefaut ? (TYPES_ALERTE.find((x) => x.v === t)?.texte ?? "") : f.nom,
    })
  }
  const ids = f.cible.ids ?? []
  const basculerId = (id: number) => setF({ ...f, cible: { ...f.cible, ids: ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id] } })
  const jours = f.params.jours_semaine ?? [0, 1, 2, 3, 4, 5, 6]

  const textes = f.params.textes ?? []
  function ajouterTexte() {
    const x = texte.trim().toLowerCase()
    if (x && !textes.includes(x)) setF({ ...f, params: { ...f.params, textes: [...textes, x] } })
    setTexte("")
  }

  async function enregistrer() {
    try {
      const a = alerte
        ? await api<Alerte>(`/controle/alertes/${alerte.id}`, { methode: "PATCH", corps: f })
        : await api<Alerte>("/controle/alertes", { methode: "POST", corps: f })
      if (discord) {
        const cibles = f.serveur_id ? [f.serveur_id] : serveurs.map((s) => s.id)
        await Promise.all(
          cibles.map((id) => api(`/integrations/${id}/routage`, { methode: "PUT", corps: { cle: `alerte:${a.id}`, ...route } }).catch(() => {})),
        )
      }
      toast.success(alerte ? "Alerte modifiée" : "Alerte créée")
      apres()
      fermer()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl" overlayClassName="bg-black/50 backdrop-blur-sm">
        <DialogHeader>
          <DialogTitle>{alerte ? "Modifier l'alerte" : "Nouvelle alerte"}</DialogTitle>
          <DialogDescription>Les personnes des rôles choisis la voient dans leur cloche, pour les comptes qu'elles suivent.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label>Nom</Label>
            <Input value={f.nom} onChange={(e) => setF({ ...f, nom: e.target.value })} placeholder="Créneau du soir" maxLength={40} />
          </div>

          <div className="flex flex-col gap-1.5">
            <Label>Quand prévenir</Label>
            <div className="grid grid-cols-2 gap-1.5">
              {TYPES_ALERTE.map((t) => (
                <button
                  key={t.v}
                  type="button"
                  onClick={() => choisirType(t.v)}
                  title={t.aide}
                  className={cn("rounded-md border px-2.5 py-2 text-left text-sm hover:bg-muted/50", f.type === t.v && "border-sky-500 bg-sky-500/10 text-sky-300")}
                >
                  {t.texte}
                </button>
              ))}
            </div>
            <span className="text-xs text-muted-foreground">{TYPES_ALERTE.find((t) => t.v === f.type)?.aide}</span>
          </div>

          {f.type === "sans_pub" && (
            <label className="flex items-center gap-2 text-sm">
              Depuis <ChampNombre valeur={f.params.jours ?? 1} min={1} max={90} onChange={(v) => setF({ ...f, params: { ...f.params, jours: v } })} /> jour(s)
            </label>
          )}
          {f.type === "vues_baisse" && (
            <label className="flex items-center gap-2 text-sm">
              Plus de <ChampNombre valeur={f.params.pct ?? 40} min={5} max={100} pas={5} onChange={(v) => setF({ ...f, params: { ...f.params, pct: v } })} /> % de vues
              en moins
            </label>
          )}
          {f.type === "creneau" && (
            <div className="flex flex-col gap-2">
              <div className="flex items-center gap-2 text-sm">
                Entre <ChampHeure valeur={f.params.debut ?? "20:00"} onChange={(v) => setF({ ...f, params: { ...f.params, debut: v } })} />
                et <ChampHeure valeur={f.params.fin ?? "21:00"} onChange={(v) => setF({ ...f, params: { ...f.params, fin: v } })} />
              </div>
              <div className="flex gap-1">
                {JOURS.map((j, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() =>
                      setF({ ...f, params: { ...f.params, jours_semaine: jours.includes(i) ? jours.filter((x) => x !== i) : [...jours, i].sort() } })
                    }
                    className={cn("size-8 rounded-md border text-xs", jours.includes(i) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                  >
                    {j}
                  </button>
                ))}
              </div>
              <span className="text-xs text-muted-foreground">À la fin du créneau, le site relève les comptes visés puis prévient ceux qui n'ont rien publié.</span>
            </div>
          )}

          {f.type === "sans_story" && (
            <div className="flex flex-col gap-1 text-sm">
              <label className="flex items-center gap-2">
                Pas de story depuis <ChampNombre valeur={f.params.heures ?? 24} min={1} max={48} onChange={(v) => setF({ ...f, params: { ...f.params, heures: v } })} /> h
              </label>
              <span className="text-xs text-muted-foreground">
                Une story reste 24 h en ligne : 24 h = prévenir dès qu'il n'y a plus aucune story. Les comptes privés ne sont pas vérifiés.
              </span>
            </div>
          )}
          {f.type === "decolle" && (
            <div className="flex flex-col gap-2 text-sm">
              <label className="flex flex-wrap items-center gap-2">
                Si une pub fait
                <ChampNombre valeur={f.params.vues ?? 10000} min={100} max={100000000} pas={1000} onChange={(v) => setF({ ...f, params: { ...f.params, vues: v } })} />
                vues en moins de
                <ChampNombre valeur={f.params.heures ?? 3} min={1} max={48} onChange={(v) => setF({ ...f, params: { ...f.params, heures: v } })} /> h
              </label>
              <label className="flex flex-wrap items-center gap-2">
                Relever le compte de nouveau
                <ChampNombre valeur={f.params.relances ?? 6} min={0} max={24} onChange={(v) => setF({ ...f, params: { ...f.params, relances: v } })} />
                fois
              </label>
              {(f.params.relances ?? 0) > 0 && (
                <label className="flex flex-wrap items-center gap-2">
                  Le 1er dans
                  <ChampNombre valeur={f.params.delai ?? 30} min={5} max={720} pas={5} onChange={(v) => setF({ ...f, params: { ...f.params, delai: v } })} />
                  min, puis toutes les
                  <ChampNombre valeur={f.params.intervalle ?? 30} min={5} max={720} pas={5} onChange={(v) => setF({ ...f, params: { ...f.params, intervalle: v } })} />
                  min
                </label>
              )}
              <span className="text-xs text-muted-foreground">
                Reels et vidéos seulement (Instagram ne donne pas les vues des photos). Les relevés relancés passent avant la tournée normale :{" "}
                {f.params.relances ?? 0} relevé(s) de plus par pub qui décolle.
              </span>
            </div>
          )}
          {f.type === "va_min" && (
            <label className="flex items-center gap-2 text-sm">
              Moins de <ChampNombre valeur={f.params.minimum ?? 5} min={1} max={1000} onChange={(v) => setF({ ...f, params: { ...f.params, minimum: v } })} /> comptes
              suivis
            </label>
          )}
          {f.type === "texte_requis" && (
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-sm">Doit contenir</span>
                {textes.map((x) => (
                  <span key={x} className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs">
                    {x}
                    <button
                      type="button"
                      aria-label={`Retirer ${x}`}
                      onClick={() => setF({ ...f, params: { ...f.params, textes: textes.filter((y) => y !== x) } })}
                      className="text-muted-foreground hover:text-foreground"
                    >
                      ×
                    </button>
                  </span>
                ))}
                <Input
                  value={texte}
                  onChange={(e) => setTexte(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === ",") {
                      e.preventDefault()
                      ajouterTexte()
                    }
                  }}
                  onBlur={ajouterTexte}
                  placeholder="Ajouter un texte"
                  maxLength={60}
                  className="h-7 w-40 text-xs"
                />
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-sm">
                {(["un", "tous"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setF({ ...f, params: { ...f.params, mode: m } })}
                    className={cn("rounded-md border px-2.5 py-1 text-xs", (f.params.mode ?? "un") === m ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                  >
                    {m === "un" ? "Au moins un" : "Tous"}
                  </button>
                ))}
                <span className="ml-2 text-xs text-muted-foreground">Chercher dans</span>
                {CHAMPS_TEXTE.map((c) => {
                  const champs = f.params.champs ?? ["username"]
                  const pris = champs.includes(c.v)
                  return (
                    <button
                      key={c.v}
                      type="button"
                      onClick={() => setF({ ...f, params: { ...f.params, champs: pris ? champs.filter((x) => x !== c.v) : [...champs, c.v] } })}
                      className={cn("rounded-md border px-2.5 py-1 text-xs", pris ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                    >
                      {c.texte}
                    </button>
                  )
                })}
              </div>
              <span className="text-xs text-muted-foreground">
                Vérifié pour les comptes ajoutés à partir de maintenant, après leur 1er relevé (bio et lien). Majuscules et minuscules comptent pareil.
              </span>
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <Label>Serveur</Label>
            <Select
              value={f.serveur_id ? String(f.serveur_id) : "tous"}
              onValueChange={(v) => setF({ ...f, serveur_id: v === "tous" ? null : Number(v), cible: { type: "tous", ids: [] } })}
            >
              <SelectTrigger className="w-56">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {dev && <SelectItem value="tous">Tous les serveurs</SelectItem>}
                {serveurs.map((s) => (
                  <SelectItem key={s.id} value={String(s.id)}>{s.nom}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <span className="text-xs text-muted-foreground">L'alerte ne vise que les comptes suivis sur ce serveur.</span>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label>{f.type === "va_min" ? "VA visés" : "Comptes visés"}</Label>
            <Select value={f.cible.type} onValueChange={(v) => setF({ ...f, cible: { type: v as Alerte["cible"]["type"], ids: [] } })}>
              <SelectTrigger className="w-56">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="tous">{f.type === "va_min" ? "Tous les VA" : "Tous les comptes"}</SelectItem>
                <SelectItem value="equipes">Une ou plusieurs équipes</SelectItem>
                {f.type === "va_min" ? (
                  <SelectItem value="va">Des VA choisis</SelectItem>
                ) : (
                  f.type !== "texte_requis" && <SelectItem value="comptes">Des comptes choisis</SelectItem>
                )}
              </SelectContent>
            </Select>
            {f.cible.type === "va" && (
              <div className="flex max-h-32 flex-wrap gap-1 overflow-y-auto">
                {(cibles?.va ?? []).map((v) => (
                  <button
                    key={v.id}
                    type="button"
                    onClick={() => basculerId(v.id)}
                    className={cn("rounded-md border px-2 py-1 text-xs", ids.includes(v.id) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                  >
                    {v.nom}
                  </button>
                ))}
              </div>
            )}
            {f.cible.type === "equipes" && (
              <div className="flex flex-wrap gap-1">
                {(cibles?.equipes ?? []).map((e) => (
                  <button
                    key={e.id}
                    type="button"
                    onClick={() => basculerId(e.id)}
                    className={cn("rounded-md border px-2 py-1 text-xs", ids.includes(e.id) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                  >
                    {e.nom}
                  </button>
                ))}
              </div>
            )}
            {f.cible.type === "comptes" && (
              <div className="flex flex-col gap-1">
                <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher un compte" className="h-8" />
                <div className="flex max-h-32 flex-wrap gap-1 overflow-y-auto">
                  {(cibles?.comptes ?? [])
                    .filter((c) => ids.includes(c.id) || c.username.includes(recherche.toLowerCase()))
                    .slice(0, 60)
                    .map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => basculerId(c.id)}
                        className={cn("rounded-md border px-2 py-1 text-xs", ids.includes(c.id) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                      >
                        @{c.username}
                      </button>
                    ))}
                </div>
              </div>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label>Couleur</Label>
            <div className="flex gap-2">
              {COULEURS_ALERTE.map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-label={`Couleur ${c}`}
                  onClick={() => setF({ ...f, couleur: c })}
                  className={cn("size-7 rounded-full", f.couleur === c && "ring-2 ring-foreground ring-offset-2 ring-offset-background")}
                  style={{ background: c }}
                />
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label>Qui la voit</Label>
            <div className="flex gap-1.5">
              {ROLES_ALERTE.map((r) => (
                <button
                  key={r.v}
                  type="button"
                  onClick={() => setF({ ...f, roles: f.roles.includes(r.v) ? f.roles.filter((x) => x !== r.v) : [...f.roles, r.v] })}
                  className={cn("rounded-md border px-3 py-1.5 text-sm", f.roles.includes(r.v) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                >
                  {r.texte}
                </button>
              ))}
            </div>
            <span className="text-xs text-muted-foreground">TL : comptes de son équipe · Admin : comptes du serveur · Dev : tout · VA : ses propres comptes.</span>
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <Label>Transmettre au serveur</Label>
              <Interrupteur
                actif={transmettre}
                onChange={(v) => setRoute(v ? { ...route, admins: true } : { admins: false, utilisateurs: false, mention: false })}
                label="Transmettre au serveur"
              />
            </div>
            <span className="text-xs text-muted-foreground">
              Message Discord dans le salon des admins, une seule fois par problème
              {f.serveur_id ? "." : " (pour chacun de tes serveurs)."}
            </span>
            {transmettre && !discord && <span className="text-xs text-muted-foreground">Chargement…</span>}
            {transmettre && discord && (
              <>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ["admins", "Salon admins"],
                      ["utilisateurs", "Salon utilisateurs"],
                      ["mention", "Mentionner le VA"],
                    ] as const
                  ).map(([k, texteK]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setRoute({ ...route, [k]: !route[k] })}
                      className={cn(
                        "rounded-md border px-3 py-1.5 text-sm",
                        route[k] ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground",
                        k !== "mention" && !discord.salons[k] && "opacity-50",
                      )}
                    >
                      {texteK}
                    </button>
                  ))}
                </div>
                {!discord.salons.admins && !discord.salons.utilisateurs && (
                  <span className="text-xs text-amber-400">Aucun salon branché : à faire dans Administration › Intégrations.</span>
                )}
              </>
            )}
          </div>
        </div>
        <DialogFooter className="gap-2">
          {alerte && (
            <Button
              variant="ghost"
              className="mr-auto text-red-400"
              onClick={async () => {
                if (!confirm(`Supprimer l'alerte « ${alerte.nom} » et ses notifications ?`)) return
                try {
                  await api(`/controle/alertes/${alerte.id}`, { methode: "DELETE" })
                  toast.success("Alerte supprimée")
                  apres()
                  fermer()
                } catch (e) {
                  toast.error((e as Error).message)
                }
              }}
            >
              <Trash2 /> Supprimer
            </Button>
          )}
          <Button variant="outline" onClick={fermer}>Annuler</Button>
          <Button onClick={enregistrer} disabled={!f.nom.trim() || !f.roles.length}>
            {alerte ? "Enregistrer" : "Créer l'alerte"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
