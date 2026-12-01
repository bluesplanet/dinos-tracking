// Développeurs : les serveurs Discord acceptés sur le site (plein écran).
// Une carte par serveur (état, chiffres, pause, voir comme un admin, supprimer) ; à droite, l'ajout.
import { useCallback, useEffect, useState } from "react"
import { Eye, Pause, Play, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { voirCommePersonne } from "@/components/VoirComme"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { ilYa, nombre } from "@/lib/format"
import { nomServeur } from "@/lib/noms"
import type { Serveur, ServeurDiscord } from "@/lib/types"
import { cn } from "@/lib/utils"

const initiales = (nom: string) =>
  nom
    .split(/\s+/)
    .map((m) => m[0])
    .join("")
    .slice(0, 2)
    .toUpperCase()

function Chiffre({ n, texte }: { n: number; texte: string }) {
  return (
    <div className="flex flex-col items-center rounded-lg bg-muted/50 py-1.5">
      <span className="text-base font-semibold tabular-nums">{nombre(n)}</span>
      <span className="text-[11px] text-muted-foreground">{texte}</span>
    </div>
  )
}

export function Serveurs({ apresChangement }: { apresChangement: () => void }) {
  const [liste, setListe] = useState<Serveur[] | null>(null)
  const [mesDiscord, setMesDiscord] = useState<ServeurDiscord[] | null>(null)
  const [nouveau, setNouveau] = useState("")
  const [nomNouveau, setNomNouveau] = useState("")
  const [aSupprimer, setASupprimer] = useState<Serveur | null>(null)

  const charger = useCallback(() => {
    api<Serveur[]>("/serveurs").then(setListe).catch((e) => toast.error(e.message))
    api<ServeurDiscord[]>("/serveurs/discord").then(setMesDiscord).catch(() => setMesDiscord([]))
  }, [])
  useEffect(charger, [charger])

  async function action(promesse: Promise<unknown>, succes: string) {
    try {
      await promesse
      toast.success(succes)
      charger()
      apresChangement() // la liste des serveurs de la personne connectée change aussi
      return true
    } catch (e) {
      toast.error((e as Error).message)
      return false
    }
  }

  const aAjouter = (mesDiscord ?? []).filter((g) => !g.deja_ajoute)
  const actifs = (liste ?? []).filter((s) => s.actif)
  const total = (cle: "nb_membres" | "nb_suivis") => (liste ?? []).reduce((t, s) => t + s[cle], 0)

  return (
    <div className="page min-h-0 flex-1">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Serveurs</h2>
          <p className="description-page">Les serveurs Discord partenaires.</p>
        </div>
        {liste && (
          <span className="text-sm text-muted-foreground">
            {liste.length} serveur(s) · {actifs.length} actif(s) · {nombre(total("nb_membres"))} membres · {nombre(total("nb_suivis"))} comptes suivis
          </span>
        )}
      </div>

      <div className="grid min-h-0 flex-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        {/* Les serveurs */}
        <div className="min-h-0 overflow-y-auto pr-1">
          {liste === null ? (
            <Skeleton className="h-48" />
          ) : liste.length === 0 ? (
            <p className="text-sm text-muted-foreground">Aucun serveur pour l'instant : ajoute le premier à droite.</p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
              {liste.map((s) => (
                <div key={s.id} className={cn("flex flex-col gap-3 panneau p-4", !s.actif && "opacity-60")}>
                  <div className="flex items-center gap-3">
                    <span
                      className={cn(
                        "flex size-10 shrink-0 items-center justify-center rounded-xl text-sm font-semibold",
                        s.actif ? "bg-sky-500/15 text-sky-300" : "bg-muted text-muted-foreground",
                      )}
                    >
                      {initiales(nomServeur(s))}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium">{nomServeur(s)}</div>
                      <div className="truncate text-xs text-muted-foreground">
                        ID {s.guild_id}
                        {!s.nom && " · nom connu à la 1re connexion d'un membre"}
                      </div>
                    </div>
                    <span
                      className={cn(
                        "rounded-md px-2 py-0.5 text-xs",
                        s.actif ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300",
                      )}
                    >
                      {s.actif ? "Actif" : "En pause"}
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-1.5">
                    <Chiffre n={s.nb_membres} texte="membres" />
                    <Chiffre n={s.nb_suivis} texte="comptes" />
                    <Chiffre n={s.nb_equipes} texte="équipes" />
                    <Chiffre n={s.nb_alertes} texte="alertes" />
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {s.nb_admins} admin(s) · {s.nb_tl} TL · {s.dernier_releve ? `dernier relevé ${ilYa(s.dernier_releve)}` : "pas encore relevé"}
                    {!s.actif && " · personne n'y a accès"}
                  </div>
                  <div className="mt-auto flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      className="flex-1"
                      onClick={() =>
                        action(
                          api(`/serveurs/${s.id}`, { methode: "PATCH", corps: { actif: !s.actif } }),
                          s.actif ? "Serveur mis en pause (ses membres n'ont plus accès)" : "Serveur réactivé",
                        )
                      }
                    >
                      {s.actif ? <><Pause /> Mettre en pause</> : <><Play /> Réactiver</>}
                    </Button>
                    {s.actif && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="flex-1"
                        disabled={!s.un_admin_id}
                        title={s.un_admin_id ? undefined : "Aucun admin (hors développeurs) sur ce serveur"}
                        onClick={() => s.un_admin_id && voirCommePersonne(s.un_admin_id)}
                      >
                        <Eye /> Voir comme un admin
                      </Button>
                    )}
                    <Button size="icon-sm" variant="outline" className="size-8" aria-label={`Supprimer ${nomServeur(s)}`} onClick={() => setASupprimer(s)}>
                      <Trash2 />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Ajouter */}
        <aside className="flex flex-col gap-3 panneau p-4">
          <div>
            <div className="font-medium">Ajouter un serveur</div>
            <div className="text-xs text-muted-foreground">Ses membres pourront entrer sur le site (rôle « Utilisateur » par défaut).</div>
          </div>
          <div className="text-xs text-muted-foreground">Tes serveurs Discord pas encore ajoutés :</div>
          {mesDiscord === null ? (
            <Skeleton className="h-16" />
          ) : aAjouter.length === 0 ? (
            <p className="text-xs text-muted-foreground">Tous tes serveurs Discord sont déjà là.</p>
          ) : (
            <div className="flex flex-col">
              {aAjouter.map((g) => (
                <div key={g.guild_id} className="flex items-center gap-2 border-t py-2 first:border-t-0">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-muted text-[10px] font-semibold">
                    {initiales(g.nom ?? "?")}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-sm">{g.nom ?? g.guild_id}</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-7 text-sky-400"
                    onClick={() => action(api("/serveurs", { methode: "POST", corps: { guild_id: g.guild_id } }), `${g.nom} ajouté`)}
                  >
                    <Plus /> Ajouter
                  </Button>
                </div>
              ))}
            </div>
          )}
          <form
            className="flex flex-col gap-2 border-t pt-3"
            onSubmit={async (ev) => {
              ev.preventDefault()
              const id = nouveau.trim()
              if (!/^\d{15,22}$/.test(id)) return toast.error("Un ID de serveur Discord, c'est 15 à 22 chiffres")
              const corps = { guild_id: id, nom: nomNouveau.trim() || undefined }
              if (await action(api("/serveurs", { methode: "POST", corps }), "Serveur ajouté")) {
                setNouveau("")
                setNomNouveau("")
              }
            }}
          >
            <div className="text-xs text-muted-foreground">
              Ou par son ID (clic droit sur le serveur → Copier l'identifiant, avec le mode développeur de Discord) :
            </div>
            <Input value={nouveau} onChange={(e) => setNouveau(e.target.value)} placeholder="ID du serveur" inputMode="numeric" required />
            <Input value={nomNouveau} onChange={(e) => setNomNouveau(e.target.value)} placeholder="Nom (facultatif)" />
            <Button type="submit" size="sm">
              <Plus /> Ajouter
            </Button>
          </form>
        </aside>
      </div>

      <AlertDialog open={aSupprimer !== null} onOpenChange={(o) => !o && setASupprimer(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Supprimer {nomServeur(aSupprimer)} ?</AlertDialogTitle>
            <AlertDialogDescription>
              Ses membres, ses équipes, ses alertes et ses {aSupprimer?.nb_suivis} compte(s) suivi(s) seront effacés définitivement. Les
              chiffres Instagram restent pour les comptes encore suivis sur un autre serveur. Pour couper l'accès sans rien perdre, mets-le
              plutôt en pause.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => aSupprimer && action(api(`/serveurs/${aSupprimer.id}`, { methode: "DELETE" }), "Serveur supprimé")}
            >
              Supprimer définitivement
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
