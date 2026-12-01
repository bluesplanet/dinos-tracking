// Fiche d'un compte (vue « Comptes », à droite) : 6 chiffres, vues par jour, pubs suivies, publications.
import { useCallback, useEffect, useState } from "react"
import { BarChart3, Eye, ExternalLink, Film, ImageOff, MoreHorizontal, RefreshCw, Star, Target, Trash2, TrendingUp, UserPlus, Users } from "lucide-react"
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { Avatar } from "@/components/Avatar"
import { FenetreMetriques } from "@/components/FenetreMetriques"
import { FenetrePublication } from "@/components/FenetrePublication"
import { PanneauPubsSuivies, usePubsSuivies } from "@/components/PubsSuivies"
import { FenetreRetrait, MOTIFS } from "@/components/FenetreRetrait"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { BASE_API } from "@/lib/auth"
import { compact, fuseau, ilYa, jourCourt, signe } from "@/lib/format"
import { nomUtilisateur } from "@/lib/noms"
import type { FicheCompte as Fiche, Moi } from "@/lib/types"
import { cn } from "@/lib/utils"

const configVues = { vues: { label: "Vues", color: "#3b82f6" } } satisfies ChartConfig

/** « mar. 25/11 · 19:42 » : jour et heure de publication, dans le fuseau du site. */
function datePub(iso: string) {
  const d = new Date(iso)
  const jour = d.toLocaleDateString("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit", timeZone: fuseau() })
  const h = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: fuseau() })
  return `${jour} · ${h}`
}

