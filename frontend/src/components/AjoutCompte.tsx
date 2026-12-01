// Fenêtre « Suivre un compte » : recherche Instagram avec suggestions (photo, nom, abonnés),
// serveur, propriétaire (admin/TL).
import { useEffect, useRef, useState } from "react"
import { BadgeCheck, Loader2, Lock, Plus, Search, X } from "lucide-react"
import { toast } from "sonner"

import { ChoixProprietaire } from "@/components/ChoixProprietaire"
import { ImportListe } from "@/components/ImportListe"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ErreurApi, api } from "@/lib/api"
import { BASE_API } from "@/lib/auth"
import { compact as nombreCourt } from "@/lib/format"
import { nomServeur } from "@/lib/noms"
import type { Moi, ServeurAcces, Suivi } from "@/lib/types"
import { cn } from "@/lib/utils"

type Suggestion = {
  username: string
  nom: string | null
  photo: string | null
  prive: boolean
  verifie: boolean
  abonnes: number | null
  contexte: string | null
  deja_suivi: boolean
}

function Photo({ s, taille = 36 }: { s: Pick<Suggestion, "photo" | "username">; taille?: number }) {
  const [rate, setRate] = useState(false)
  return s.photo && !rate ? (
    <img
      src={BASE_API + s.photo}
      alt=""
      onError={() => setRate(true)}
      className="shrink-0 rounded-full bg-muted object-cover"
      style={{ width: taille, height: taille }}
    />
  ) : (
    <span className="flex shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold" style={{ width: taille, height: taille }}>
      {s.username.slice(0, 2).toUpperCase()}
    </span>
  )
}

function Infos({ s }: { s: Suggestion }) {
  const abonnes = s.abonnes != null ? `${nombreCourt(s.abonnes)} abonnés` : s.contexte
  return (
    <span className="min-w-0 flex-1">
      <span className="flex items-center gap-1 truncate text-sm font-medium">
        {s.username}
        {s.verifie && <BadgeCheck className="size-3.5 shrink-0 text-sky-400" />}
        {s.prive && <Lock className="size-3 shrink-0 text-muted-foreground" />}
      </span>
      <span className="block truncate text-xs text-muted-foreground">
        {[s.nom, abonnes, s.prive ? "privé" : null, s.deja_suivi ? "déjà suivi" : null].filter(Boolean).join(" · ")}
      </span>
    </span>
  )
}

