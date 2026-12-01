// Développeurs : choisir une personne pour voir le site exactement comme elle (lecture seule).
// Recherche, filtre par serveur et par rôle, personnes regardées récemment, résultats en cartes.
import { useEffect, useMemo, useState } from "react"
import { Search } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api, definirVoirComme } from "@/lib/api"
import { NOMS_ROLES, nomUtilisateur } from "@/lib/noms"
import type { Personne, Role } from "@/lib/types"
import { cn } from "@/lib/utils"

const CLE_RECENTS = "dinos-tracking-voir-comme-recents"
type Filtre = Role | "tous"

function recents(): number[] {
  try {
    return JSON.parse(localStorage.getItem(CLE_RECENTS) || "[]")
  } catch {
    return []
  }
}

/** Ouvre le site comme cette personne (et la garde dans « Récemment »). */
export function voirCommePersonne(id: number) {
  localStorage.setItem(CLE_RECENTS, JSON.stringify([id, ...recents().filter((x) => x !== id)].slice(0, 6)))
  definirVoirComme(id)
  location.reload()
}

/** Le rôle le plus haut de la personne (sur le serveur choisi, ou partout). */
function rolePrincipal(p: Personne, serveur: string): Role | null {
  const places = p.serveurs.filter((s) => serveur === "tous" || String(s.serveur_id) === serveur)
  const roles = places.map((s) => s.role)
  return roles.includes("admin") ? "admin" : roles.includes("tl") ? "tl" : roles.includes("utilisateur") ? "utilisateur" : null
}

const NOM_COURT: Record<Role, string> = { admin: "Admin", tl: "TL", utilisateur: "VA" }

export function VoirComme({ moiId, ouvert, setOuvert }: { moiId: number; ouvert: boolean; setOuvert: (o: boolean) => void }) {
  const [gens, setGens] = useState<Personne[] | null>(null)
  const [recherche, setRecherche] = useState("")
  const [filtre, setFiltre] = useState<Filtre>("tous")
  const [serveur, setServeur] = useState("tous")

  useEffect(() => {
    if (ouvert) api<Personne[]>("/utilisateurs").then(setGens).catch((e) => toast.error(e.message))
  }, [ouvert])

  const serveurs = useMemo(() => {
    const m = new Map<number, string>()
    for (const p of gens ?? []) for (const s of p.serveurs) m.set(s.serveur_id, s.serveur_nom ?? s.guild_id)
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1], "fr"))
  }, [gens])

  // Personnes du serveur choisi (moi exclu)
  const dansServeur = (gens ?? []).filter((p) => p.id !== moiId && (serveur === "tous" || p.serveurs.some((s) => String(s.serveur_id) === serveur)))
  const compte = (f: Filtre) => (f === "tous" ? dansServeur.length : dansServeur.filter((p) => rolePrincipal(p, serveur) === f).length)
  const visibles = dansServeur.filter(
    (p) =>
      (filtre === "tous" || rolePrincipal(p, serveur) === filtre) &&
      `${p.nom ?? ""} ${p.username ?? ""}`.toLowerCase().includes(recherche.toLowerCase()),
  )
  const recemment = recents()
    .map((id) => (gens ?? []).find((p) => p.id === id))
    .filter((p): p is Personne => !!p && p.id !== moiId)

  const FILTRES: { v: Filtre; texte: string }[] = [
    { v: "tous", texte: "Tout le monde" },
    { v: "admin", texte: "Admins" },
    { v: "tl", texte: "TL" },
    { v: "utilisateur", texte: "VA / utilisateurs" },
  ]

  return (
    <Dialog open={ouvert} onOpenChange={setOuvert}>
      <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-2xl" overlayClassName="bg-black/50 backdrop-blur-sm">
        <DialogHeader>
          <DialogTitle>Voir le site comme…</DialogTitle>
          <DialogDescription>Tu vois exactement ce que voit la personne (ses serveurs, son rôle, ses comptes), en lecture seule.</DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap gap-2">
          <div className="relative min-w-48 flex-1">
            <Search className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher un nom" className="pl-8" autoFocus />
          </div>
          <Select value={serveur} onValueChange={setServeur}>
            <SelectTrigger className="w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="tous">Tous les serveurs</SelectItem>
              {serveurs.map(([id, nom]) => (
                <SelectItem key={id} value={String(id)}>{nom}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-wrap gap-1">
          {FILTRES.map((f) => (
            <Button key={f.v} size="sm" variant={filtre === f.v ? "secondary" : "ghost"} className="h-7 gap-1.5" onClick={() => setFiltre(f.v)}>
              {f.texte} <span className="text-xs text-muted-foreground">{compte(f.v)}</span>
            </Button>
          ))}
        </div>

        {recemment.length > 0 && !recherche && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">Récemment :</span>
            {recemment.map((p) => {
              const r = rolePrincipal(p, "tous")
              return (
                <button key={p.id} onClick={() => voirCommePersonne(p.id)} className="rounded-md bg-muted px-2.5 py-1 text-xs hover:bg-muted/70">
                  {nomUtilisateur(p)}
                  {r && <span className="text-muted-foreground"> · {NOM_COURT[r]}</span>}
                </button>
              )
            })}
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto">
          {gens === null ? (
            <p className="text-sm text-muted-foreground">Chargement…</p>
          ) : visibles.length === 0 ? (
            <p className="text-sm text-muted-foreground">Personne ne correspond.</p>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              {visibles.map((p) => {
                const places = p.serveurs.filter((s) => serveur === "tous" || String(s.serveur_id) === serveur)
                const r = rolePrincipal(p, serveur)
                const equipe = places.find((s) => s.groupe_nom)?.groupe_nom
                return (
                  <button
                    key={p.id}
                    onClick={() => voirCommePersonne(p.id)}
                    className="flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left hover:bg-muted/50"
                  >
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">
                      {nomUtilisateur(p).slice(0, 2).toUpperCase()}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">
                        {nomUtilisateur(p)} {p.username && <span className="text-xs font-normal text-muted-foreground">@{p.username}</span>}
                      </span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {p.developpeur
                          ? "Développeur"
                          : [r ? NOMS_ROLES[r] : "Aucun serveur", equipe ? `Équipe ${equipe}` : r && r !== "admin" ? "sans équipe" : null, `${p.nb_comptes} compte(s)`]
                              .filter(Boolean)
                              .join(" · ")}
                        {serveur === "tous" && places.length > 1 && ` · ${places.length} serveurs`}
                      </span>
                    </span>
                    {r && (
                      <span
                        className={cn(
                          "rounded-md px-1.5 py-0.5 text-[10px]",
                          r === "admin" ? "bg-sky-500/15 text-sky-300" : r === "tl" ? "bg-emerald-500/15 text-emerald-300" : "bg-muted text-muted-foreground",
                        )}
                      >
                        {NOM_COURT[r]}
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
