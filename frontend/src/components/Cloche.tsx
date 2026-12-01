// La cloche des notifications (en-tête) : alertes des comptes qu'on suit selon son rôle,
// filtrables par alerte, triables, avec le VA du compte.
import { useCallback, useEffect, useMemo, useState } from "react"
import { Bell } from "lucide-react"

import { Avatar } from "@/components/Avatar"
import { Button } from "@/components/ui/button"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api } from "@/lib/api"
import type { Notification } from "@/lib/alertes"
import { heure, ilYa } from "@/lib/format"
import { alertesMasquees } from "@/lib/preferences"
import { useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"

type Tri = "recentes" | "compte" | "va" | "alerte"
type Filtre = "toutes" | "non_lues" | number // number = id d'une alerte

export function Cloche({ moiId, ouvrirCompte }: { moiId: number; ouvrirCompte: (username: string) => void }) {
  const [toutes, setListe] = useState<Notification[]>([])
  const [masquees, setMasquees] = useState<number[]>(() => alertesMasquees(moiId))
  useEffect(() => {
    const maj = () => setMasquees(alertesMasquees(moiId))
    window.addEventListener("dinos-tracking-preferences", maj)
    return () => window.removeEventListener("dinos-tracking-preferences", maj)
  }, [moiId])
  // Les alertes coupées dans Paramètres ne s'affichent pas
  const liste = useMemo(() => toutes.filter((n) => !masquees.includes(n.alerte_id)), [toutes, masquees])
  const [ouvert, setOuvert] = useState(false)
  const [filtre, setFiltre] = useState<Filtre>("toutes")
  const [tri, setTri] = useState<Tri>(() => (localStorage.getItem("dinos-tracking-tri-notifications") as Tri) || "recentes")

  const charger = useCallback(() => {
    api<Notification[]>("/notifications").then(setListe).catch(() => {})
  }, [])
  useEffect(() => {
    charger()
    const id = setInterval(charger, 300000) // secours si le temps réel est coupé
    return () => clearInterval(id)
  }, [charger])
  useTempsReel(["notifications"], charger)

  const nonLues = liste.filter((n) => !n.lu).length
  const alertes = useMemo(() => {
    const m = new Map<number, { id: number; nom: string; couleur: string; n: number }>()
    for (const n of liste) {
      const a = m.get(n.alerte_id) ?? { id: n.alerte_id, nom: n.alerte_nom, couleur: n.couleur, n: 0 }
      a.n++
      m.set(n.alerte_id, a)
    }
    return [...m.values()].sort((a, b) => b.n - a.n)
  }, [liste])

  const visibles = liste
    .filter((n) => (filtre === "toutes" ? true : filtre === "non_lues" ? !n.lu : n.alerte_id === filtre))
    .sort((a, b) => {
      if (tri === "compte") return (a.username ?? "").localeCompare(b.username ?? "") || b.cree_le.localeCompare(a.cree_le)
      if (tri === "va") return (a.va ?? "").localeCompare(b.va ?? "", "fr") || b.cree_le.localeCompare(a.cree_le)
      if (tri === "alerte") return a.alerte_nom.localeCompare(b.alerte_nom, "fr") || b.cree_le.localeCompare(a.cree_le)
      return b.cree_le.localeCompare(a.cree_le)
    })

  async function marquer(ids?: number[]) {
    await api("/notifications/lu", { methode: "POST", corps: { ids: ids ?? null } }).catch(() => {})
    charger()
  }

  const puce = (actif: boolean) =>
    cn("inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground", actif && "bg-muted text-foreground")

  return (
    <Popover open={ouvert} onOpenChange={setOuvert}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon-sm" className="relative" aria-label={`Notifications${nonLues ? ` (${nonLues} non lues)` : ""}`}>
          <Bell />
          {nonLues > 0 && (
            <span className="absolute -top-0.5 -right-0.5 min-w-4 rounded-full bg-red-500 px-1 text-[10px] leading-4 font-semibold text-white">
              {nonLues > 99 ? "99+" : nonLues}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="flex max-h-[75vh] w-[420px] flex-col p-0">
        <div className="flex items-center gap-2 border-b px-3 py-2">
          <span className="text-sm font-medium">Notifications</span>
          <span className="flex-1" />
          <Select
            value={tri}
            onValueChange={(v) => {
              setTri(v as Tri)
              localStorage.setItem("dinos-tracking-tri-notifications", v)
            }}
          >
            <SelectTrigger size="sm" className="h-7 w-36 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="recentes">Plus récentes</SelectItem>
              <SelectItem value="alerte">Par alerte</SelectItem>
              <SelectItem value="compte">Par compte</SelectItem>
              <SelectItem value="va">Par VA</SelectItem>
            </SelectContent>
          </Select>
          {nonLues > 0 && (
            <button className="text-xs text-sky-400 hover:underline" onClick={() => marquer()}>
              Tout marquer lu
            </button>
          )}
        </div>
        <div className="flex flex-wrap gap-1 border-b px-3 py-2">
          <button className={puce(filtre === "toutes")} onClick={() => setFiltre("toutes")}>
            Toutes <span className="opacity-60">{liste.length}</span>
          </button>
          {alertes.map((a) => (
            <button key={a.id} className={puce(filtre === a.id)} onClick={() => setFiltre(a.id)}>
              <span className="size-2 rounded-full" style={{ background: a.couleur }} />
              {a.nom} <span className="opacity-60">{a.n}</span>
            </button>
          ))}
          <button className={puce(filtre === "non_lues")} onClick={() => setFiltre("non_lues")}>
            Non lues <span className="opacity-60">{nonLues}</span>
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {visibles.length === 0 && <p className="px-3 py-6 text-center text-sm text-muted-foreground">Rien à signaler.</p>}
          {visibles.map((n) => (
            <button
              key={n.id}
              onClick={() => {
                if (!n.lu) marquer([n.id])
                setOuvert(false)
                if (n.username) ouvrirCompte(n.username)
              }}
              className={cn("flex w-full items-start gap-2.5 border-b px-3 py-2.5 text-left last:border-b-0 hover:bg-muted/50", n.lu && "opacity-60")}
            >
              <span className="mt-1.5 size-2 shrink-0 rounded-full" style={{ background: n.lu ? "transparent" : n.couleur }} />
              <Avatar username={n.username ?? n.va ?? "?"} photo={n.photo} taille={28} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm">{n.message}</span>
                <span className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1">
                    <span className="size-1.5 rounded-full" style={{ background: n.couleur }} />
                    {n.alerte_nom}
                  </span>
                  · {n.va && n.va !== "Sans VA" ? `VA ${n.va}` : "sans VA"} · <span title={heure(n.cree_le)}>{ilYa(n.cree_le)}</span>
                </span>
              </span>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  )
}
