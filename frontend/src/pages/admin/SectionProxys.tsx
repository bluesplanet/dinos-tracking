// Administration > Proxys : les proxys des comptes relecteurs (IP, pays, rotation, comptes attribués).
import { useState } from "react"
import { MoreHorizontal, Pencil, PlugZap, Plus, RefreshCw, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { ChampNombre } from "@/components/ChampNombre"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api } from "@/lib/api"
import { Chiffres, EnteteSection } from "@/pages/admin/Entete"
import { ETATS_PROXY, type Proxy } from "@/lib/collecte"
import { ilYa } from "@/lib/format"
import { cn } from "@/lib/utils"

type Champs = { nom: string; hote: string; port: string; identifiant: string; mot_de_passe: string; lien_rotation: string; max_comptes: string }
const VIDE: Champs = { nom: "", hote: "", port: "", identifiant: "", mot_de_passe: "", lien_rotation: "", max_comptes: "3" }

export function SectionProxys({ proxys, recharger }: { proxys: Proxy[]; recharger: () => void }) {
  const [ajout, setAjout] = useState(false)
  const [edition, setEdition] = useState<Proxy | null>(null)
  const [aSupprimer, setASupprimer] = useState<Proxy | null>(null)
  const [occupe, setOccupe] = useState<number | null>(null)

  async function action(id: number, promesse: Promise<unknown>, succes: string) {
    setOccupe(id)
    try {
      await promesse
      toast.success(succes)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setOccupe(null)
    }
    recharger()
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      <EnteteSection titre="Proxys" description="Chaque compte relecteur « auto » va sur le proxy le moins chargé.">
        <Button size="sm" onClick={() => setAjout((a) => !a)}>
          <Plus /> Ajouter un proxy
        </Button>
      </EnteteSection>

      <Chiffres
        items={[
          { titre: "Proxys", valeur: proxys.length, detail: `${proxys.filter((p) => p.etat === "ok").length} en marche` },
          {
            titre: "En erreur",
            valeur: proxys.filter((p) => p.etat === "erreur").length,
            detail: "ne répondent pas",
            ton: proxys.some((p) => p.etat === "erreur") ? "alerte" : undefined,
          },
          {
            titre: "Comptes placés",
            valeur: `${proxys.reduce((t, p) => t + p.comptes.length, 0)} / ${proxys.reduce((t, p) => t + p.max_comptes, 0)}`,
            detail: "places utilisées",
          },
          { titre: "Avec rotation d'IP", valeur: proxys.filter((p) => p.a_rotation).length, detail: "changent d'IP tout seuls" },
        ]}
      />

      {ajout && (
        <FormulaireProxy
          titre="Nouveau proxy"
          initial={VIDE}
          texteBouton="Tester et ajouter"
          envoyer={async (c) => {
            const p = await api<Proxy>("/administration/proxys", { methode: "POST", corps: versCorps(c, true) })
            if (p.etat === "erreur") toast.warning(`Proxy ajouté, mais il ne répond pas : vérifie l'adresse et les identifiants`)
            else toast.success(`Proxy ajouté · IP ${p.ip} (${p.pays})`)
            setAjout(false)
            recharger()
          }}
        />
      )}

      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        {proxys.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucun proxy : les comptes relecteurs passent par la connexion de ce PC.</p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {proxys.map((p) => {
              const etat = ETATS_PROXY[p.etat]
              const remplissage = Math.min(100, (p.comptes.length / p.max_comptes) * 100)
              return (
                <div key={p.id} className="flex flex-col gap-2 panneau p-4">
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate font-medium">{p.nom}</span>
                    <span className={cn("rounded-md px-2 py-0.5 text-xs", etat.couleur)} title={p.derniere_erreur ?? undefined}>{etat.texte}</span>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button variant="ghost" size="icon-sm" className="-mr-2" aria-label={`Options de ${p.nom}`}>
                          <MoreHorizontal />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onSelect={() => setEdition(p)}>
                          <Pencil /> Modifier
                        </DropdownMenuItem>
                        <DropdownMenuItem variant="destructive" onSelect={() => setASupprimer(p)}>
                          <Trash2 /> Supprimer
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {p.ip ? (
                      <>
                        {p.type === "socks5" ? "SOCKS5" : "HTTP"} · IP {p.ip} · {p.pays ?? "?"} {p.operateur && <>· {p.operateur}</>}
                        {p.ip_le && <div>IP changée {ilYa(p.ip_le)}</div>}
                      </>
                    ) : (
                      <>
                        {p.hote}:{p.port} · pas encore testé
                      </>
                    )}
                    {p.etat === "erreur" && p.derniere_erreur && <div className="truncate text-red-400" title={p.derniere_erreur}>{p.derniere_erreur}</div>}
                  </div>
                  <div className="mt-1 flex justify-between text-xs">
                    <span>Comptes</span>
                    <span className="tabular-nums">
                      {p.comptes.length} / {p.max_comptes}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-muted">
                    <div
                      className={cn("h-1.5 rounded-full", p.etat === "rotation" ? "bg-amber-400" : remplissage >= 100 ? "bg-sky-400" : "bg-emerald-400")}
                      style={{ width: `${remplissage}%` }}
                    />
                  </div>
                  <div className="flex min-h-6 flex-wrap gap-1">
                    {p.comptes.map((c) => (
                      <span key={c} className="rounded-md bg-muted px-2 py-0.5 text-xs">@{c}</span>
                    ))}
                    {p.comptes.length === 0 && <span className="text-xs text-muted-foreground">Aucun compte</span>}
                  </div>
                  <div className="mt-1 flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      className="flex-1"
                      disabled={occupe === p.id}
                      onClick={() => action(p.id, api(`/administration/proxys/${p.id}/tester`, { methode: "POST" }), `${p.nom} répond`)}
                    >
                      <PlugZap /> Tester
                    </Button>
                    {p.a_rotation && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="flex-1"
                        disabled={occupe === p.id || p.etat === "rotation"}
                        onClick={() =>
                          action(p.id, api(`/administration/proxys/${p.id}/changer-ip`, { methode: "POST" }), `${p.nom} : nouvelle IP`)
                        }
                      >
                        <RefreshCw className={occupe === p.id ? "animate-spin" : ""} /> Changer d'IP
                      </Button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {edition && (
        <Dialog open onOpenChange={(o) => !o && setEdition(null)}>
          <DialogContent className="sm:max-w-xl" overlayClassName="bg-black/50 backdrop-blur-sm">
            <DialogHeader>
              <DialogTitle>{edition.nom}</DialogTitle>
              <DialogDescription>Mot de passe et lien de rotation : laisse vide pour garder ceux enregistrés.</DialogDescription>
            </DialogHeader>
            <FormulaireProxy
              initial={{
                nom: edition.nom,
                hote: edition.hote,
                port: String(edition.port),
                identifiant: edition.identifiant ?? "",
                mot_de_passe: "",
                lien_rotation: "",
                max_comptes: String(edition.max_comptes),
              }}
              texteBouton="Enregistrer"
              secretsFacultatifs
              envoyer={async (c) => {
                await api(`/administration/proxys/${edition.id}`, { methode: "PATCH", corps: versCorps(c, false) })
                toast.success("Proxy modifié")
                setEdition(null)
                recharger()
              }}
            />
          </DialogContent>
        </Dialog>
      )}

      <Dialog open={aSupprimer !== null} onOpenChange={(o) => !o && setASupprimer(null)}>
        <DialogContent overlayClassName="bg-black/50 backdrop-blur-sm">
          <DialogHeader>
            <DialogTitle>Supprimer {aSupprimer?.nom} ?</DialogTitle>
            <DialogDescription>
              Ses comptes ({aSupprimer?.comptes.length ?? 0}) passeront sur un autre proxy s'ils sont en « auto », sinon par la connexion du PC.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setASupprimer(null)}>Annuler</Button>
            <Button
              variant="destructive"
              onClick={() => {
                if (aSupprimer) action(aSupprimer.id, api(`/administration/proxys/${aSupprimer.id}`, { methode: "DELETE" }), "Proxy supprimé")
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

function versCorps(c: Champs, creation: boolean) {
  const corps: Record<string, unknown> = {
    nom: c.nom,
    hote: c.hote.replace(/^https?:\/\//, ""),
    port: Number(c.port),
    identifiant: c.identifiant || (creation ? null : ""),
    max_comptes: Number(c.max_comptes) || 3,
  }
  if (creation || c.mot_de_passe) corps.mot_de_passe = c.mot_de_passe || null
  if (creation || c.lien_rotation) corps.lien_rotation = c.lien_rotation || null
  return corps
}

function FormulaireProxy({
  titre,
  initial,
  texteBouton,
  secretsFacultatifs,
  envoyer,
}: {
  titre?: string
  initial: Champs
  texteBouton: string
  secretsFacultatifs?: boolean
  envoyer: (c: Champs) => Promise<void>
}) {
  const [c, setC] = useState(initial)
  const [envoi, setEnvoi] = useState(false)
  const champ = (cle: keyof Champs, texte: string, props: React.ComponentProps<typeof Input> = {}) => (
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs">{texte}</Label>
      <Input value={c[cle]} onChange={(e) => setC({ ...c, [cle]: e.target.value })} autoComplete="off" {...props} />
    </div>
  )
  return (
    <form
      className={cn("grid gap-3 md:grid-cols-2", titre && "rounded-xl border border-dashed bg-card p-4")}
      onSubmit={async (ev) => {
        ev.preventDefault()
        setEnvoi(true)
        try {
          await envoyer(c)
        } catch (e) {
          toast.error((e as Error).message)
        } finally {
          setEnvoi(false)
        }
      }}
    >
      {titre && <div className="text-sm font-medium md:col-span-2">{titre}</div>}
      {champ("nom", "Nom", { placeholder: "Proxy 4G A", required: true })}
      <div className="grid grid-cols-[1fr_100px] gap-2">
        {champ("hote", "Hôte", { placeholder: "proxy.fournisseur.com", required: true })}
        {champ("port", "Port", { placeholder: "8080", inputMode: "numeric", required: true })}
      </div>
      {champ("identifiant", "Identifiant (facultatif)")}
      {champ("mot_de_passe", secretsFacultatifs ? "Mot de passe (vide = garder)" : "Mot de passe (facultatif)", { type: "password", autoComplete: "new-password" })}
      <div className="md:col-span-2">
        {champ("lien_rotation", secretsFacultatifs ? "Lien de rotation (vide = garder)" : "Lien de rotation (facultatif)", {
          placeholder: "https://…/change-ip?license=…",
        })}
      </div>
      <div className="flex items-end gap-3 md:col-span-2">
        <div className="flex flex-col gap-1.5">
          <Label className="text-xs">Comptes max</Label>
          <ChampNombre valeur={Number(c.max_comptes) || 1} min={1} max={50} onChange={(v) => setC({ ...c, max_comptes: String(v) })} />
        </div>
        <span className="flex-1 pb-2 text-xs text-muted-foreground">Le mot de passe et le lien sont chiffrés et ne s'affichent plus après.</span>
        <Button type="submit" disabled={envoi}>{envoi ? "Test…" : texteBouton}</Button>
      </div>
    </form>
  )
}
