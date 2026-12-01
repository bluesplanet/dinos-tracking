// Petite fenêtre d'un propriétaire : son rôle, ses chiffres, ses comptes. Le fond derrière s'assombrit.
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Avatar } from "@/components/Avatar"
import { Badge } from "@/components/ui/badge"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { type Anneau, etatCompte } from "@/lib/etat"
import { compact, ilYa, pourcent, signe } from "@/lib/format"
import { NOMS_ROLES, nomUtilisateur } from "@/lib/noms"
import type { CompteListe, FichePersonne } from "@/lib/types"
import { cn } from "@/lib/utils"

export function FenetrePersonne({
  personneId,
  fermer,
  ouvrirCompte,
  anneau,
}: {
  personneId: number | null
  fermer: () => void
  ouvrirCompte: (username: string) => void
  anneau?: (c: CompteListe) => Anneau | undefined // tour de couleur (disparaît une fois le compte ouvert)
}) {
  const [p, setP] = useState<FichePersonne | null>(null)

  useEffect(() => {
    if (personneId == null) return
    setP(null)
    api<FichePersonne>(`/personnes/${personneId}?jours=30`)
      .then(setP)
      .catch((e) => {
        toast.error(e.message)
        fermer()
      })
  }, [personneId, fermer])

  const initiales = (p?.nom || p?.username || "?").slice(0, 2).toUpperCase()

  return (
    <Dialog open={personneId != null} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="gap-3 sm:max-w-xs" overlayClassName="bg-black/50 backdrop-blur-sm">
        {!p ? (
          <>
            <DialogTitle className="sr-only">Chargement</DialogTitle>
            <DialogDescription className="sr-only">Chargement de la personne</DialogDescription>
            <Skeleton className="h-10 w-40" />
            <Skeleton className="h-28" />
            <Skeleton className="h-24" />
          </>
        ) : (
          <>
            <div className="flex items-center gap-3 pr-6">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/15 text-sm font-semibold">{initiales}</div>
              <div className="min-w-0">
                <DialogTitle className="truncate text-base">{nomUtilisateur(p)}</DialogTitle>
                <DialogDescription className="truncate text-xs">
                  {p.username ? `@${p.username} · ` : ""}vu {ilYa(p.derniere_connexion)}
                </DialogDescription>
              </div>
            </div>

            {p.roles.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {p.roles.map((r, i) => (
                  <span key={i} className="contents">
                    {p.roles.length > 1 && <Badge variant="outline">{r.serveur_nom}</Badge>}
                    <Badge variant="secondary">{NOMS_ROLES[r.role]}</Badge>
                    {r.groupe_nom && <Badge variant="secondary">{r.groupe_nom}</Badge>}
                    {r.tls && <Badge variant="secondary">TL : {r.tls}</Badge>}
                  </span>
                ))}
              </div>
            )}

            <div className="grid grid-cols-2 gap-2">
              <Petit titre="Comptes" valeur={String(p.kpi.comptes)} />
              <Petit titre="Vues 30 j" valeur={compact(p.kpi.vues_periode)} />
              <Petit titre="Abonnés" valeur={compact(p.kpi.abonnes)} />
              <Petit titre="30 jours" valeur={signe(p.kpi.gain)} couleur={p.kpi.gain} />
            </div>

            <div>
              <div className="mb-1 text-xs text-muted-foreground">Ses comptes</div>
              {p.comptes.length === 0 ? (
                <p className="text-xs text-muted-foreground">Aucun compte visible.</p>
              ) : (
                <div className="flex max-h-56 flex-col overflow-y-auto">
                  {p.comptes.map((c) => (
                    <button
                      key={c.compte_id}
                      onClick={() => {
                        fermer()
                        ouvrirCompte(c.username)
                      }}
                      className="flex items-center gap-2 rounded-md px-1 py-1.5 text-left text-sm hover:bg-muted"
                    >
                      <Avatar username={c.username} photo={c.photo} taille={24} anneau={anneau ? anneau(c) : etatCompte(c)} className="ring-offset-1" />
                      <span className="min-w-0 flex-1 truncate">@{c.username}</span>
                      <span className={cn("text-xs tabular-nums", (c.gain_pct ?? 0) > 0 && "text-emerald-400", (c.gain_pct ?? 0) < 0 && "text-red-400")}>
                        {pourcent(c.gain_pct)}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

function Petit({ titre, valeur, couleur }: { titre: string; valeur: string; couleur?: number }) {
  return (
    <div className="rounded-lg bg-muted/60 px-3 py-2">
      <div className="text-[11px] text-muted-foreground">{titre}</div>
      <div className={cn("font-semibold tabular-nums", couleur != null && couleur > 0 && "text-emerald-400", couleur != null && couleur < 0 && "text-red-400")}>
        {valeur}
      </div>
    </div>
  )
}