export function FicheCompte({
  username,
  moi,
  version,
  relever,
  onChange,
  ouvrirPersonne,
  lectureSeule: lectureSeuleForcee = false,
}: {
  lectureSeule?: boolean // Corbeille : on regarde, on ne modifie rien
  username: string
  moi: Moi
  version: number
  relever: (username: string) => void
  onChange: () => void // favori ajouté / compte retiré : la liste se recharge
  ouvrirPersonne?: (id: number) => void // clic sur le propriétaire (admin / TL / développeur)
}) {
  const [fiche, setFiche] = useState<Fiche | null>(null)
  const [tout, setTout] = useState(false)
  const [pub, setPub] = useState<string | null>(null) // fenêtre d'une publication
  const [retrait, setRetrait] = useState<{ id: number; serveur: string | null } | null>(null)
  const [metriques, setMetriques] = useState(false)
  const fermerPub = useCallback(() => setPub(null), [])
  const suivies = usePubsSuivies(username)
  const [haut, setHaut] = useState<Haut | null>(null)
  const garderHaut = useDerniereReponse()
  const garderFiche = useDerniereReponse()
  useEffect(() => {
    setHaut(null)
    garderHaut(api<Haut>(`/comptes/${encodeURIComponent(username)}/metriques?court=1`)).then(setHaut).catch(() => {})
  }, [username, version, garderHaut])

  useEffect(() => {
    setFiche(null)
    setTout(false)
    garderFiche(api<Fiche>(`/comptes/${encodeURIComponent(username)}/fiche?jours=30`)).then(setFiche).catch((e) => toast.error(e.message))
  }, [username, version, garderFiche])

  if (!fiche) {
    return (
      <div className="flex flex-col gap-4 p-6">
        <Skeleton className="h-12 w-64" />
        <div className="grid grid-cols-3 gap-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20" />)}</div>
        <Skeleton className="h-48" />
        <Skeleton className="h-64" />
      </div>
    )
  }

  const actifs = fiche.suivis.filter((s) => s.actif)
  const proprio = actifs[0] ?? fiche.suivis[0]
  const lectureSeule = !!moi.vu_par || lectureSeuleForcee
  const retireLe = actifs.length === 0 ? fiche.suivis.find((s) => s.retire_le) : undefined

  async function basculerFavori() {
    try {
      await api(`/comptes/${encodeURIComponent(fiche!.username)}/favori`, { methode: fiche!.favori ? "DELETE" : "PUT" })
      setFiche((f) => (f ? { ...f, favori: !f.favori } : f))
      onChange()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  function retirer(suiviId: number, serveur: string | null) {
    setRetrait({ id: suiviId, serveur })
  }

  const publications = tout ? fiche.publications : fiche.publications.slice(0, 6)

  return (
    <div className="flex flex-col gap-5 p-4 md:p-6">
      {retrait && (
        <FenetreRetrait
          username={fiche.username}
          suiviId={retrait.id}
          serveur={actifs.length > 1 ? retrait.serveur : null}
          fermer={() => setRetrait(null)}
          apres={onChange}
        />
      )}
      {retireLe && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-200">
          Compte retiré le {new Date(retireLe.retire_le!).toLocaleDateString("fr-FR")}
          {retireLe.motif ? ` · ${MOTIFS.find((m) => m.v === retireLe.motif)?.texte ?? retireLe.motif}` : ""} : ses chiffres sont gardés, en lecture seule.
        </div>
      )}
      {/* En-tête */}
      <div className="flex items-center gap-3">
        <Avatar username={fiche.username} photo={fiche.photo} taille={48} />
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <a
              href={`https://www.instagram.com/${encodeURIComponent(fiche.username)}/`}
              target="_blank"
              rel="noreferrer"
              className="truncate text-lg font-semibold hover:underline"
            >
              @{fiche.username}
            </a>
            <ExternalLink className="size-3.5 shrink-0 text-muted-foreground" />
            {fiche.demo && <Badge variant="outline">démo</Badge>}
            {fiche.urgent && <Badge variant="outline" className="border-red-500/50 text-red-400">{fiche.urgent}</Badge>}
          </div>
          <div className="truncate text-sm text-muted-foreground">
            {proprio?.proprietaire_id != null &&
              (ouvrirPersonne ? (
                <button className="text-sky-400 hover:underline" onClick={() => ouvrirPersonne(proprio.proprietaire_id!)}>
                  {proprio.proprietaire_id === moi.id ? "À moi" : `à ${nomUtilisateur({ nom: proprio.proprietaire_nom, username: proprio.proprietaire_username })}`}
                </button>
              ) : proprio.proprietaire_id === moi.id ? (
                "À moi"
              ) : (
                `à ${nomUtilisateur({ nom: proprio.proprietaire_nom, username: proprio.proprietaire_username })}`
              ))}
            {" · "}
            {fiche.derniere_erreur ? <span className="text-red-400">dernier relevé raté</span> : `relevé ${ilYa(fiche.dernier_releve)}`}
            {fiche.cree_le && ` · créé en ${fiche.cree_le}`}
            {fiche.stories_le && (
              <>
                {" · "}
                <span className={cn(!fiche.stories_actives && "text-amber-400")}>
                  {fiche.stories_actives
                    ? `${fiche.stories_actives} story${fiche.stories_actives > 1 ? "s" : ""} en ligne`
                    : fiche.derniere_story
                      ? `aucune story (dernière ${ilYa(fiche.derniere_story)})`
                      : "aucune story"}
                </span>
              </>
            )}
          </div>
        </div>
        <div className="ml-auto flex items-center gap-1">
          <Button variant="ghost" size="icon" title="Métriques du compte" aria-label="Métriques du compte" onClick={() => setMetriques(true)}>
            <BarChart3 />
          </Button>
          <Button variant="ghost" size="icon" aria-label={fiche.favori ? "Retirer des favoris" : "Ajouter aux favoris"} onClick={basculerFavori} disabled={lectureSeule}>
            <Star className={cn(fiche.favori && "fill-amber-400 text-amber-400")} />
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Plus d'actions">
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-auto min-w-0 whitespace-nowrap [&_[role=menuitem]]:gap-2 [&_[role=menuitem]]:py-1 [&_[role=menuitem]]:text-xs [&_svg]:size-3.5">
              <DropdownMenuItem disabled={fiche.demo || lectureSeule} onSelect={() => relever(fiche.username)}>
                <RefreshCw /> Relever
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              {actifs.map((s) => (
                <DropdownMenuItem key={s.id} variant="destructive" disabled={lectureSeule} onSelect={() => retirer(s.id, s.serveur_nom)}>
                  <Trash2 /> Ne plus suivre{actifs.length > 1 ? ` sur ${s.serveur_nom}` : ""}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {/* 6 chiffres */}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
        <Tuile icone={<TrendingUp />} titre="Vues sur 7 jours" valeur={compact(haut?.tendance.vues_7j)} evolution={haut?.tendance.vues_variation} aide="Comparé aux 7 jours d'avant" />
        <Tuile icone={<Film />} titre="Vues d'un reel habituel" valeur={compact(haut?.habitude)} aide="Ce que fait un reel normal de ce compte (la moitié font plus, la moitié moins)" />
        <Tuile
          icone={<UserPlus />}
          titre="Nouveaux abonnés (7 j)"
          valeur={haut?.tendance.abonnes_7j == null ? "–" : signe(haut.tendance.abonnes_7j)}
          evolution={haut?.tendance.abonnes_variation}
        />
        <Tuile icone={<Target />} titre="Abonnés touchés" valeur={haut?.tendance.portee == null ? "–" : `${Math.round(haut.tendance.portee * 100)} %`} aide="Vues d'un reel habituel comparées au nombre d'abonnés" />
        <Tuile icone={<Users />} titre="Abonnés (30 j)" valeur={compact(fiche.abonnes)} evolution={fiche.gain_pct} />
        <Tuile icone={<Eye />} titre="Vues depuis le suivi" valeur={compact(fiche.vues_total)} aide="Toutes les vues des pubs relevées" />
      </div>

      {/* Vues par jour */}
      <Card className="gap-2 py-4">
        <CardHeader className="px-4">
          <CardTitle className="text-sm">Vues par jour</CardTitle>
        </CardHeader>
        <CardContent className="px-4">
          <ChartContainer config={configVues} className="h-44 w-full">
            <BarChart data={fiche.vues_par_jour} margin={{ left: 0, right: 4 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="jour" tickLine={false} axisLine={false} tickMargin={8} tickFormatter={jourCourt} minTickGap={20} />
              <YAxis tickLine={false} axisLine={false} width={44} tickFormatter={(v) => compact(v)} />
              <ChartTooltip
                cursor={false}
                content={
                  <ChartTooltipContent
                    labelFormatter={(_, p) => {
                      const d = p?.[0]?.payload as { jour: string; posts: number } | undefined
                      return d ? `${jourCourt(d.jour)} · ${d.posts} post(s)` : ""
                    }}
                  />
                }
              />
              <Bar dataKey="vues" fill="var(--color-vues)" radius={3} />
            </BarChart>
          </ChartContainer>
        </CardContent>
      </Card>

      {/* Pubs suivies (relevés à 1 h, 3 h, 24 h) */}
      <PanneauPubsSuivies d={suivies.d} suivre={suivies.suivre} arreter={suivies.arreter} lectureSeule={lectureSeule || fiche.demo} />

      {/* Publications */}
      <div className="flex flex-col">
        {fiche.publications.length === 0 && <p className="text-sm text-muted-foreground">Aucune publication relevée pour l'instant.</p>}
        {publications.map((p) => (
          <div
            key={p.pk}
            role="button"
            tabIndex={0}
            onClick={() => setPub(p.pk)}
            onKeyDown={(e) => e.key === "Enter" && setPub(p.pk)}
            className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-2 hover:bg-muted/50"
          >
            {p.miniature ? (
              <img loading="lazy" src={`${BASE_API}/images/${encodeURIComponent(p.miniature)}`} alt="" className="size-11 shrink-0 rounded-md object-cover" />
            ) : (
              <div className="flex size-11 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
                <ImageOff className="size-4" />
              </div>
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm">{p.legende || <span className="text-muted-foreground">Sans légende</span>}</div>
              <div className="text-xs text-muted-foreground">{datePub(p.publie_le)} · {ilYa(p.publie_le)}</div>
            </div>
            <div className="text-right text-sm font-medium tabular-nums">
              {p.vues == null ? (
                <span title="Instagram ne donne les vues des photos et carrousels qu'au propriétaire du compte">
                  {p.likes == null ? "–" : `${compact(p.likes)} likes`}
                  <span className="block text-[11px] font-normal text-muted-foreground">vues non publiques</span>
                </span>
              ) : (
                `${compact(p.vues)} vues`
              )}
            </div>
            {!fiche.demo && !lectureSeule && suivies.d && (() => {
              const suivie = suivies.d.pubs.find((s) => s.pk === p.pk && s.etat === "actif")
              const tropVieille = Date.now() - new Date(p.publie_le).getTime() > suivies.d.reglage.age_max_heures * 3600_000
              if (suivie)
                return (
                  <span className="flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/10 px-2 py-1 text-xs text-sky-300">
                    <Eye className="size-3.5" /> Suivie
                  </span>
                )
              if (tropVieille) return null
              return (
                <Button
                  size="sm"
                  variant="outline"
                  className="h-8"
                  title="Relevés de cette pub à 1 h, 3 h et 24 h"
                  onClick={(e) => {
                    e.stopPropagation()
                    suivies.suivre({ pk: p.pk })
                  }}
                >
                  <Eye /> Suivre
                </Button>
              )
            })()}
            <Button asChild variant="outline" size="sm" className="rounded-full">
              <a href={p.lien} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>Voir</a>
            </Button>
          </div>
        ))}
        {!tout && fiche.publications.length > 6 && (
          <Button variant="ghost" size="sm" className="self-start" onClick={() => setTout(true)}>
            Afficher plus
          </Button>
        )}
      </div>
      <FenetrePublication pk={pub} fermer={fermerPub} />
      <FenetreMetriques username={fiche.username} ouvert={metriques} fermer={() => setMetriques(false)} />
    </div>
  )
}

type Haut = {
  habitude: number | null
  tendance: { vues_7j: number; vues_variation: number | null; abonnes_7j: number | null; abonnes_variation: number | null; portee: number | null }
}

/** Une des 6 tuiles du haut (variante B : icône, petit titre, chiffre, évolution en couleur). */
function Tuile({ icone, titre, valeur, evolution, aide }: { icone: React.ReactNode; titre: string; valeur: string; evolution?: number | null; aide?: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl bg-muted/50 px-3 py-2.5" title={aide}>
      <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-background text-muted-foreground [&_svg]:size-4">{icone}</div>
      <div className="min-w-0">
        <div className="text-xs leading-tight text-muted-foreground">{titre}</div>
        <div className="flex items-baseline gap-1.5 text-lg font-semibold tabular-nums">
          {valeur}
          {evolution != null && (
            <span className={cn("text-xs font-medium", evolution >= 0 ? "text-emerald-400" : "text-red-400")}>
              {evolution >= 0 ? "+" : ""}
              {String(Math.round(evolution * 10) / 10).replace(".", ",")} %
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

export function Chiffre({ titre, valeur, detail, couleur }: { titre: string; valeur: string; detail?: string; couleur?: number | null }) {
  return (
    <div className="rounded-xl bg-muted/50 px-4 py-3">
      <div className="text-xs text-muted-foreground">{titre}</div>
      <div
        className={cn(
          "text-2xl font-semibold tabular-nums",
          couleur != null && couleur > 0 && "text-emerald-400",
          couleur != null && couleur < 0 && "text-red-400",
        )}
      >
        {valeur}
      </div>
      {detail && <div className="text-xs text-muted-foreground">{detail}</div>}
    </div>
  )
}
