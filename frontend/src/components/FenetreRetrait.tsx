// « Ne plus suivre » : le motif est obligatoire. Le compte part dans la Corbeille (admins et devs) avec toutes ses données.
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"

export const MOTIFS: { v: string; texte: string; court: string }[] = [
  { v: "banni", texte: "Banni par Instagram", court: "Banni" },
  { v: "performance", texte: "Pas de performance", court: "Pas de perf." },
  { v: "abandonne", texte: "Abandonné", court: "Abandonné" },
  { v: "autre", texte: "Autre", court: "Autre" },
]

export function FenetreRetrait({
  username,
  suiviId,
  serveur,
  suggestion,
  fermer,
  apres,
}: {
  username: string
  suiviId: number
  serveur?: string | null
  suggestion?: string // motif proposé (ex. « banni » si le compte n'existe plus sur Instagram)
  fermer: () => void
  apres: () => void
}) {
  const [motif, setMotif] = useState<string | null>(suggestion ?? null)
  const [detail, setDetail] = useState("")
  const [envoi, setEnvoi] = useState(false)

  async function valider() {
    if (!motif) return
    setEnvoi(true)
    try {
      const q = new URLSearchParams({ motif, ...(detail.trim() ? { detail: detail.trim() } : {}) })
      await api(`/suivis/${suiviId}?${q}`, { methode: "DELETE" })
      toast.success(`@${username} n'est plus suivi${serveur ? ` sur ${serveur}` : ""}`)
      apres()
      fermer()
    } catch (e) {
      toast.error((e as Error).message)
    }
    setEnvoi(false)
  }

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="sm:max-w-md" overlayClassName="bg-black/50 backdrop-blur-sm">
        <DialogHeader>
          <DialogTitle>Ne plus suivre @{username}{serveur ? ` sur ${serveur}` : ""} ?</DialogTitle>
          <DialogDescription>Ses chiffres restent gardés. Les admins le retrouvent dans la Corbeille.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2">
          <span className="text-sm text-muted-foreground">Pourquoi ? (obligatoire)</span>
          <div className="flex flex-wrap gap-1.5">
            {MOTIFS.map((m) => (
              <button
                key={m.v}
                type="button"
                onClick={() => setMotif(m.v)}
                className={cn("rounded-md border px-3 py-1.5 text-sm", motif === m.v ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
              >
                {m.texte}
              </button>
            ))}
          </div>
          <Input
            value={detail}
            onChange={(e) => setDetail(e.target.value)}
            maxLength={200}
            placeholder={motif === "autre" ? "Précise le motif" : "Précision (facultatif) : ex. 0 vue depuis 3 semaines"}
            className="mt-1"
          />
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={fermer}>Annuler</Button>
          <Button variant="destructive" onClick={valider} disabled={!motif || envoi || (motif === "autre" && !detail.trim())}>
            Ne plus suivre
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
