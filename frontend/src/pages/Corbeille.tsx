// Page Corbeille (admins et développeurs) : les comptes qu'on ne suit plus, avec toutes leurs données.
// Motif (banni, pas de performance, abandonné, autre), date et auteur du retrait, chiffres au moment du retrait.
// « Stats » ouvre la fiche en lecture seule ; « Remettre » le suit de nouveau ; effacer pour de bon : devs seulement.
import { useCallback, useEffect, useState } from "react"
import { RotateCcw, Trash2, UserRoundPlus } from "lucide-react"
import { toast } from "sonner"

import { Avatar } from "@/components/Avatar"
import { FicheCompte } from "@/components/FicheCompte"
import { MOTIFS } from "@/components/FenetreRetrait"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { compact, nombre } from "@/lib/format"
import { useTempsReel } from "@/lib/tempsReel"
import type { Membre, Moi } from "@/lib/types"
import { nomUtilisateur } from "@/lib/noms"
import { cn } from "@/lib/utils"
import { Segment } from "@/components/Systeme"

type Retire = {
  id: number
  serveur_id: number
  serveur_nom: string | null
  compte_id: number
  username: string
  nom: string | null
  photo: string | null
  demo: boolean
  ajoute_le: string
  retire_le: string | null
  retire_par_nom: string | null
  motif: string | null
  motif_detail: string | null
  va: string | null
  abonnes: number | null
  vues_30j: number
  publications: number
  suivi_ailleurs: boolean
}
type Donnees = { comptes: Retire[]; par_motif: Record<string, number> }

const COULEURS: Record<string, string> = {
  banni: "bg-red-500/15 text-red-300",
  performance: "bg-muted text-muted-foreground",
  abandonne: "bg-amber-500/15 text-amber-300",
  autre: "bg-sky-500/15 text-sky-300",
}

const date = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "2-digit" }) : "–")
const jours = (de: string, a: string | null) => Math.max(0, Math.round(((a ? new Date(a).getTime() : Date.now()) - new Date(de).getTime()) / 864e5))

