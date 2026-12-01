// Page Équipe (plein écran) : les équipes en mosaïque (à gauche, défilent) et les personnes sans équipe (à droite).
// Admin : crée, renomme, supprime les équipes et y place les gens. TL : voit son équipe (lecture seule).
import { useCallback, useEffect, useMemo, useState } from "react"
import { Check, MoreHorizontal, Pencil, Plus, Trash2, X } from "lucide-react"
import { toast } from "sonner"

import { oublierMembres } from "@/components/ChoixProprietaire"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { nomServeur, nomUtilisateur } from "@/lib/noms"
import type { Groupe, Membre, Moi, ServeurAcces } from "@/lib/types"
import { cn } from "@/lib/utils"

function Initiales({ m }: { m: Membre }) {
  return (
    <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-[10px] font-semibold">
      {nomUtilisateur(m).slice(0, 2).toUpperCase()}
    </span>
  )
}

const pluriel = (n: number, mot: string) => `${n} ${mot}${n > 1 ? "s" : ""}`

export function Equipe({ moi, serveurs }: { moi: Moi; serveurs: ServeurAcces[] }) {
  // Les serveurs où la personne est admin ou TL
  const geres = serveurs.filter((s) => moi.developpeur || s.role !== "utilisateur")
  const [serveurId, setServeurId] = useState<number | undefined>(geres[0]?.id)
  const serveur = geres.find((s) => s.id === serveurId)
  const admin = (moi.developpeur || serveur?.role === "admin") && !moi.vu_par

  const [membres, setMembres] = useState<Membre[] | null>(null)
  const [groupes, setGroupes] = useState<Groupe[]>([])
  const [nouveau, setNouveau] = useState("")
  const [aSupprimer, setASupprimer] = useState<Groupe | null>(null)

  useEffect(() => {
    if (!geres.some((s) => s.id === serveurId)) setServeurId(geres[0]?.id)
  }, [geres, serveurId])

  const garderMembres = useDerniereReponse()
  const garderGroupes = useDerniereReponse()
  const charger = useCallback(() => {
    if (!serveurId) return
    garderMembres(api<Membre[]>(`/serveurs/${serveurId}/membres`)).then(setMembres).catch((e) => toast.error(e.message))
    garderGroupes(api<Groupe[]>(`/serveurs/${serveurId}/groupes`)).then(setGroupes).catch((e) => toast.error(e.message))
  }, [serveurId, garderMembres, garderGroupes])
  useEffect(() => {
    setMembres(null)
    charger()
  }, [charger])

  const base = `/serveurs/${serveurId}`
  const sansEquipe = useMemo(
    () => (membres ?? []).filter((m) => !m.groupe_id && m.role === "utilisateur" && m.actif && !m.developpeur),
    [membres],
  )

  async function action(promesse: Promise<unknown>, succes: string) {
    try {
      await promesse
      oublierMembres(serveurId)
      toast.success(succes)
      charger()
      return true
    } catch (e) {
      toast.error((e as Error).message)
      charger()
      return false
    }
  }

  const placer = (gens: Membre[], g: Groupe) =>
    action(
      Promise.all(gens.map((m) => api(`${base}/membres/${m.id}`, { methode: "PATCH", corps: { groupe_id: g.id } }))),
      gens.length === 1 ? `${nomUtilisateur(gens[0])} ajouté à ${g.nom}` : `${gens.length} personnes ajoutées à ${g.nom}`,
    )
  const retirer = (m: Membre) =>
    action(api(`${base}/membres/${m.id}`, { methode: "PATCH", corps: { groupe_id: null } }), `${nomUtilisateur(m)} n'a plus d'équipe`)
  const renommer = (g: Groupe, nom: string) => action(api(`${base}/groupes/${g.id}`, { methode: "PATCH", corps: { nom } }), "Équipe renommée")

  if (geres.length === 0) {
    return <p className="p-6 text-sm text-muted-foreground">Tu n'es admin ou TL sur aucun des serveurs sélectionnés.</p>
  }

  const nbMembres = (membres ?? []).filter((m) => m.groupe_id).length

  return (
    <div className="page min-h-0 flex-1">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Équipe</h2>
          <p className="description-page">Les équipes du serveur et leurs membres.</p>
        </div>
        {membres && (
          <span className="text-sm text-muted-foreground">
            {pluriel(groupes.length, "équipe")} · {pluriel(nbMembres, "membre")}
            {admin && ` · ${sansEquipe.length} sans équipe`}
          </span>
        )}
        {geres.length > 1 && (
          <Select value={serveurId ? String(serveurId) : undefined} onValueChange={(v) => setServeurId(Number(v))}>
            <SelectTrigger size="sm" className="w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {geres.map((s) => (
                <SelectItem key={s.id} value={String(s.id)}>{nomServeur(s)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <span className="flex-1" />
        {admin && (
          <form
            className="flex gap-2"
            onSubmit={async (ev) => {
              ev.preventDefault()
              if (await action(api(`${base}/groupes`, { methode: "POST", corps: { nom: nouveau } }), `Équipe « ${nouveau} » créée`)) setNouveau("")
            }}
          >
            <Input value={nouveau} onChange={(e) => setNouveau(e.target.value)} placeholder="Nouvelle équipe" className="h-8 w-48" required />
            <Button type="submit" size="sm">
              <Plus /> Créer
            </Button>
          </form>
        )}
      </div>

      {membres === null ? (
        <Skeleton className="flex-1" />
      ) : (
        <div className={cn("grid min-h-0 flex-1 gap-4", admin && "lg:grid-cols-[minmax(0,1fr)_280px]")}>
          {/* Les équipes, en mosaïque : chaque carte prend la hauteur de son contenu */}
          <div className="min-h-0 overflow-y-auto pr-1">
            {groupes.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {admin ? "Aucune équipe. Crée la première en haut à droite." : "Tu n'as pas encore d'équipe sur ce serveur."}
              </p>
            ) : (
              <div className="columns-1 gap-3 md:columns-2 xl:columns-3 2xl:columns-4">
                {groupes.map((g) => (
                  <CarteEquipe
                    key={g.id}
                    g={g}
                    membres={membres.filter((m) => m.groupe_id === g.id)}
                    admin={admin}
                    sansEquipe={sansEquipe}
                    placer={(gens) => placer(gens, g)}
                    retirer={retirer}
                    renommer={(nom) => renommer(g, nom)}
                    supprimer={() => setASupprimer(g)}
                  />
                ))}
              </div>
            )}
          </div>

          {admin && (
            <aside className="flex min-h-0 flex-col panneau">
              <div className="flex items-center gap-2 border-b px-4 py-3 text-sm font-medium">
                Sans équipe
                <span className="rounded-md bg-amber-500/15 px-1.5 text-xs text-amber-400">{sansEquipe.length}</span>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto p-2">
                {sansEquipe.length === 0 ? (
                  <p className="px-2 py-1 text-sm text-muted-foreground">Tout le monde a une équipe.</p>
                ) : (
                  sansEquipe.map((m) => (
                    <Popover key={m.id}>
                      <PopoverTrigger asChild>
                        <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted/60 data-[state=open]:bg-muted">
                          <Initiales m={m} />
                          <span className="min-w-0 flex-1 truncate">{nomUtilisateur(m)}</span>
                          <span className="text-xs text-muted-foreground">{pluriel(m.nb_comptes, "compte")}</span>
                        </button>
                      </PopoverTrigger>
                      <PopoverContent side="left" align="start" className="w-52 p-1">
                        <div className="px-2 py-1 text-xs text-muted-foreground">Mettre {nomUtilisateur(m)} dans</div>
                        {groupes.length === 0 && <div className="px-2 py-1 text-sm text-muted-foreground">Aucune équipe.</div>}
                        <div className="max-h-72 overflow-y-auto">
                          {groupes.map((g) => (
                            <button key={g.id} className="w-full truncate rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted" onClick={() => placer([m], g)}>
                              {g.nom}
                            </button>
                          ))}
                        </div>
                      </PopoverContent>
                    </Popover>
                  ))
                )}
              </div>
            </aside>
          )}
        </div>
      )}

      <AlertDialog open={aSupprimer !== null} onOpenChange={(o) => !o && setASupprimer(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Supprimer l'équipe « {aSupprimer?.nom} » ?</AlertDialogTitle>
            <AlertDialogDescription>
              Ses {aSupprimer?.nb_membres} membre(s) se retrouvent sans équipe. Leurs comptes Instagram ne sont pas touchés.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => aSupprimer && action(api(`${base}/groupes/${aSupprimer.id}`, { methode: "DELETE" }), "Équipe supprimée")}
            >
              Supprimer
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function CarteEquipe({
  g,
  membres,
  admin,
  sansEquipe,
  placer,
  retirer,
  renommer,
  supprimer,
}: {
  g: Groupe
  membres: Membre[]
  admin: boolean
  sansEquipe: Membre[]
  placer: (gens: Membre[]) => Promise<boolean>
  retirer: (m: Membre) => void
  renommer: (nom: string) => Promise<boolean>
  supprimer: () => void
}) {
  const [edition, setEdition] = useState<string | null>(null)
  const tls = membres.filter((m) => m.role === "tl")
  const autres = membres.filter((m) => m.role !== "tl")
  const comptes = membres.reduce((t, m) => t + m.nb_comptes, 0)

  return (
    <div className="mb-3 break-inside-avoid panneau p-4">
      <div className="flex items-center gap-2">
        {edition !== null ? (
          <form
            className="flex flex-1 gap-1"
            onSubmit={async (ev) => {
              ev.preventDefault()
              if (await renommer(edition)) setEdition(null)
            }}
          >
            <Input value={edition} onChange={(e) => setEdition(e.target.value)} className="h-7" autoFocus />
            <Button type="submit" size="icon-sm" aria-label="Valider"><Check /></Button>
            <Button type="button" size="icon-sm" variant="ghost" aria-label="Annuler" onClick={() => setEdition(null)}><X /></Button>
          </form>
        ) : (
          <>
            <span className="min-w-0 flex-1 truncate font-medium">{g.nom}</span>
            <span className="text-xs text-muted-foreground">{pluriel(comptes, "compte")}</span>
            {admin && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="ghost" size="icon-sm" aria-label={`Options de ${g.nom}`} className="-mr-2 size-7">
                    <MoreHorizontal />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => setEdition(g.nom)}>
                    <Pencil /> Renommer
                  </DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onSelect={supprimer}>
                    <Trash2 /> Supprimer
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </>
        )}
      </div>
      <div className={cn("text-xs", tls.length ? "text-muted-foreground" : "text-amber-400")}>
        {tls.length ? `TL ${tls.map(nomUtilisateur).join(", ")}` : "Pas de TL"}
      </div>

      {autres.length === 0 ? (
        <p className="mt-3 text-xs text-muted-foreground">Aucun membre</p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {autres.map((m) => (
            <span
              key={m.id}
              className={cn("group inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs", !m.actif && "opacity-50")}
              title={`${pluriel(m.nb_comptes, "compte")}${m.actif ? "" : " · désactivé"}`}
            >
              {nomUtilisateur(m)}
              {admin && (
                <button
                  aria-label={`Retirer ${nomUtilisateur(m)} de ${g.nom}`}
                  className="-mr-1 hidden rounded text-muted-foreground hover:text-foreground group-hover:inline-flex"
                  onClick={() => retirer(m)}
                >
                  <X className="size-3" />
                </button>
              )}
            </span>
          ))}
        </div>
      )}

      <div className="mt-3 flex items-center justify-between border-t pt-2 text-xs text-muted-foreground">
        <span>{pluriel(autres.length, "membre")}</span>
        {admin && <AjoutMembres equipe={g.nom} candidats={sansEquipe} placer={placer} />}
      </div>
    </div>
  )
}

/** Petit bouton « Ajouter » d'une carte : on coche plusieurs personnes sans équipe et on les ajoute d'un coup. */
function AjoutMembres({ equipe, candidats, placer }: { equipe: string; candidats: Membre[]; placer: (gens: Membre[]) => Promise<boolean> }) {
  const [ouvert, setOuvert] = useState(false)
  const [choix, setChoix] = useState<Set<number>>(new Set())
  const [recherche, setRecherche] = useState("")
  const visibles = candidats.filter((m) => `${m.nom ?? ""} ${m.username ?? ""}`.toLowerCase().includes(recherche.toLowerCase()))

  function basculer(id: number) {
    const s = new Set(choix)
    if (s.has(id)) s.delete(id)
    else s.add(id)
    setChoix(s)
  }

  return (
    <Popover
      open={ouvert}
      onOpenChange={(o) => {
        setOuvert(o)
        if (!o) {
          setChoix(new Set())
          setRecherche("")
        }
      }}
    >
      <PopoverTrigger asChild>
        <button className="inline-flex items-center gap-1 rounded px-1 hover:text-foreground data-[state=open]:text-foreground">
          <Plus className="size-3" /> Ajouter
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-60">
        {candidats.length === 0 ? (
          <p className="px-1 py-1 text-sm text-muted-foreground">Personne sans équipe.</p>
        ) : (
          <>
            <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher" className="mb-1 h-8" />
            <div className="px-1 py-1 text-xs text-muted-foreground">Sans équipe · {candidats.length}</div>
            <div className="max-h-64 overflow-y-auto">
              {visibles.map((m) => (
                <button
                  key={m.id}
                  onClick={() => basculer(m.id)}
                  className={cn("flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-sm hover:bg-muted", choix.has(m.id) && "bg-muted")}
                >
                  <span
                    className={cn(
                      "flex size-4 shrink-0 items-center justify-center rounded border",
                      choix.has(m.id) && "border-primary bg-primary text-primary-foreground",
                    )}
                  >
                    {choix.has(m.id) && <Check className="size-3" />}
                  </span>
                  <Initiales m={m} />
                  <span className="truncate">{nomUtilisateur(m)}</span>
                </button>
              ))}
            </div>
            <Button
              size="sm"
              className="mt-2 w-full"
              disabled={choix.size === 0}
              onClick={async () => {
                if (await placer(candidats.filter((m) => choix.has(m.id)))) setOuvert(false)
                setChoix(new Set())
              }}
            >
              {choix.size === 0 ? `Choisis qui ajouter à ${equipe}` : choix.size === 1 ? "Ajouter 1 personne" : `Ajouter ${choix.size} personnes`}
            </Button>
          </>
        )}
      </PopoverContent>
    </Popover>
  )
}
