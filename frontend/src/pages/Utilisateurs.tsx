// Page Utilisateurs (plein écran, admins et développeurs) : rôles, équipe, désactiver, bannir.
// Hiérarchie : Développeur > Admin > TL > Utilisateur. Un dev donne tous les rôles ; un admin seulement TL
// ou Utilisateur, et ne touche pas à quelqu'un de son niveau ou au-dessus. Admins et devs n'ont pas d'équipe.
import { useCallback, useEffect, useMemo, useState } from "react"
import { ArrowDown, ArrowUp, Ban, Check, Lock, MoreHorizontal, Search, TriangleAlert, Undo2 } from "lucide-react"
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { ilYa } from "@/lib/format"
import { nomServeur, nomUtilisateur } from "@/lib/noms"
import type { Groupe, Membre, Moi, ServeurAcces } from "@/lib/types"
import { cn } from "@/lib/utils"

type RoleAffiche = "developpeur" | "admin" | "tl" | "utilisateur"
const NIVEAU: Record<RoleAffiche, number> = { utilisateur: 0, tl: 1, admin: 2, developpeur: 3 }
const NOM: Record<RoleAffiche, string> = { developpeur: "Développeur", admin: "Admin", tl: "TL", utilisateur: "Utilisateur" }
const COULEUR: Record<RoleAffiche, string> = {
  developpeur: "bg-violet-500/15 text-violet-300",
  admin: "bg-sky-500/15 text-sky-300",
  tl: "bg-emerald-500/15 text-emerald-300",
  utilisateur: "bg-muted text-muted-foreground",
}
const SANS_EQUIPE = "aucune"
const COLONNES = "grid-cols-[minmax(0,2fr)_160px_minmax(0,1.2fr)_80px_130px_40px]"

type Filtre = "tous" | RoleAffiche | "sans_equipe" | "desactives" | "bannis"
type ColonneTri = "nom" | "role" | "equipe" | "comptes" | "connexion"
type Tri = { col: ColonneTri; desc: boolean }

/** Valeur de tri d'une personne pour une colonne (les vides vont toujours à la fin). */
function cleTri(m: Membre, col: ColonneTri): string | number | null {
  switch (col) {
    case "nom":
      return (m.nom || m.username || "").toLowerCase()
    case "role":
      return NIVEAU[m.developpeur ? "developpeur" : m.role]
    case "equipe":
      return m.groupe_nom ? m.groupe_nom.toLowerCase() : null
    case "comptes":
      return m.nb_comptes
    case "connexion":
      return m.derniere_connexion ? new Date(m.derniere_connexion).getTime() : null
  }
}

const roleDe = (m: Membre): RoleAffiche => (m.developpeur ? "developpeur" : m.role)
const pluriel = (n: number, mot: string) => `${n} ${mot}${n > 1 ? "s" : ""}`
const aUneEquipe = (m: Membre) => !m.developpeur && (m.role === "tl" || m.role === "utilisateur")
/** Vrai si m est le seul TL (actif) de son équipe. */
const seulTl = (m: Membre, tous: Membre[]) =>
  m.role === "tl" && !!m.groupe_id && !tous.some((x) => x.id !== m.id && x.role === "tl" && x.groupe_id === m.groupe_id && x.actif)

