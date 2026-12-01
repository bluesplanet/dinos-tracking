// Vue « Comptes » : la liste des comptes à gauche (réductible avec son bouton), la fiche à droite.
import { useCallback, useEffect, useMemo, useState } from "react"
import { ArrowUpDown, PanelLeftClose, PanelLeftOpen, Search, Star, UserMinus } from "lucide-react"
import { toast } from "sonner"

import { AjoutCompte } from "@/components/AjoutCompte"
import { FenetrePersonne } from "@/components/FenetrePersonne"
import { Avatar } from "@/components/Avatar"
import { FenetreRetrait } from "@/components/FenetreRetrait"
import { FicheCompte } from "@/components/FicheCompte"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { cheminCompte, lireChemin, naviguer } from "@/lib/adresse"
import { api } from "@/lib/api"
import { useTempsReel } from "@/lib/tempsReel"
import { compact, ilYa, pourcent } from "@/lib/format"
import { type Anneau, etatCompte } from "@/lib/etat"
import { nomUtilisateur } from "@/lib/noms"
import type { CompteListe, Moi, ServeurAcces } from "@/lib/types"
import { cn } from "@/lib/utils"

type Filtre = "mes" | "favoris" | "recents" | "urgents" | null
type Tri =
  | "nom"
  | "nom_inverse"
  | "abonnes"
  | "abonnes_moins"
  | "vues"
  | "croissance"
  | "perte"
  | "dernier_post"
  | "plus_ancien_post"
  | "dernier_releve"
  | "proprietaire"
export const TRIS: { valeur: Tri; texte: string }[] = [
  { valeur: "nom", texte: "Nom (A → Z)" },
  { valeur: "nom_inverse", texte: "Nom (Z → A)" },
  { valeur: "abonnes", texte: "Plus d'abonnés" },
  { valeur: "abonnes_moins", texte: "Moins d'abonnés" },
  { valeur: "vues", texte: "Plus de vues" },
  { valeur: "croissance", texte: "Plus forte croissance" },
  { valeur: "perte", texte: "Plus forte perte" },
  { valeur: "dernier_post", texte: "Posté récemment" },
  { valeur: "plus_ancien_post", texte: "Pas posté depuis longtemps" },
  { valeur: "dernier_releve", texte: "Relevé récemment" },
  { valeur: "proprietaire", texte: "Propriétaire" },
]
const temps = (iso: string | null) => (iso ? new Date(iso).getTime() : 0)
const JOURS_INACTIF = 7

