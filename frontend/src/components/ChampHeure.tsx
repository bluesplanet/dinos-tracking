// Choix d'une heure « HH:MM » avec les listes du site (pas le sélecteur natif du navigateur) :
// une liste des heures, une liste des minutes (par 5 min).
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { cn } from "@/lib/utils"

const HEURES = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0"))
const MINUTES = Array.from({ length: 12 }, (_, i) => String(i * 5).padStart(2, "0"))

export function ChampHeure({
  valeur,
  onChange,
  disabled,
  className,
}: {
  valeur: string // « 20:00 »
  onChange: (v: string) => void
  disabled?: boolean
  className?: string
}) {
  const [h, m] = (valeur || "00:00").split(":")
  // Une minute hors de la liste (ex. 07) reste affichée telle quelle
  const minutes = MINUTES.includes(m) ? MINUTES : [...MINUTES, m].sort()
  const declencheur = "h-8 gap-1 px-2 text-sm tabular-nums [&_svg:not([class*='size-'])]:size-3"
  return (
    <span className={cn("inline-flex items-center gap-1", className)}>
      <Select value={h} onValueChange={(v) => onChange(`${v}:${m}`)} disabled={disabled}>
        <SelectTrigger size="sm" className={declencheur} aria-label="Heure">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="max-h-64">
          {HEURES.map((x) => (
            <SelectItem key={x} value={x} className="tabular-nums">
              {x} h
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <span className="text-muted-foreground">:</span>
      <Select value={m} onValueChange={(v) => onChange(`${h}:${v}`)} disabled={disabled}>
        <SelectTrigger size="sm" className={declencheur} aria-label="Minutes">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="max-h-64">
          {minutes.map((x) => (
            <SelectItem key={x} value={x} className="tabular-nums">
              {x}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </span>
  )
}
