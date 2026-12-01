// Petit interrupteur marche / arrêt.
import { cn } from "@/lib/utils"

export function Interrupteur({ actif, onChange, label }: { actif: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={actif}
      aria-label={label}
      onClick={() => onChange(!actif)}
      className={cn("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors", actif ? "bg-emerald-500" : "bg-muted")}
    >
      <span className={cn("inline-block size-4 rounded-full bg-background shadow transition-transform", actif ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  )
}
