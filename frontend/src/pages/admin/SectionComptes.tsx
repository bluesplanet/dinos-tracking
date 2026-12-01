// Administration > Comptes : les comptes Instagram qui font les relevés.
import { useCallback, useEffect, useState } from "react"
import { Check, KeyRound, MoreHorizontal, Pause, Play, Plus, RefreshCw, Route, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { Chiffres, EnteteSection } from "@/pages/admin/Entete"
import { ImportRelecteurs } from "@/pages/admin/ImportRelecteurs"
import { ETATS_RELECTEUR, type Proxy, type Relecteur } from "@/lib/collecte"
import { heure } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useTempsReel } from "@/lib/tempsReel"

const AUTO = "auto"
const SANS = "sans"
const COLONNES = "grid-cols-[minmax(0,1.6fr)_minmax(0,1.4fr)_minmax(0,1fr)_110px_40px]"

/** Valeur du menu « proxy » : auto, sans proxy, ou un proxy précis. */
const valeurProxy = (r: { proxy_auto: boolean; proxy_id: number | null }) => (r.proxy_auto ? AUTO : r.proxy_id ? String(r.proxy_id) : SANS)
const corpsProxy = (v: string) => (v === AUTO ? { proxy_auto: true } : { proxy_auto: false, proxy_id: v === SANS ? null : Number(v) })

export function BadgeEtat({ r }: { r: Pick<Relecteur, "etat" | "actif" | "en_service" | "derniere_erreur" | "repos_jusqu"> }) {
  if (!r.actif) return <span className="rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">En pause</span>
  const e = ETATS_RELECTEUR[r.etat]
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs", e.couleur)} title={r.derniere_erreur ?? undefined}>
      {(r.etat === "connexion" || (r.etat === "connecte" && r.en_service)) && <span className="size-1.5 animate-pulse rounded-full bg-current" />}
      {r.etat === "connecte" && r.en_service ? "Relève…" : e.texte}
      {r.etat === "repos" && r.repos_jusqu && <span className="opacity-70">jusqu'à {heure(r.repos_jusqu)}</span>}
    </span>
  )
}

