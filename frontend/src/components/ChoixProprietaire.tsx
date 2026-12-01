// Liste déroulante pour choisir le propriétaire d'un compte sur un serveur.
// Admin du serveur : tous ses membres. TL : les membres de son groupe (le backend filtre déjà).
import { useEffect, useState } from "react"

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api } from "@/lib/api"
import { NOMS_ROLES, nomUtilisateur } from "@/lib/noms"
import type { Membre, Moi } from "@/lib/types"

const cache = new Map<number, Promise<Membre[]>>()

export function ChoixProprietaire({
  moi,
  serveurId,
  valeur,
  onChange,
  className,
}: {
  moi: Moi
  serveurId: number
  valeur: number | null
  onChange: (id: number) => void
  className?: string
}) {
  const [gens, setGens] = useState<Membre[]>([])

  useEffect(() => {
    if (!cache.has(serveurId)) cache.set(serveurId, api<Membre[]>(`/serveurs/${serveurId}/membres`))
    cache
      .get(serveurId)!
      .then((liste) => setGens(liste.filter((u) => u.actif)))
      .catch(() => cache.delete(serveurId))
  }, [serveurId])

  return (
    <Select value={valeur == null ? undefined : String(valeur)} onValueChange={(v) => onChange(Number(v))}>
      <SelectTrigger className={className ?? "w-48"}>
        <SelectValue placeholder="Propriétaire" />
      </SelectTrigger>
      <SelectContent>
        {gens.map((u) => (
          <SelectItem key={u.id} value={String(u.id)}>
            {u.id === moi.id ? "Moi" : nomUtilisateur(u)}
            <span className="text-xs text-muted-foreground">
              {NOMS_ROLES[u.role]}
              {u.groupe_nom ? ` · ${u.groupe_nom}` : ""}
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/** À appeler quand les membres d'un serveur changent (rôle, groupe...). */
export function oublierMembres(serveurId?: number) {
  if (serveurId === undefined) cache.clear()
  else cache.delete(serveurId)
}