export function VueComptes({
  moi,
  serveurs,
  version,
  relever,
  compteInitial,
}: {
  moi: Moi
  serveurs: ServeurAcces[]
  version: number
  relever: (username: string) => void
  compteInitial?: string | null
}) {
  const [comptes, setComptes] = useState<CompteListe[] | null>(null)
  const [choisi, setChoisi] = useState<string | null>(compteInitial ?? null)
  const [recherche, setRecherche] = useState("")
  const [filtre, setFiltre] = useState<Filtre>(() => (localStorage.getItem("dinos-tracking-filtre-defaut") as Filtre) || null)
  const [tri, setTri] = useState<Tri>(() => {
    const t = localStorage.getItem("dinos-tracking-tri")
    return TRIS.some((x) => x.valeur === t) ? (t as Tri) : "abonnes"
  })
  const [reduit, setReduit] = useState(() => localStorage.getItem("dinos-tracking-liste-reduite") === "1")
  const [rafraichir, setRafraichir] = useState(0)
  const [personne, setPersonne] = useState<number | null>(null) // petite fenêtre d'un propriétaire
  const [retrait, setRetrait] = useState<CompteListe | null>(null) // « Ne plus suivre » (motif obligatoire)
  const fermerPersonne = useCallback(() => setPersonne(null), [])

  const charger = useCallback(() => {
    api<CompteListe[]>("/vue/comptes?jours=30")
      .then((liste) => {
        setComptes(liste)
        setChoisi((c) => c ?? liste[0]?.username ?? null) // un compte ouvert par lien reste ouvert (sinon « introuvable »)
      })
      .catch((e) => toast.error(e.message))
  }, [])
  useEffect(charger, [charger, version, rafraichir])
  useTempsReel(["comptes"], charger) // un compte ajouté, retiré ou réattribué : la liste se met à jour
  useEffect(() => {
    if (compteInitial) setChoisi(compteInitial)
  }, [compteInitial])
  // Le compte ouvert est dans l'adresse (/comptes/@nom) : lien partageable, « retour » du navigateur
  useEffect(() => {
    if (!choisi || lireChemin(location.pathname).vue !== "comptes") return
    naviguer(cheminCompte(choisi), !lireChemin(location.pathname).compte) // choix automatique : sans historique
  }, [choisi])

  const voitLesAutres = moi.developpeur || serveurs.some((s) => s.role !== "utilisateur")
  // Bulles vertes = notifications : les comptes arrivés dans un filtre depuis sa dernière
  // ouverture. Ouvrir le filtre les marque comme vus et la bulle disparaît.
  const [vus, setVus] = useState<Record<string, number[]>>(() => {
    try {
      return JSON.parse(localStorage.getItem(`dinos-tracking-vus-${moi.id}`) || "{}")
    } catch {
      return {}
    }
  })
  const dansFiltre: Record<"mes" | "favoris" | "urgents", (c: CompteListe) => boolean> = {
    mes: (c) => c.proprietaire_id === moi.id,
    favoris: (c) => c.favori,
    urgents: (c) => !!c.urgent,
  }
  const nouveaux = (f: keyof typeof dansFiltre) =>
    vus[f] === undefined && f !== "urgents"
      ? 0 // 1re visite : rien n'est « nouveau » (sauf les urgents)
      : (comptes ?? []).filter((c) => dansFiltre[f](c) && !(vus[f] ?? []).includes(c.compte_id)).length
  function marquerVu(f: Filtre) {
    if (f !== "mes" && f !== "favoris" && f !== "urgents") return
    const ids = (comptes ?? []).filter(dansFiltre[f]).map((c) => c.compte_id)
    setVus((v) => {
      const suivant = { ...v, [f]: ids }
      localStorage.setItem(`dinos-tracking-vus-${moi.id}`, JSON.stringify(suivant))
      return suivant
    })
  }
  // 1re visite : ce qui est déjà à moi est considéré comme vu. Les favoris, c'est moi qui
  // les ajoute : jamais « nouveaux » pour moi.
  useEffect(() => {
    if (!comptes) return
    if (vus.mes === undefined) marquerVu("mes")
    marquerVu("favoris")
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [comptes])
  // Tant qu'un filtre est ouvert, ce qui y arrive est vu tout de suite
  useEffect(() => {
    if (comptes && filtre) marquerVu(filtre)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [comptes, filtre])
  // Tour de couleur = notification aussi : il disparaît quand on ouvre le compte, et revient
  // seulement si l'état du compte change (ex. vert puis rouge).
  const cleEtats = `dinos-tracking-etats-vus-${moi.id}`
  const [etatsVus, setEtatsVus] = useState<Record<number, Anneau>>(() => {
    try {
      return JSON.parse(localStorage.getItem(cleEtats) || "{}")
    } catch {
      return {}
    }
  })
  const anneau = useCallback(
    (c: CompteListe): Anneau | undefined => {
      const etat = etatCompte(c)
      return etatsVus[c.compte_id] === etat ? undefined : etat
    },
    [etatsVus],
  )
  useEffect(() => {
    const c = comptes?.find((x) => x.username === choisi)
    if (!c) return
    const etat = etatCompte(c)
    if (etatsVus[c.compte_id] === etat) return
    const suivant = { ...etatsVus, [c.compte_id]: etat }
    setEtatsVus(suivant)
    localStorage.setItem(cleEtats, JSON.stringify(suivant))
  }, [choisi, comptes, etatsVus, cleEtats])
  const nbMes = nouveaux("mes")
  const nbFavoris = nouveaux("favoris")
  const nbUrgents = nouveaux("urgents")
  const nomProprio = (c: CompteListe) =>
    c.proprietaire_id === moi.id ? "Moi" : nomUtilisateur({ nom: c.proprietaire_nom, username: c.proprietaire_username })

  const affiches = useMemo(() => {
    const q = recherche.trim().toLowerCase()
    let liste = (comptes ?? []).filter(
      (c) => !q || `${c.username} ${c.nom ?? ""} ${c.proprietaire_nom ?? ""} ${c.proprietaire_username ?? ""}`.toLowerCase().includes(q),
    )
    if (filtre === "mes") liste = liste.filter((c) => c.proprietaire_id === moi.id)
    if (filtre === "favoris") liste = liste.filter((c) => c.favori)
    if (filtre === "urgents") liste = liste.filter((c) => c.urgent)
    if (filtre === "recents")
      return liste.filter((c) => c.dernier_releve).sort((a, b) => temps(b.dernier_releve) - temps(a.dernier_releve)).slice(0, 15)
    const cle: Record<Tri, (c: CompteListe) => number | string> = {
      nom: (c) => c.username,
      nom_inverse: (c) => c.username,
      abonnes: (c) => -(c.abonnes ?? -1),
      abonnes_moins: (c) => c.abonnes ?? Infinity,
      vues: (c) => -c.vues_total,
      croissance: (c) => -(c.gain_pct ?? -1e9),
      perte: (c) => c.gain_pct ?? 1e9,
      dernier_post: (c) => -temps(c.dernier_post),
      plus_ancien_post: (c) => temps(c.dernier_post),
      dernier_releve: (c) => -temps(c.dernier_releve),
      proprietaire: (c) => nomProprio(c),
    }
    return [...liste].sort((a, b) => {
      const va = cle[tri](a)
      const vb = cle[tri](b)
      const ordre = typeof va === "number" ? va - (vb as number) : String(va).localeCompare(String(vb), "fr")
      return tri === "nom_inverse" ? -ordre : ordre
    })
  }, [comptes, recherche, filtre, tri, moi.id])

  function changerTri(t: string) {
    setTri(t as Tri)
    localStorage.setItem("dinos-tracking-tri", t)
  }
  function basculerReduit() {
    setReduit((r) => {
      localStorage.setItem("dinos-tracking-liste-reduite", r ? "0" : "1")
      return !r
    })
  }

  // Petit bouton de filtre, avec son nombre dans une bulle verte en haut à droite
  const boutonFiltre = (valeur: Filtre, texte: string, nombre?: number) => (
    <Button
      size="sm"
      variant={filtre === valeur ? "secondary" : "outline"}
      className="relative h-6 shrink-0 px-1.5 text-[11px]"
      onClick={() => setFiltre(valeur === null || filtre === valeur ? null : valeur)}
    >
      {texte}
      {nombre != null && nombre > 0 && (
        <span className="absolute -top-2 -right-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-emerald-500 px-1 text-[9px] font-semibold text-white">
          {nombre}
        </span>
      )}
    </Button>
  )

  return (
    <div className="flex min-h-0 flex-1">
      {/* Liste des comptes */}
      {reduit ? (
        <aside className="relative flex w-16 shrink-0 flex-col items-center gap-3 overflow-y-auto border-r bg-muted/20 py-3">
          <Button variant="ghost" size="icon" aria-label="Ouvrir la liste" onClick={basculerReduit}>
            <PanelLeftOpen />
          </Button>
          {affiches.map((c) => (
            <button
              key={c.compte_id}
              title={`@${c.username}`}
              onClick={() => setChoisi(c.username)}
              className={cn("rounded-full p-0.5", choisi === c.username && "bg-primary/25")}
            >
              <Avatar username={c.username} photo={c.photo} taille={34} anneau={anneau(c)} />
            </button>
          ))}
        </aside>
      ) : (
        <aside className="relative flex w-[325px] shrink-0 flex-col border-r bg-muted/20">
          <div className="flex items-center gap-1 p-2">
            <div className="relative flex-1">
              <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Rechercher" className="h-8 pl-8" />
            </div>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="icon" variant="ghost" className="size-8 shrink-0" aria-label="Trier">
                  <ArrowUpDown className="size-3.5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="min-w-56">
                <DropdownMenuLabel>Trier par</DropdownMenuLabel>
                <DropdownMenuRadioGroup value={tri} onValueChange={changerTri}>
                  {TRIS.map((t) => (
                    <DropdownMenuRadioItem key={t.valeur} value={t.valeur}>{t.texte}</DropdownMenuRadioItem>
                  ))}
                </DropdownMenuRadioGroup>
              </DropdownMenuContent>
            </DropdownMenu>
            <AjoutCompte moi={moi} serveurs={serveurs} onAjoute={charger} compact />
            <Button variant="ghost" size="icon" aria-label="Réduire la liste" onClick={basculerReduit}>
              <PanelLeftClose />
            </Button>
          </div>
          <div className="flex items-center gap-1 px-2 pt-1.5 pb-2">
            {boutonFiltre(null, "Tous")}
            {voitLesAutres && boutonFiltre("mes", "Mes comptes", nbMes)}
            {boutonFiltre("favoris", "Favoris", nbFavoris)}
            {boutonFiltre("recents", "Récents")}
            {boutonFiltre("urgents", "Urgents", nbUrgents)}
          </div>

          <div className="flex-1 overflow-y-auto">
            {comptes === null ? (
              <div className="flex flex-col gap-2 p-2">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-12" />)}</div>
            ) : affiches.length === 0 ? (
              <p className="p-4 text-center text-sm text-muted-foreground">
                {comptes.length === 0 ? "Aucun compte suivi pour l'instant." : "Aucun compte ici."}
              </p>
            ) : (
              affiches.map((c) => (
                <div
                  key={c.compte_id}
                  role="button"
                  tabIndex={0}
                  onClick={() => setChoisi(c.username)}
                  onKeyDown={(e) => e.key === "Enter" && setChoisi(c.username)}
                  className={cn(
                    "group flex w-full cursor-pointer items-center gap-3 px-3 py-2 text-left hover:bg-muted/60",
                    choisi === c.username && "bg-muted",
                  )}
                >
                  <Avatar username={c.username} photo={c.photo} taille={34} anneau={anneau(c)} />
                  <div className="min-w-0 flex-1 text-xs text-muted-foreground">
                    <div className="flex items-center gap-2">
                      <span className="flex min-w-0 flex-1 items-center gap-1 truncate text-sm text-foreground">
                        @{c.username}
                        {c.favori && <Star className="size-3 shrink-0 fill-amber-400 text-amber-400" />}
                      </span>
                      <span
                        className={cn(
                          "shrink-0 tabular-nums",
                          !c.demo && !moi.vu_par && "group-hover:hidden",
                          c.gain_pct != null && c.gain_pct > 0 && "text-emerald-400",
                          c.gain_pct != null && c.gain_pct < 0 && "text-red-400",
                        )}
                      >
                        {pourcent(c.gain_pct)}
                      </span>
                      {!c.demo && !moi.vu_par && (
                        <button
                          type="button"
                          title="Ne plus suivre"
                          aria-label={`Ne plus suivre @${c.username}`}
                          onClick={(e) => {
                            e.stopPropagation()
                            setRetrait(c)
                          }}
                          className="hidden shrink-0 rounded-md p-0.5 text-red-400 hover:bg-red-500/15 group-hover:block"
                        >
                          <UserMinus className="size-4" />
                        </button>
                      )}
                    </div>
                    <div className="truncate">
                      <span className={cn(temps(c.dernier_post) < Date.now() - JOURS_INACTIF * 864e5 && "text-amber-400")}>
                        {c.dernier_post ? `Posté ${ilYa(c.dernier_post)}` : "Pas de post"}
                      </span>
                      {" · "}
                      <span className={cn(c.derniere_erreur && "text-red-400")}>
                        {c.derniere_erreur ? "Relevé raté" : c.dernier_releve ? `Relevé ${ilYa(c.dernier_releve)}` : "Jamais relevé"}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="flex-1 truncate">{compact(c.vues_total)} vues</span>
                      {c.proprietaire_id != null &&
                        (voitLesAutres ? (
                          <button
                            className="max-w-[50%] shrink-0 truncate text-sky-400 hover:underline"
                            onClick={(e) => {
                              e.stopPropagation()
                              setPersonne(c.proprietaire_id)
                            }}
                          >
                            {nomProprio(c)}
                          </button>
                        ) : (
                          <span className="max-w-[50%] shrink-0 truncate">{nomProprio(c)}</span>
                        ))}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </aside>
      )}

      {retrait && (
        <FenetreRetrait
          username={retrait.username}
          suiviId={retrait.suivi_id}
          suggestion={retrait.derniere_erreur && /UserNotFound|n'existe pas|NotFound/i.test(retrait.derniere_erreur) ? "banni" : undefined}
          fermer={() => setRetrait(null)}
          apres={() => setRafraichir((n) => n + 1)}
        />
      )}

      {/* Fiche */}
      <section className="min-w-0 flex-1 overflow-y-auto">
        {choisi ? (
          <div className="w-full">
            <FicheCompte
              username={choisi}
              moi={moi}
              version={version}
              relever={relever}
              onChange={() => setRafraichir((n) => n + 1)}
              ouvrirPersonne={voitLesAutres ? setPersonne : undefined}
            />
          </div>
        ) : (
          comptes && (
            <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
              <p className="text-muted-foreground">Aucun compte suivi pour l'instant.</p>
              <AjoutCompte moi={moi} serveurs={serveurs} onAjoute={charger} />
            </div>
          )
        )}
      </section>
      <FenetrePersonne personneId={personne} fermer={fermerPersonne} ouvrirCompte={setChoisi} anneau={anneau} />
    </div>
  )
}
