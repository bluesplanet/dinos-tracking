// Champ de nombre avec nos propres boutons − et + (à la place des petites flèches du navigateur).
import { Minus, Plus } from "lucide-react"

import { cn } from "@/lib/utils"

export function ChampNombre({
  valeur,
  onChange,
  min = 0,
  max = 100000,
  pas = 1,
  suffixe,
  className,
  "aria-label": ariaLabel,
}: {
  valeur: number
  onChange: (v: number) => void
  min?: number
  max?: number
  pas?: number
  suffixe?: string
  className?: string
  "aria-label"?: string
}) {
  const borner = (v: number) => Math.min(max, Math.max(min, Math.round(v / pas) * pas))
  const bouton = "flex h-full w-7 shrink-0 items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30 [&_svg]:size-3.5"
  return (
    <div className={cn("inline-flex h-8 items-center overflow-hidden rounded-md border bg-transparent text-sm", className)}>
      <button type="button" className={cn(bouton, "border-r")} onClick={() => onChange(borner(valeur - pas))} disabled={valeur <= min} aria-label="Moins">
        <Minus />
      </button>
      <input
        inputMode="decimal"
        aria-label={ariaLabel}
        value={Number.isFinite(valeur) ? String(valeur).replace(".", ",") : ""}
        onChange={(e) => {
          const v = Number(e.target.value.replace(",", "."))
          if (!Number.isNaN(v)) onChange(Math.min(max, v))
        }}
        onBlur={() => onChange(borner(valeur))}
        className="h-full w-12 min-w-0 bg-transparent text-center tabular-nums outline-none"
      />
      {suffixe && <span className="pr-1 text-xs text-muted-foreground">{suffixe}</span>}
      <button type="button" className={cn(bouton, "border-l")} onClick={() => onChange(borner(valeur + pas))} disabled={valeur >= max} aria-label="Plus">
        <Plus />
      </button>
    </div>
  )
}
