// Contrôle > Pubs suivies : 4 cartes de réglages (développeurs), puis le tableau des pubs suivies.
import { useEffect, useState } from "react"

import { ChampNombre } from "@/components/ChampNombre"
import { TableauPubsSuivies, usePubsSuivies } from "@/components/PubsSuivies"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import { compact } from "@/lib/format"
import { toast } from "sonner"

type Reglage = {
  places_va: number
  places_serveur: number
  age_max_heures: number
  duree_heures: number
  seuil_vues: number
  seuil_heures: number
  relance_heures: number
  relances_max: number
}
type Champ = { cle: keyof Reglage; texte: string; min: number; max: number; unite?: string }

const CARTES: { titre: string; aide: string; champs: Champ[] }[] = [
  { titre: "Places", aide: "pubs suivies en même temps", champs: [{ cle: "places_va", texte: "VA", min: 1, max: 20 }, { cle: "places_serveur", texte: "Serveur", min: 1, max: 500 }] },
  { titre: "Suivi", aide: "âge max de la pub pour la suivre, durée du suivi", champs: [{ cle: "age_max_heures", texte: "Âge max", min: 1, max: 24, unite: "h" }, { cle: "duree_heures", texte: "Durée", min: 6, max: 168, unite: "h" }] },
  { titre: "Décolle si", aide: "seuil du message Discord et des relances", champs: [{ cle: "seuil_vues", texte: "Vues", min: 100, max: 100000000 }, { cle: "seuil_heures", texte: "En", min: 1, max: 48, unite: "h" }] },
  { titre: "Relances", aide: "relevés en plus quand elle décolle", champs: [{ cle: "relance_heures", texte: "Toutes les", min: 1, max: 24, unite: "h" }, { cle: "relances_max", texte: "Au plus", min: 0, max: 24 }] },
]

export function BlocPubsSuivies({ modifiable, version }: { modifiable: boolean; version: number }) {
  const { d, arreter, charger } = usePubsSuivies()
  const [r, setR] = useState<Reglage | null>(null)
  useEffect(charger, [charger, version])
  useEffect(() => {
    if (d && !r) setR(d.reglage as Reglage)
  }, [d, r])

  if (!d || !r) return null
  const change = JSON.stringify(r) !== JSON.stringify(d.reglage)
  const pubs = [...d.pubs.filter((p) => p.etat === "actif"), ...d.pubs.filter((p) => p.etat !== "actif").slice(0, 5)]

  async function enregistrer() {
    try {
      await api("/controle/pubs-suivies", { methode: "PUT", corps: r })
      toast.success("Réglages enregistrés")
      charger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {CARTES.map((c) => (
          <div key={c.titre} className="flex flex-col gap-1.5 rounded-lg border bg-background/40 p-3">
            <div>
              <div className="text-xs font-medium">{c.titre}</div>
              <div className="text-[11px] text-muted-foreground">{c.aide}</div>
            </div>
            {c.champs.map((f) => (
              <div key={f.cle} className="flex h-8 items-center justify-between gap-2 text-sm">
                <span className="whitespace-nowrap">{f.texte}</span>
                <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  {modifiable ? (
                    <ChampNombre valeur={r[f.cle]} min={f.min} max={f.max} onChange={(v) => setR({ ...r, [f.cle]: v })} aria-label={`${c.titre} : ${f.texte}`} />
                  ) : (
                    <b className="text-sm text-foreground tabular-nums">{f.cle === "seuil_vues" ? compact(r[f.cle]) : r[f.cle]}</b>
                  )}
                  <span className="w-3">{f.unite}</span>
                </span>
              </div>
            ))}
          </div>
        ))}
      </div>
      {modifiable && change && (
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={() => setR(d.reglage as Reglage)}>
            Annuler
          </Button>
          <Button size="sm" onClick={enregistrer}>
            Enregistrer
          </Button>
        </div>
      )}
      <TableauPubsSuivies pubs={pubs} relancesMax={d.reglage.relances_max} arreter={arreter} lectureSeule={!modifiable} avecCompte />
    </div>
  )
}
