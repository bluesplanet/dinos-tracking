// Sélecteur des serveurs Discord affichés (un, plusieurs, ou tous).
import { Check, ChevronDown, Server } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { NOMS_ROLES, nomServeur } from "@/lib/noms"
import type { ServeurAcces } from "@/lib/types"

export function SelecteurServeurs({
  serveurs,
  selection,
  onChange,
}: {
  serveurs: ServeurAcces[]
  selection: number[] // vide = tous
  onChange: (ids: number[]) => void
}) {
  if (serveurs.length === 0) return null
  const tous = selection.length === 0 || selection.length === serveurs.length
  const choisis = serveurs.filter((s) => tous || selection.includes(s.id))
  const libelle = tous && serveurs.length > 1 ? "Tous mes serveurs" : choisis.length === 1 ? nomServeur(choisis[0]) : `${choisis.length} serveurs`

  function basculer(id: number) {
    const actuels = tous ? serveurs.map((s) => s.id) : selection
    const suivants = actuels.includes(id) ? actuels.filter((x) => x !== id) : [...actuels, id]
    if (suivants.length === 0) return // au moins un serveur
    onChange(suivants.length === serveurs.length ? [] : suivants)
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" className="max-w-64">
          <Server /> <span className="truncate">{libelle}</span> <ChevronDown className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuLabel>Serveurs affichés</DropdownMenuLabel>
        {serveurs.length > 1 && (
          <>
            <DropdownMenuItem onSelect={() => onChange([])}>
              <Check className={tous ? "" : "invisible"} /> Tous mes serveurs
            </DropdownMenuItem>
            <DropdownMenuSeparator />
          </>
        )}
        {serveurs.map((s) => (
          <DropdownMenuCheckboxItem
            key={s.id}
            checked={tous || selection.includes(s.id)}
            onSelect={(e) => e.preventDefault()} // garde le menu ouvert pour en cocher plusieurs
            onCheckedChange={() => basculer(s.id)}
          >
            <span className="truncate">{nomServeur(s)}</span>
            <Badge variant="secondary" className="ml-auto">
              {NOMS_ROLES[s.role]}
              {s.groupe_nom ? ` · ${s.groupe_nom}` : ""}
            </Badge>
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