export function Corbeille({ moi, version, relever }: { moi: Moi; version: number; relever: (u: string) => void }) {
  const [d, setD] = useState<Donnees | null>(null)
  const [filtre, setFiltre] = useState<string>("tous")
  const [stats, setStats] = useState<string | null>(null)
  // « Donner à… » : remettre un compte en le confiant à un autre VA du serveur (ex. celui d'un VA banni)
  const [aDonner, setADonner] = useState<Retire | null>(null)
  const [membres, setMembres] = useState<Membre[] | null>(null)
  const [choisi, setChoisi] = useState<string>("")
  useEffect(() => {
    if (!aDonner) return
    setMembres(null)
    setChoisi("")
    api<Membre[]>(`/serveurs/${aDonner.serveur_id}/membres`)
      .then((l) => setMembres(l.filter((m) => m.actif)))
      .catch((e) => toast.error(e.message))
  }, [aDonner])
  const dev = moi.developpeur && !moi.vu_par

  const charger = useCallback(() => {
    api<Donnees>("/corbeille")
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [])
  useEffect(charger, [charger, version])
  useTempsReel(["comptes"], charger)

  async function action(p: Promise<unknown>, succes: string) {
    try {
      await p
      toast.success(succes)
    } catch (e) {
      toast.error((e as Error).message)
    }
    charger()
  }

  const liste = d ? d.comptes.filter((c) => filtre === "tous" || (filtre === "sans" ? !c.motif : c.motif === filtre)) : []
  const puces = [
    { v: "tous", texte: "Tous", n: d?.comptes.length ?? 0 },
    ...MOTIFS.map((m) => ({ v: m.v, texte: m.court, n: d?.par_motif[m.v] ?? 0 })),
    ...(d?.par_motif.sans ? [{ v: "sans", texte: "Sans motif (avant)", n: d.par_motif.sans }] : []),
  ]

  return (
    <div className="page">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Corbeille</h2>
          <p className="description-page">Les comptes retirés, gardés avec tous leurs chiffres.</p>
        </div>
        <span className="text-sm text-muted-foreground">
          {d ? `${nombre(d.comptes.length)} compte(s) retiré(s), gardés avec leurs chiffres` : ""}
        </span>
        <div className="entete-page-actions">
          <Segment
            valeur={filtre}
            options={puces.map((p) => ({ v: p.v, texte: <>{p.texte} <span className="opacity-60">{p.n}</span></> }))}
            onChange={setFiltre}
          />
        </div>
      </div>

      {!d ? (
        <Skeleton className="h-96" />
      ) : liste.length === 0 ? (
        <p className="panneau p-6 text-center text-sm text-muted-foreground">Aucun compte retiré ici.</p>
      ) : (
        <section className="panneau">
          <div className="grid grid-cols-[minmax(0,1.6fr)_8rem_9rem_5rem_5rem_4rem_15rem] gap-3 border-b px-4 py-2 text-xs text-muted-foreground">
            <span>Compte</span>
            <span>Motif</span>
            <span>Retiré</span>
            <span className="text-right">Abonnés</span>
            <span className="text-right">Vues 30 j</span>
            <span className="text-right">Posts</span>
            <span />
          </div>
          {liste.map((c) => {
            const motif = MOTIFS.find((m) => m.v === c.motif)
            return (
              <div key={c.id} className="grid grid-cols-[minmax(0,1.6fr)_8rem_9rem_5rem_5rem_4rem_15rem] items-center gap-3 border-b px-4 py-2 text-sm last:border-b-0">
                <div className="flex min-w-0 items-center gap-2.5">
                  <Avatar username={c.username} photo={c.photo} taille={30} />
                  <div className="min-w-0">
                    <div className="truncate">@{c.username}</div>
                    <div className="truncate text-xs text-muted-foreground">
                      {c.va ? `VA ${c.va}` : "sans VA"} · {c.serveur_nom ?? "serveur"} · suivi {jours(c.ajoute_le, c.retire_le)} j
                      {c.suivi_ailleurs && " · encore suivi ailleurs"}
                    </div>
                  </div>
                </div>
                <div className="min-w-0">
                  <span className={cn("rounded px-1.5 py-0.5 text-xs", COULEURS[c.motif ?? ""] ?? "bg-muted text-muted-foreground")}>
                    {motif?.court ?? "Sans motif"}
                  </span>
                  {c.motif_detail && <div className="mt-0.5 truncate text-xs text-muted-foreground" title={c.motif_detail}>{c.motif_detail}</div>}
                </div>
                <div className="text-xs text-muted-foreground">
                  {date(c.retire_le)}
                  {c.retire_par_nom && <div className="truncate">par {c.retire_par_nom}</div>}
                </div>
                <span className="text-right tabular-nums">{compact(c.abonnes)}</span>
                <span className="text-right tabular-nums">{compact(c.vues_30j)}</span>
                <span className="text-right tabular-nums">{nombre(c.publications)}</span>
                <div className="flex justify-end gap-1">
                  <Button size="sm" variant="outline" onClick={() => setStats(c.username)}>Stats</Button>
                  {!moi.vu_par && (
                    <Button size="sm" variant="ghost" title="Le suivre de nouveau" onClick={() => action(api(`/corbeille/${c.id}/remettre`, { methode: "POST" }), `@${c.username} est de nouveau suivi`)}>
                      <RotateCcw /> Remettre
                    </Button>
                  )}
                  {!moi.vu_par && (
                    <Button size="sm" variant="ghost" title="Le suivre de nouveau, confié à un autre VA" aria-label={`Donner @${c.username} à un autre VA`} onClick={() => setADonner(c)}>
                      <UserRoundPlus />
                    </Button>
                  )}
                  {dev && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-red-400"
                      aria-label={`Effacer @${c.username} pour de bon`}
                      title="Effacer pour de bon (ses chiffres aussi, s'il n'est suivi nulle part ailleurs)"
                      onClick={() => {
                        if (confirm(`Effacer @${c.username} pour de bon ? Ses chiffres seront perdus s'il n'est suivi sur aucun autre serveur. Ça ne peut pas être annulé.`))
                          action(api(`/corbeille/${c.id}`, { methode: "DELETE" }), `@${c.username} effacé`)
                      }}
                    >
                      <Trash2 />
                    </Button>
                  )}
                </div>
              </div>
            )
          })}
        </section>
      )}
      <p className="text-xs text-muted-foreground">
        Abonnés et vues : au moment du retrait. Remettre un compte le suit de nouveau, comme un nouvel ajout. Les VA ne voient pas cette page.
      </p>

      <Sheet open={stats != null} onOpenChange={(o) => !o && setStats(null)}>
        <SheetContent side="right" className="overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-4xl">
          <SheetTitle className="sr-only">Statistiques de @{stats}</SheetTitle>
          {stats && <FicheCompte username={stats} moi={moi} version={version} relever={relever} onChange={charger} lectureSeule />}
        </SheetContent>
      </Sheet>
    <Dialog open={!!aDonner} onOpenChange={(o) => !o && setADonner(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Donner @{aDonner?.username} à un autre VA</DialogTitle>
            <DialogDescription>Le compte est de nouveau suivi, avec tout son historique, au nom du VA choisi.</DialogDescription>
          </DialogHeader>
          <Select value={choisi} onValueChange={setChoisi}>
            <SelectTrigger className="w-full">
              <SelectValue placeholder={membres ? "Choisir un VA du serveur" : "Chargement…"} />
            </SelectTrigger>
            <SelectContent>
              {(membres ?? []).map((m) => (
                <SelectItem key={m.id} value={String(m.id)}>
                  {nomUtilisateur(m)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setADonner(null)}>Annuler</Button>
            <Button
              disabled={!choisi}
              onClick={() => {
                const c = aDonner!
                setADonner(null)
                action(
                  api(`/corbeille/${c.id}/remettre`, { methode: "POST", corps: { proprietaire_id: Number(choisi) } }),
                  `@${c.username} est de nouveau suivi`,
                )
              }}
            >
              Donner et remettre
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
