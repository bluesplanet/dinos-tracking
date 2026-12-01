// Pubs suivies : relevés d'une pub à 1 h, 3 h et 24 h après sa sortie, puis relances si elle décolle.
// - usePubsSuivies : les données (rechargées en direct), suivre / arrêter.
// - TableauPubsSuivies : un tableau aligné (même colonnes partout : fiche du compte et Contrôle).
// - PanneauPubsSuivies : la carte de la fiche (titre, places, lien à coller, tableau).
import { useCallback, useEffect, useState } from "react"
import { Square } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { compact, heure } from "@/lib/format"
import { useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"

export type PubSuivie = {
  id: number
  pk: string
  code: string
  etat: "actif" | "termine" | "arrete"
  publie_le: string
  fin_prevue: string
  fini_le: string | null
  prochain: string | null
  prochain_type: string | null
  decolle_le: string | null
  relances_faites: number
  arrete_par: string | null
  par_nom: string | null
  username: string
  legende: string
  vues: number | null
  lien: string
  points: Record<"60" | "180" | "1440", { vues: number | null; mesure: boolean }>
}
export type ListePubsSuivies = {
  pubs: PubSuivie[]
  places: { utilisees: number; total: number }
  reglage: { age_max_heures: number; relances_max: number; relance_heures: number; seuil_vues: number; seuil_heures: number }
}

/** Les pubs suivies (d'un compte, ou de tous les comptes visibles), rechargées en direct. */
export function usePubsSuivies(username?: string) {
  const [d, setD] = useState<ListePubsSuivies | null>(null)
  const garder = useDerniereReponse()
  const charger = useCallback(() => {
    garder(api<ListePubsSuivies>(`/pubs-suivies${username ? `?compte=${encodeURIComponent(username)}` : ""}`)).then(setD).catch(() => {})
  }, [username, garder])
  useEffect(() => {
    setD(null) // autre compte : pas les pubs du précédent en attendant
    charger()
  }, [charger])
  useTempsReel(["pubs_suivies"], charger)

  async function suivre(corps: { pk?: string; lien?: string }) {
    try {
      await api("/pubs-suivies", { methode: "POST", corps })
      toast.success("Pub suivie")
      charger()
      return true
    } catch (e) {
      toast.error((e as Error).message)
      return false
    }
  }
  async function arreter(id: number) {
    try {
      await api(`/pubs-suivies/${id}/arreter`, { methode: "POST" })
      toast.success("Suivi arrêté")
      charger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  return { d, suivre, arreter, charger }
}

const POINTS = ["60", "180", "1440"] as const
const COLONNES = "grid grid-cols-[minmax(0,1fr)_repeat(4,4.25rem)_2rem] items-center gap-x-2"

/** Tableau aligné des pubs suivies : en cours d'abord, puis les terminées (plus pâles). */
export function TableauPubsSuivies({
  pubs,
  relancesMax,
  arreter,
  lectureSeule,
  avecCompte = false,
}: {
  pubs: PubSuivie[]
  relancesMax: number
  arreter: (id: number) => void
  lectureSeule: boolean
  avecCompte?: boolean
}) {
  if (!pubs.length) return <p className="py-2 text-sm text-muted-foreground">Aucune pub suivie.</p>
  return (
    <div className="text-sm">
      <div className={cn(COLONNES, "pb-1.5 text-xs text-muted-foreground")}>
        <span>Pub</span>
        <span className="text-center">1 h</span>
        <span className="text-center">3 h</span>
        <span className="text-center">24 h</span>
        <span className="text-center">Relances</span>
        <span />
      </div>
      {pubs.map((p) => {
        const actif = p.etat === "actif"
        return (
          <div key={p.id} className={cn(COLONNES, "border-t py-2", !actif && "opacity-60")}>
            <div className="min-w-0">
              <a href={p.lien} target="_blank" rel="noreferrer" className="block truncate hover:underline">
                {avecCompte && <span className="text-muted-foreground">@{p.username} · </span>}
                {p.legende || "Sans légende"}
              </a>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <span className="tabular-nums">{heure(p.publie_le)}</span>
                {p.decolle_le && <span className="rounded bg-emerald-500/15 px-1.5 text-emerald-400">décolle</span>}
                {!actif && <span className="truncate">{p.etat === "arrete" ? `arrêtée par ${p.arrete_par ?? "?"}` : "terminée"}</span>}
              </div>
            </div>
            {POINTS.map((t) => {
              const m = p.points[t]
              const prevu = new Date(new Date(p.publie_le).getTime() + Number(t) * 60000)
              return (
                <span key={t} className="text-center tabular-nums">
                  {m.vues != null ? (
                    <b className={cn("font-medium", !m.mesure && "text-muted-foreground")} title={m.mesure ? "mesuré" : "estimé"}>
                      {compact(m.vues)}
                    </b>
                  ) : actif && prevu.getTime() > Date.now() ? (
                    <span className="text-xs text-muted-foreground">{heure(prevu.toISOString())}</span>
                  ) : (
                    <span className="text-muted-foreground">–</span>
                  )}
                </span>
              )
            })}
            <span className="text-center text-xs tabular-nums text-muted-foreground">
              {p.decolle_le ? `${p.relances_faites} / ${relancesMax}` : "–"}
            </span>
            <span className="flex justify-end">
              {actif && !lectureSeule && (
                <Button variant="ghost" size="icon" className="size-7" title="Arrêter le suivi" aria-label="Arrêter le suivi" onClick={() => arreter(p.id)}>
                  <Square className="size-3.5" />
                </Button>
              )}
            </span>
          </div>
        )
      })}
    </div>
  )
}

/** Carte « Pubs suivies » de la fiche d'un compte (même cadre que « Vues par jour »). */
export function PanneauPubsSuivies({
  d,
  suivre,
  arreter,
  lectureSeule,
}: {
  d: ListePubsSuivies | null
  suivre: (c: { lien: string }) => Promise<boolean>
  arreter: (id: number) => void
  lectureSeule: boolean
}) {
  const [lien, setLien] = useState("")
  if (!d) return null
  const pubs = [...d.pubs.filter((p) => p.etat === "actif"), ...d.pubs.filter((p) => p.etat !== "actif").slice(0, 3)]
  return (
    <Card className="gap-2 py-4">
      <CardHeader className="flex flex-row flex-wrap items-center gap-2 px-4">
        <CardTitle className="text-sm">Pubs suivies</CardTitle>
        <span className="text-xs text-muted-foreground tabular-nums">
          {d.places.utilisees} / {d.places.total} places
        </span>
        {!lectureSeule && (
          <form
            className="ml-auto flex w-full gap-2 sm:w-80"
            onSubmit={async (e) => {
              e.preventDefault()
              if (lien.trim() && (await suivre({ lien: lien.trim() }))) setLien("")
            }}
          >
            <Input value={lien} onChange={(e) => setLien(e.target.value)} placeholder="Lien de la pub" className="h-8 text-sm" />
            <Button size="sm" type="submit" disabled={!lien.trim()}>
              Suivre
            </Button>
          </form>
        )}
      </CardHeader>
      <CardContent className="px-4">
        <TableauPubsSuivies pubs={pubs} relancesMax={d.reglage.relances_max} arreter={arreter} lectureSeule={lectureSeule} />
      </CardContent>
    </Card>
  )
}