export function Utilisateurs({ moi, serveurs }: { moi: Moi; serveurs: ServeurAcces[] }) {
  const geres = serveurs.filter((s) => moi.developpeur || s.role === "admin")
  const [serveurId, setServeurId] = useState<number | undefined>(geres[0]?.id)
  const lecture = !!moi.vu_par
  const moiDev = moi.developpeur && !lecture
  const monNiveau = moi.developpeur ? 3 : 2

  const [membres, setMembres] = useState<Membre[] | null>(null)
  const [groupes, setGroupes] = useState<Groupe[]>([])
  const [recherche, setRecherche] = useState("")
  const [filtre, setFiltre] = useState<Filtre>("tous")
  const [aBannir, setABannir] = useState<Membre | null>(null)
  const [tri, setTri] = useState<Tri>(() => {
    try {
      return JSON.parse(localStorage.getItem("dinos-tracking-tri-utilisateurs") || "") as Tri
    } catch {
      return { col: "role", desc: true }
    }
  })

  function trierPar(col: ColonneTri) {
    // 1er clic : ordre naturel (A→Z, rôle le plus haut, plus de comptes, plus récent) ; 2e clic : inverse
    const naturelDesc = col === "role" || col === "comptes" || col === "connexion"
    const t = { col, desc: tri.col === col ? !tri.desc : naturelDesc }
    setTri(t)
    localStorage.setItem("dinos-tracking-tri-utilisateurs", JSON.stringify(t))
  }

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

  const base = `/serveurs/${serveurId}/membres`

  async function action(promesse: Promise<unknown>, succes: string) {
    let ok = false
    try {
      await promesse
      oublierMembres(serveurId)
      toast.success(succes)
      ok = true
    } catch (e) {
      toast.error((e as Error).message)
    }
    charger()
    return ok
  }

  const peutModifier = (m: Membre) =>
    !lecture && m.id !== moi.id && !m.dev_fixe && (moiDev || NIVEAU[roleDe(m)] < monNiveau)
  const rolesPermis: RoleAffiche[] = moiDev ? ["developpeur", "admin", "tl", "utilisateur"] : ["tl", "utilisateur"]

  async function changerRole(m: Membre, role: RoleAffiche) {
    if (role === "developpeur" && !confirm(`Donner le rôle Développeur à ${nomUtilisateur(m)} ? Accès à tout, sur tous les serveurs.`)) return
    const etaitSeulTl = seulTl(m, membres ?? [])
    if (await action(api(`${base}/${m.id}`, { methode: "PATCH", corps: { role } }), `${nomUtilisateur(m)} est maintenant ${NOM[role]}`)) {
      if (etaitSeulTl && role !== "tl") toast.warning(`« ${m.groupe_nom} » n'a plus de TL`)
    }
  }

  async function bannir(m: Membre) {
    try {
      const r = await api<{ comptes_corbeille: number; equipe_sans_tl: string | null }>(`${base}/${m.id}/bannir`, { methode: "POST" })
      oublierMembres(serveurId)
      toast.success(`${nomUtilisateur(m)} est banni · ${pluriel(r.comptes_corbeille, "compte")} dans la corbeille`)
      if (r.equipe_sans_tl) toast.warning(`« ${r.equipe_sans_tl} » n'a plus de TL`)
    } catch (e) {
      toast.error((e as Error).message)
    }
    charger()
  }

  const compte = useMemo(() => {
    const liste = membres ?? []
    const presents = liste.filter((m) => !m.banni_le)
    return {
      tous: presents.length,
      developpeur: presents.filter((m) => m.developpeur).length,
      admin: presents.filter((m) => !m.developpeur && m.role === "admin").length,
      tl: presents.filter((m) => !m.developpeur && m.role === "tl").length,
      utilisateur: presents.filter((m) => !m.developpeur && m.role === "utilisateur").length,
      sans_equipe: presents.filter((m) => m.actif && aUneEquipe(m) && !m.groupe_id).length,
      desactives: presents.filter((m) => !m.actif).length,
      bannis: liste.filter((m) => m.banni_le).length,
    } satisfies Record<Filtre, number>
  }, [membres])

  const visibles = (membres ?? []).filter((m) => {
    if (!`${m.nom ?? ""} ${m.username ?? ""}`.toLowerCase().includes(recherche.toLowerCase())) return false
    if (filtre === "bannis") return !!m.banni_le
    if (m.banni_le) return false
    if (filtre === "tous") return true
    if (filtre === "sans_equipe") return m.actif && aUneEquipe(m) && !m.groupe_id
    if (filtre === "desactives") return !m.actif
    return roleDe(m) === filtre
  })
  visibles.sort((a, b) => {
    const va = cleTri(a, tri.col)
    const vb = cleTri(b, tri.col)
    if (va === null || vb === null) return va === vb ? 0 : va === null ? 1 : -1
    const c = typeof va === "number" && typeof vb === "number" ? va - vb : String(va).localeCompare(String(vb), "fr")
    if (c !== 0) return tri.desc ? -c : c
    return (a.nom || a.username || "").localeCompare(b.nom || b.username || "", "fr")
  })

  const Entete = ({ col, texte, droite }: { col: ColonneTri; texte: string; droite?: boolean }) => (
    <button
      onClick={() => trierPar(col)}
      className={cn("flex items-center gap-1 hover:text-foreground", droite && "justify-end", tri.col === col && "text-foreground")}
    >
      {texte}
      {tri.col === col && (tri.desc ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}
    </button>
  )

  if (geres.length === 0) {
    return <p className="p-6 text-sm text-muted-foreground">Tu n'es admin sur aucun des serveurs sélectionnés.</p>
  }

  const FILTRES: { v: Filtre; texte: string }[] = [
    { v: "tous", texte: "Tous" },
    { v: "developpeur", texte: "Développeurs" },
    { v: "admin", texte: "Admins" },
    { v: "tl", texte: "TL" },
    { v: "utilisateur", texte: "Utilisateurs" },
    { v: "sans_equipe", texte: "Sans équipe" },
    { v: "desactives", texte: "Désactivés" },
    { v: "bannis", texte: "Bannis" },
  ]

  // Pour la fenêtre de confirmation du bannissement
  const banSeulTl = !!aBannir && seulTl(aBannir, membres ?? [])
  const banTl = aBannir?.role === "tl" && !!aBannir.groupe_id

  return (
    <div className="page min-h-0 flex-1">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Utilisateurs</h2>
          <p className="description-page">Les membres du serveur, leurs rôles et leurs accès.</p>
        </div>
        {geres.length > 1 ? (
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
        ) : (
          <span className="text-sm text-muted-foreground">{nomServeur(geres[0])}</span>
        )}
        <span className="flex-1" />
        <div className="relative">
          <Search className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher" className="h-8 w-56 pl-8" />
        </div>
      </div>

      <div className="flex flex-wrap gap-1">
        {FILTRES.filter((f) => f.v === "tous" || compte[f.v] > 0 || f.v === filtre).map((f) => (
          <Button key={f.v} size="sm" variant={filtre === f.v ? "secondary" : "ghost"} className="h-7 gap-1.5" onClick={() => setFiltre(f.v)}>
            {f.texte}
            <span className={cn("text-xs text-muted-foreground", f.v === "bannis" && "text-red-400", f.v === "sans_equipe" && "text-amber-400")}>
              {compte[f.v]}
            </span>
          </Button>
        ))}
      </div>

      {membres === null ? (
        <Skeleton className="flex-1" />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden panneau">
          <div className={cn("grid items-center gap-3 border-b px-4 py-2 text-xs text-muted-foreground", COLONNES)}>
            <Entete col="nom" texte="Personne" />
            <Entete col="role" texte="Rôle" />
            <Entete col="equipe" texte="Équipe" />
            <Entete col="comptes" texte="Comptes" droite />
            <Entete col="connexion" texte="Connexion" />
            <span />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {visibles.length === 0 && <p className="px-4 py-6 text-sm text-muted-foreground">Personne ne correspond.</p>}
            {visibles.map((m) => {
              const role = roleDe(m)
              const modifiable = peutModifier(m)
              return (
                <div
                  key={m.id}
                  className={cn(
                    "grid items-center gap-3 border-b px-4 py-2 text-sm last:border-b-0 hover:bg-muted/30",
                    COLONNES,
                    (!m.actif || m.banni_le) && "opacity-60",
                  )}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">
                      {nomUtilisateur(m).slice(0, 2).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 truncate font-medium">
                        {nomUtilisateur(m)}
                        {m.id === moi.id && <span className="text-xs font-normal text-muted-foreground">(toi)</span>}
                        {m.banni_le ? (
                          <span className="rounded bg-red-500/15 px-1.5 text-[11px] font-normal text-red-400">Banni {ilYa(m.banni_le)}</span>
                        ) : (
                          !m.actif && <span className="rounded bg-muted px-1.5 text-[11px] font-normal text-muted-foreground">Désactivé</span>
                        )}
                      </div>
                      <div className="truncate text-xs text-muted-foreground">{m.username ? `@${m.username}` : m.discord_id}</div>
                    </div>
                  </div>

                  <div>
                    {modifiable && !m.banni_le ? (
                      <Select value={role} onValueChange={(r) => changerRole(m, r as RoleAffiche)}>
                        <SelectTrigger size="sm" className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {rolesPermis.map((r) => (
                            <SelectItem key={r} value={r}>{NOM[r]}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    ) : (
                      <span
                        className={cn("inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs", COULEUR[role])}
                        title={m.dev_fixe ? "Défini dans le .env" : m.id === moi.id ? "Ton propre rôle" : "Ton niveau ou au-dessus"}
                      >
                        {NOM[role]} {!m.banni_le && <Lock className="size-3 opacity-70" />}
                      </span>
                    )}
                  </div>

                  <div className="min-w-0">
                    {!aUneEquipe(m) || m.banni_le ? (
                      <span className="text-muted-foreground">—</span>
                    ) : lecture ? (
                      <span className="text-muted-foreground">{m.groupe_nom ?? "Aucune"}</span>
                    ) : (
                      <Select
                        value={m.groupe_id ? String(m.groupe_id) : SANS_EQUIPE}
                        onValueChange={(g) => {
                          const groupe_id = g === SANS_EQUIPE ? null : Number(g)
                          action(api(`${base}/${m.id}`, { methode: "PATCH", corps: { groupe_id } }), `Équipe de ${nomUtilisateur(m)} modifiée`)
                        }}
                      >
                        <SelectTrigger size="sm" className={cn("w-full", !m.groupe_id && "text-amber-400")}>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value={SANS_EQUIPE}>Aucune</SelectItem>
                          {groupes.map((g) => (
                            <SelectItem key={g.id} value={String(g.id)}>{g.nom}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    )}
                  </div>

                  <span className="text-right tabular-nums">{m.nb_comptes}</span>
                  <span className="truncate text-xs text-muted-foreground">{m.derniere_connexion ? ilYa(m.derniere_connexion) : "jamais"}</span>

                  <div className="flex justify-end">
                    {modifiable && (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="ghost" size="icon-sm" aria-label={`Actions pour ${nomUtilisateur(m)}`}>
                            <MoreHorizontal />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          {m.banni_le ? (
                            <DropdownMenuItem
                              onSelect={() => action(api(`${base}/${m.id}/bannir`, { methode: "DELETE" }), `${nomUtilisateur(m)} n'est plus banni`)}
                            >
                              <Undo2 /> Lever le bannissement
                            </DropdownMenuItem>
                          ) : (
                            <>
                              <DropdownMenuItem
                                onSelect={() =>
                                  action(
                                    api(`${base}/${m.id}`, { methode: "PATCH", corps: { actif: !m.actif } }),
                                    m.actif ? `${nomUtilisateur(m)} désactivé` : `${nomUtilisateur(m)} réactivé`,
                                  )
                                }
                              >
                                {m.actif ? <><Ban /> Désactiver</> : <><Check /> Réactiver</>}
                              </DropdownMenuItem>
                              {!m.developpeur && (
                                <DropdownMenuItem variant="destructive" onSelect={() => setABannir(m)}>
                                  <Ban /> Bannir
                                </DropdownMenuItem>
                              )}
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
          <div className="border-t px-4 py-2 text-xs text-muted-foreground">
            <Lock className="mr-1 inline size-3" /> verrouillé : ton niveau ou au-dessus · « — » : les admins et les développeurs n'ont pas d'équipe
          </div>
        </div>
      )}

      <AlertDialog open={aBannir !== null} onOpenChange={(o) => !o && setABannir(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Bannir {nomUtilisateur(aBannir)} ?</AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="flex flex-col gap-2">
                <span>
                  Ses <b>{pluriel(aBannir?.nb_comptes ?? 0, "compte")}</b> suivis sur ce serveur partent dans la corbeille, avec leurs
                  statistiques : un admin peut les remettre ou les donner à un autre VA.
                </span>
                <span>La personne perd l'accès au serveur, même en se reconnectant. Tu pourras lever le bannissement plus tard.</span>
                {banSeulTl && (
                  <span className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-amber-300">
                    <TriangleAlert className="size-4 shrink-0" /> C'est le seul TL de « {aBannir?.groupe_nom} » : cette équipe n'aura plus de TL.
                  </span>
                )}
                {banTl && !banSeulTl && <span>« {aBannir?.groupe_nom} » garde ses autres TL.</span>}
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => aBannir && bannir(aBannir)}>
              Bannir
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