export function SectionComptes({ proxys }: { proxys: Proxy[] }) {
  const [liste, setListe] = useState<Relecteur[] | null>(null)
  const [ajout, setAjout] = useState(false)
  const [edition, setEdition] = useState<Relecteur | null>(null)
  const [aSupprimer, setASupprimer] = useState<Relecteur | null>(null)

  const charger = useCallback(() => {
    api<Relecteur[]>("/administration/relecteurs").then(setListe).catch((e) => toast.error(e.message))
  }, [])
  useEffect(() => {
    charger()
    const id = setInterval(charger, 60000) // secours si le temps réel est coupé
    return () => clearInterval(id)
  }, [charger])
  useTempsReel(["relecteurs", "proxys"], charger)

  async function action(promesse: Promise<unknown>, succes: string) {
    try {
      await promesse
      toast.success(succes)
    } catch (e) {
      toast.error((e as Error).message)
    }
    charger()
  }

  const base = "/administration/relecteurs"

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      <EnteteSection titre="Comptes relecteurs" description="Les comptes Instagram qui font les relevés, chacun avec son proxy.">
        <ImportRelecteurs apres={charger} />
        <Button size="sm" onClick={() => setAjout((a) => !a)}>
          <Plus /> Ajouter
        </Button>
      </EnteteSection>

      {liste && (
        <Chiffres
          items={[
            { titre: "Actifs", valeur: liste.filter((r) => r.actif).length, detail: `sur ${liste.length} compte(s)` },
            {
              titre: "À vérifier",
              valeur: liste.filter((r) => r.actif && ["code_demande", "refuse", "erreur"].includes(r.etat)).length,
              detail: "code, refus ou erreur",
              ton: liste.some((r) => r.actif && ["code_demande", "refuse", "erreur"].includes(r.etat)) ? "alerte" : undefined,
            },
            {
              titre: "Relevés 24 h",
              valeur: liste.reduce((t, r) => t + r.releves_24h, 0),
              detail: `${liste.reduce((t, r) => t + r.erreurs_24h, 0)} erreur(s)`,
            },
            { titre: "Au travail", valeur: liste.filter((r) => r.en_service).length, detail: `${proxys.length} proxy(s) disponible(s)` },
          ]}
        />
      )}

      {ajout && <FormulaireAjout proxys={proxys} apres={() => { setAjout(false); charger() }} />}

      {liste === null ? (
        <Skeleton className="h-40" />
      ) : (
        <div className={cn("flex min-h-0 flex-col overflow-hidden panneau", liste.length > 0 && "flex-1")}>
          <div className={cn("grid items-center gap-3 border-b px-4 py-2 text-xs text-muted-foreground", COLONNES)}>
            <span>Compte</span>
            <span>État</span>
            <span>Proxy</span>
            <span className="text-right">Relevés 24 h</span>
            <span />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {liste.length === 0 && (
              <p className="px-4 py-6 text-sm text-muted-foreground">Aucun compte relecteur : ajoute-en un pour que les relevés puissent tourner.</p>
            )}
            {liste.map((r) => (
              <div key={r.id} className={cn("grid items-center gap-3 border-b px-4 py-2.5 text-sm last:border-b-0", COLONNES, !r.actif && "opacity-60")}>
                <div className="flex min-w-0 items-center gap-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">
                    {r.username.slice(0, 2).toUpperCase()}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate font-medium">@{r.username}</div>
                    <div className="truncate text-xs text-muted-foreground">
                      {[r.a_totp && "2FA", r.ajoute_par && `par ${r.ajoute_par}`]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </div>
                </div>

                <div className="flex min-w-0 flex-col items-start gap-1">
                  <BadgeEtat r={r} />
                  {r.etat === "code_demande" && r.actif && <SaisieCode url={`${base}/${r.id}/code`} apres={charger} />}
                  {r.derniere_erreur && r.etat !== "code_demande" && (
                    <span className="max-w-full truncate text-xs text-muted-foreground" title={r.derniere_erreur}>{r.derniere_erreur}</span>
                  )}
                </div>

                <span className="truncate text-xs text-muted-foreground">
                  {r.proxy_nom ?? "Sans proxy"} {r.proxy_auto && <span className="opacity-70">· auto</span>}
                </span>
                <span className="text-right tabular-nums">
                  {r.releves_24h}
                  {r.erreurs_24h > 0 && <span className="ml-1 text-xs text-red-400">· {r.erreurs_24h} err.</span>}
                </span>

                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="ghost" size="icon-sm" aria-label={`Actions pour @${r.username}`}>
                      <MoreHorizontal />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onSelect={() => action(api(`${base}/${r.id}/reconnecter`, { methode: "POST" }), `Reconnexion de @${r.username}`)}>
                      <RefreshCw /> Reconnecter
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => setEdition(r)}>
                      <KeyRound /> Mot de passe, 2FA, proxy
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      onSelect={() =>
                        action(api(`${base}/${r.id}`, { methode: "PATCH", corps: { actif: !r.actif } }), r.actif ? `@${r.username} en pause` : `@${r.username} reprend`)
                      }
                    >
                      {r.actif ? <><Pause /> Mettre en pause</> : <><Play /> Reprendre</>}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem variant="destructive" onSelect={() => setASupprimer(r)}>
                      <Trash2 /> Supprimer
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            ))}
          </div>
          <div className="border-t px-4 py-2 text-xs text-muted-foreground">
            <Route className="mr-1 inline size-3" /> « auto » : le proxy le moins chargé est choisi seul. Les mots de passe sont chiffrés et ne
            s'affichent jamais.
          </div>
        </div>
      )}

      {edition && <FenetreEdition r={edition} proxys={proxys} fermer={() => setEdition(null)} apres={charger} />}

      <Dialog open={aSupprimer !== null} onOpenChange={(o) => !o && setASupprimer(null)}>
        <DialogContent overlayClassName="bg-black/50 backdrop-blur-sm">
          <DialogHeader>
            <DialogTitle>Supprimer @{aSupprimer?.username} ?</DialogTitle>
            <DialogDescription>
              Il ne fera plus de relevés. Son mot de passe est effacé du site. Les relevés déjà faits restent.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setASupprimer(null)}>Annuler</Button>
            <Button
              variant="destructive"
              onClick={() => {
                if (aSupprimer) action(api(`${base}/${aSupprimer.id}`, { methode: "DELETE" }), `@${aSupprimer.username} supprimé`)
                setASupprimer(null)
              }}
            >
              Supprimer
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** Petite case pour taper le code envoyé par Instagram. */
export function SaisieCode({ url, apres }: { url: string; apres: () => void }) {
  const [code, setCode] = useState("")
  return (
    <form
      className="flex gap-1"
      onSubmit={async (ev) => {
        ev.preventDefault()
        try {
          await api(url, { methode: "POST", corps: { code } })
          toast.success("Code envoyé à Instagram")
          setCode("")
        } catch (e) {
          toast.error((e as Error).message)
        }
        apres()
      }}
    >
      <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Code reçu" inputMode="numeric" className="h-7 w-28" required />
      <Button type="submit" size="icon-sm" aria-label="Envoyer le code">
        <Check />
      </Button>
    </form>
  )
}