export function AjoutCompte({
  moi,
  serveurs,
  onAjoute,
  compact,
}: {
  moi: Moi
  serveurs: ServeurAcces[]
  onAjoute: () => void
  compact?: boolean // bouton « + » seul
}) {
  const [ouvert, setOuvert] = useState(false)
  const [mode, setMode] = useState<"compte" | "reel">("compte")
  const [lienReel, setLienReel] = useState("")
  const [envoiReel, setEnvoiReel] = useState(false)
  const [username, setUsername] = useState("")
  const [choisi, setChoisi] = useState<Suggestion | null>(null)
  const [suggestions, setSuggestions] = useState<Suggestion[]>([])
  const [recherche, setRecherche] = useState<"rien" | "en_cours" | "vide" | "erreur">("rien")
  const [messageRecherche, setMessageRecherche] = useState("")
  const [actif, setActif] = useState(-1)
  const [serveurId, setServeurId] = useState<number | undefined>(serveurs[0]?.id)
  const [proprietaire, setProprietaire] = useState<number>(moi.id)
  const [enCours, setEnCours] = useState(false)
  const derniere = useRef("")
  const [relance, setRelance] = useState(0)

  useEffect(() => {
    if (!serveurs.some((s) => s.id === serveurId)) setServeurId(serveurs[0]?.id)
    setProprietaire(moi.id)
  }, [serveurs, serveurId])

  // Suggestions : après une petite pause dans la frappe, à partir de 3 lettres
  useEffect(() => {
    const q = username.trim().replace(/^@/, "")
    if (choisi || q.length < 3) {
      setSuggestions([])
      setRecherche("rien")
      return
    }
    const t = setTimeout(async () => {
      derniere.current = q
      setRecherche("en_cours")
      try {
        const r = await api<Suggestion[]>(`/recherche-instagram?q=${encodeURIComponent(q)}`)
        if (derniere.current !== q) return
        setSuggestions(r)
        setActif(-1)
        setRecherche(r.length ? "rien" : "vide")
      } catch (e) {
        if (derniere.current !== q) return
        // Trop rapide : on réessaie juste après, sans rien afficher
        if (e instanceof ErreurApi && e.statut === 429) {
          setTimeout(() => setRelance((n) => n + 1), 2100)
          return
        }
        setSuggestions([])
        setRecherche("erreur")
        setMessageRecherche((e as Error).message)
      }
    }, 550)
    return () => clearTimeout(t)
  }, [username, choisi, relance])

  const role = moi.developpeur ? "admin" : serveurs.find((s) => s.id === serveurId)?.role
  const peutAttribuer = role === "admin" || role === "tl"

  function choisir(s: Suggestion) {
    if (s.prive) return
    setChoisi(s)
    setUsername(s.username)
    setSuggestions([])
  }

  async function ajouter(ev: React.FormEvent) {
    ev.preventDefault()
    setEnCours(true)
    try {
      const s = await api<Suivi>("/suivis", {
        methode: "POST",
        corps: { username, serveur_id: serveurId, proprietaire_id: peutAttribuer ? proprietaire : moi.id },
      })
      toast.success(`@${s.username} suivi sur ${s.serveur_nom ?? "le serveur"}`, { description: "Ses chiffres arriveront au prochain relevé." })
      setUsername("")
      setChoisi(null)
      setOuvert(false)
      onAjoute()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setEnCours(false)
    }
  }

  return (
    <Dialog
      open={ouvert}
      onOpenChange={(o) => {
        setOuvert(o)
        if (!o) {
          setUsername("")
          setChoisi(null)
          setMode("compte")
          setLienReel("")
        }
      }}
    >
      <DialogTrigger asChild>
        {compact ? (
          <Button variant="ghost" size="icon" aria-label="Suivre un compte" disabled={!!moi.vu_par || serveurs.length === 0}>
            <Plus />
          </Button>
        ) : (
          <Button disabled={!!moi.vu_par || serveurs.length === 0}>
            <Plus /> Suivre un compte
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="sm:max-w-md" overlayClassName="bg-black/50 backdrop-blur-sm">
        <DialogHeader>
          <DialogTitle>{mode === "compte" ? "Suivre un compte Instagram" : "Suivre un reel"}</DialogTitle>
          <DialogDescription>
            {mode === "compte"
              ? "Cherche un compte public. Ses chiffres arriveront au prochain relevé."
              : "Colle le lien d'un reel récent d'un de tes comptes : il sera relevé seul à 1 h, 3 h et 24 h."}
          </DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-0.5 rounded-md bg-muted p-0.5">
          {(
            [
              ["compte", "Un compte"],
              ["reel", "Un reel"],
            ] as const
          ).map(([v, t]) => (
            <button
              key={v}
              type="button"
              onClick={() => setMode(v)}
              className={cn("rounded px-3 py-1 text-sm text-muted-foreground", mode === v && "bg-background text-foreground shadow-sm")}
            >
              {t}
            </button>
          ))}
        </div>
        {mode === "reel" ? (
          <form
            className="flex flex-col gap-3"
            onSubmit={async (e) => {
              e.preventDefault()
              if (!lienReel.trim()) return
              setEnvoiReel(true)
              try {
                await api("/pubs-suivies", { methode: "POST", corps: { lien: lienReel.trim() } })
                toast.success("Reel suivi : relevés à 1 h, 3 h et 24 h")
                setLienReel("")
                setOuvert(false)
              } catch (er) {
                toast.error((er as Error).message)
              } finally {
                setEnvoiReel(false)
              }
            }}
          >
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ajout-reel">Lien du reel</Label>
              <Input id="ajout-reel" value={lienReel} onChange={(e) => setLienReel(e.target.value)} placeholder="https://www.instagram.com/reel/…" autoFocus />
            </div>
            <Button type="submit" disabled={envoiReel || !lienReel.trim()}>
              {envoiReel ? "Vérification sur Instagram…" : "Suivre ce reel"}
            </Button>
          </form>
        ) : (
        <>
        <form onSubmit={ajouter} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="ajout-username">Compte Instagram</Label>
            {choisi ? (
              <div className="flex items-center gap-3 rounded-lg border bg-muted/30 p-2.5">
                <Photo s={choisi} taille={40} />
                <Infos s={choisi} />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Changer de compte"
                  onClick={() => {
                    setChoisi(null)
                    setUsername("")
                  }}
                >
                  <X />
                </Button>
              </div>
            ) : (
              <div className="relative">
                <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  id="ajout-username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  onKeyDown={(e) => {
                    if (!suggestions.length) return
                    if (e.key === "ArrowDown") {
                      e.preventDefault()
                      setActif((a) => Math.min(a + 1, suggestions.length - 1))
                    } else if (e.key === "ArrowUp") {
                      e.preventDefault()
                      setActif((a) => Math.max(a - 1, 0))
                    } else if (e.key === "Enter" && actif >= 0) {
                      e.preventDefault()
                      choisir(suggestions[actif])
                    } else if (e.key === "Escape") {
                      setSuggestions([])
                    }
                  }}
                  placeholder="Nom ou @compte (ex. museeorsay)"
                  autoComplete="off"
                  required
                  autoFocus
                  className="pl-8"
                />
                {recherche === "en_cours" && <Loader2 className="absolute top-1/2 right-2.5 size-4 -translate-y-1/2 animate-spin text-muted-foreground" />}
              </div>
            )}
            {!choisi && suggestions.length > 0 && (
              <div className="flex max-h-72 flex-col overflow-y-auto rounded-lg border bg-popover p-1">
                {suggestions.map((s, i) => (
                  <button
                    key={s.username}
                    type="button"
                    onClick={() => choisir(s)}
                    onMouseEnter={() => setActif(i)}
                    disabled={s.prive}
                    title={s.prive ? "Compte privé : ses publications ne peuvent pas être relevées" : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-md px-2 py-1.5 text-left",
                      actif === i && !s.prive && "bg-muted",
                      s.prive && "cursor-not-allowed opacity-45",
                    )}
                  >
                    <Photo s={s} />
                    <Infos s={s} />
                  </button>
                ))}
              </div>
            )}
            {!choisi && recherche === "vide" && <span className="text-xs text-muted-foreground">Aucun compte trouvé. Tu peux quand même taper le nom exact.</span>}
            {!choisi && recherche === "erreur" && <span className="text-xs text-amber-400">Suggestions indisponibles ({messageRecherche}). Tape le nom exact.</span>}
            {!choisi && username.trim().length > 0 && username.trim().length < 3 && (
              <span className="text-xs text-muted-foreground">Encore {3 - username.trim().length} lettre(s) pour voir des suggestions.</span>
            )}
          </div>
          {serveurs.length > 1 && (
            <div className="flex flex-col gap-1.5">
              <Label>Serveur</Label>
              <Select value={serveurId ? String(serveurId) : undefined} onValueChange={(v) => setServeurId(Number(v))}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder="Serveur" />
                </SelectTrigger>
                <SelectContent>
                  {serveurs.map((s) => (
                    <SelectItem key={s.id} value={String(s.id)}>{nomServeur(s)}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          {peutAttribuer && serveurId && (
            <div className="flex flex-col gap-1.5">
              <Label>Propriétaire</Label>
              <ChoixProprietaire key={serveurId} moi={moi} serveurId={serveurId} valeur={proprietaire} onChange={setProprietaire} className="w-full" />
            </div>
          )}
          <Button type="submit" disabled={enCours || !serveurId || !username.trim() || !!choisi?.deja_suivi}>
            {enCours ? "Vérification sur Instagram…" : choisi?.deja_suivi ? "Déjà suivi" : choisi ? `Suivre @${choisi.username}` : "Suivre"}
          </Button>
        </form>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <span className="h-px flex-1 bg-border" /> ou plusieurs d'un coup <span className="h-px flex-1 bg-border" />
        </div>
        <ImportListe serveurId={serveurId} proprietaireId={peutAttribuer ? proprietaire : moi.id} apres={onAjoute} />
        </>
        )}
      </DialogContent>
    </Dialog>
  )
}