function ChoixProxy({ proxys, valeur, onChange }: { proxys: Proxy[]; valeur: string; onChange: (v: string) => void }) {
  return (
    <Select value={valeur} onValueChange={onChange}>
      <SelectTrigger className="w-full">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={AUTO}>Automatique</SelectItem>
        <SelectItem value={SANS}>Sans proxy (connexion du PC)</SelectItem>
        {proxys.map((p) => (
          <SelectItem key={p.id} value={String(p.id)}>
            {p.nom} · {p.comptes.length}/{p.max_comptes}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function FormulaireAjout({ proxys, apres }: { proxys: Proxy[]; apres: () => void }) {
  const [f, setF] = useState({ username: "", mot_de_passe: "", totp: "", proxy: AUTO })
  const [envoi, setEnvoi] = useState(false)
  return (
    <form
      className="grid gap-3 rounded-xl border border-dashed bg-card p-4 md:grid-cols-[1fr_1fr_1fr_200px_auto]"
      onSubmit={async (ev) => {
        ev.preventDefault()
        setEnvoi(true)
        try {
          await api("/administration/relecteurs", {
            methode: "POST",
            corps: { username: f.username, mot_de_passe: f.mot_de_passe, totp: f.totp || null, ...corpsProxy(f.proxy) },
          })
          toast.success(`@${f.username.replace("@", "")} ajouté : connexion en arrière-plan`)
          apres()
        } catch (e) {
          toast.error((e as Error).message)
        } finally {
          setEnvoi(false)
        }
      }}
    >
      <Input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="Nom d'utilisateur" required autoComplete="off" />
      <Input
        type="password"
        value={f.mot_de_passe}
        onChange={(e) => setF({ ...f, mot_de_passe: e.target.value })}
        placeholder="Mot de passe"
        required
        autoComplete="new-password"
      />
      <Input value={f.totp} onChange={(e) => setF({ ...f, totp: e.target.value })} placeholder="Clé 2FA (facultatif)" autoComplete="off" />
      <ChoixProxy proxys={proxys} valeur={f.proxy} onChange={(v) => setF({ ...f, proxy: v })} />
      <Button type="submit" disabled={envoi}>Connecter</Button>
    </form>
  )
}

function FenetreEdition({ r, proxys, fermer, apres }: { r: Relecteur; proxys: Proxy[]; fermer: () => void; apres: () => void }) {
  const [f, setF] = useState({ mot_de_passe: "", totp: "", retirerTotp: false, proxy: valeurProxy(r) })
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent overlayClassName="bg-black/50 backdrop-blur-sm">
        <DialogHeader>
          <DialogTitle>@{r.username}</DialogTitle>
          <DialogDescription>Laisse vide ce que tu ne changes pas. Changer le mot de passe, la 2FA ou le proxy reconnecte le compte.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label>Nouveau mot de passe</Label>
            <Input type="password" value={f.mot_de_passe} onChange={(e) => setF({ ...f, mot_de_passe: e.target.value })} autoComplete="new-password" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>Clé 2FA {r.a_totp && <span className="text-xs font-normal text-muted-foreground">(une clé est enregistrée)</span>}</Label>
            <Input value={f.totp} onChange={(e) => setF({ ...f, totp: e.target.value })} placeholder={r.a_totp ? "Nouvelle clé" : "Facultatif"} />
            {r.a_totp && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <input type="checkbox" checked={f.retirerTotp} onChange={(e) => setF({ ...f, retirerTotp: e.target.checked })} /> Retirer la clé 2FA
              </label>
            )}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>Proxy</Label>
            <ChoixProxy proxys={proxys} valeur={f.proxy} onChange={(v) => setF({ ...f, proxy: v })} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={fermer}>Annuler</Button>
          <Button
            onClick={async () => {
              const corps: Record<string, unknown> = {}
              if (f.mot_de_passe) corps.mot_de_passe = f.mot_de_passe
              if (f.totp) corps.totp = f.totp
              else if (f.retirerTotp) corps.totp = ""
              if (f.proxy !== valeurProxy(r)) Object.assign(corps, corpsProxy(f.proxy))
              try {
                await api(`/administration/relecteurs/${r.id}`, { methode: "PATCH", corps })
                toast.success("Enregistré")
                fermer()
              } catch (e) {
                toast.error((e as Error).message)
              }
              apres()
            }}
          >
            Enregistrer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

