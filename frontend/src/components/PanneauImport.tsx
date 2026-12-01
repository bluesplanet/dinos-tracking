// Panneau à droite, sur toutes les pages : suivi de mon dernier import de comptes, compte par compte.
// Repliable en une fine bande avec le cercle de progression.
import { useCallback, useEffect, useState, useRef } from "react"
import { ChevronRight, Copy, Pause, Play, X } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import { useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"

export type EtatImport = {
  id: string
  total: number
  faits: number
  en_cours: string | null
  noms: string[]
  ajoutes: string[]
  deja: string[]
  prives: string[]
  erreurs: { username: string; erreur: string }[]
  fini: boolean
  pause: boolean
}

type Statut = "ajoute" | "deja" | "prive" | "erreur" | "refuse" | "cours" | "attente"
const STATUTS: Record<Statut, { texte: string; classe: string }> = {
  ajoute: { texte: "Ajouté", classe: "bg-emerald-500/15 text-emerald-400" },
  deja: { texte: "Déjà suivi", classe: "bg-muted text-muted-foreground" },
  prive: { texte: "Privé", classe: "bg-amber-500/15 text-amber-400" },
  erreur: { texte: "N'existe pas", classe: "bg-red-500/15 text-red-400" },
  refuse: { texte: "Refusé", classe: "bg-red-500/15 text-red-400" },
  cours: { texte: "Vérification…", classe: "bg-sky-500/15 text-sky-400" },
  attente: { texte: "En attente", classe: "text-muted-foreground" },
}

/** Ouvre le panneau depuis n'importe où (après le lancement d'un import). */
export function ouvrirPanneauImport() {
  window.dispatchEvent(new Event("panneau-import"))
}

function Cercle({ pct, taille, epaisseur }: { pct: number; taille: number; epaisseur: number }) {
  const r = (taille - epaisseur) / 2
  const c = 2 * Math.PI * r
  return (
    <svg width={taille} height={taille} className="-rotate-90">
      <circle cx={taille / 2} cy={taille / 2} r={r} fill="none" strokeWidth={epaisseur} className="stroke-muted" />
      <circle
        cx={taille / 2}
        cy={taille / 2}
        r={r}
        fill="none"
        strokeWidth={epaisseur}
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={c * (1 - pct / 100)}
        className="stroke-emerald-400 transition-all duration-500"
      />
    </svg>
  )
}

export function PanneauImport() {
  const [etat, setEtat] = useState<EtatImport | null>(null)
  const [ouvert, setOuvert] = useState(true)
  const [cache, setCache] = useState(() => sessionStorage.getItem("dinos-tracking-import-ferme") ?? "")
  const [filtre, setFiltre] = useState<"tous" | "ajoutes" | "non">("tous")

  const precedent = useRef<EtatImport | null>(null)
  const charger = useCallback(() => {
    api<EtatImport | null>("/suivis/import-actif")
      .then((e) => {
        const avant = precedent.current
        if (e?.fini && avant && avant.id === e.id && !avant.fini) toast.success(`Import terminé : ${e.ajoutes.length} compte(s) ajouté(s)`)
        precedent.current = e
        setEtat(e)
      })
      .catch(() => {})
  }, [])
  useEffect(charger, [charger])
  useTempsReel(["import"], charger)
  const visible = !!etat && cache !== etat.id
  useEffect(() => {
    // La page se décale pour laisser la place au panneau (écrans larges ; sur téléphone il passe par-dessus)
    document.documentElement.style.setProperty("--panneau-import", !visible ? "0px" : ouvert ? "20rem" : "3.5rem")
    return () => document.documentElement.style.setProperty("--panneau-import", "0px")
  }, [visible, ouvert])
  useEffect(() => {
    const f = () => {
      setOuvert(true)
      setCache("")
      sessionStorage.removeItem("dinos-tracking-import-ferme")
      charger()
    }
    window.addEventListener("panneau-import", f)
    return () => window.removeEventListener("panneau-import", f)
  }, [charger])

  if (!etat || cache === etat.id) return null

  const erreurs = new Map(etat.erreurs.map((x) => [x.username, x.erreur]))
  const statut = (n: string): Statut =>
    etat.ajoutes.includes(n) ? "ajoute" : etat.deja.includes(n) ? "deja" : etat.prives.includes(n) ? "prive"
      : erreurs.has(n) ? (/existe pas/.test(erreurs.get(n)!) ? "erreur" : "refuse") : etat.en_cours === n ? "cours" : "attente"
  const pct = etat.total ? Math.round((etat.faits / etat.total) * 100) : 0
  const refuses = etat.noms.filter((n) => ["deja", "prive", "erreur", "refuse"].includes(statut(n)))
  const lignes = etat.noms.filter((n) =>
    filtre === "tous" ? true : filtre === "ajoutes" ? statut(n) === "ajoute" : refuses.includes(n),
  )

  async function pause(p: boolean) {
    try {
      setEtat(await api<EtatImport>(`/suivis/import/${etat!.id}/pause?pause=${p}`, { methode: "POST" }))
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  if (!ouvert)
    return (
      <button
        type="button"
        onClick={() => setOuvert(true)}
        title="Ouvrir le suivi de l'import"
        className="fixed right-0 top-1/3 z-40 flex flex-col items-center gap-2 rounded-l-lg border border-r-0 bg-card px-1.5 py-3 shadow-md"
      >
        <div className="relative grid place-items-center">
          <Cercle pct={pct} taille={36} epaisseur={4} />
          <span className="absolute text-[10px] font-medium tabular-nums">{pct}%</span>
        </div>
        <span className="text-[10px] tabular-nums text-muted-foreground">
          {etat.faits}/{etat.total}
        </span>
      </button>
    )

  const compteur = (n: number, texte: string, classe: string) => (
    <div className="flex flex-col items-center">
      <span className={cn("text-base font-medium tabular-nums", classe)}>{n}</span>
      <span className="text-[10px] text-muted-foreground">{texte}</span>
    </div>
  )

  return (
    <aside className="fixed bottom-0 right-0 top-14 z-40 flex w-80 max-w-full flex-col border-l bg-card shadow-xl">
      <div className="flex items-center gap-2 border-b px-3 py-2">
        <span className="flex-1 text-sm font-medium">
          {etat.fini ? "Import terminé" : etat.pause ? "Import en pause" : "Import en cours"}
        </span>
        <button type="button" title="Replier" onClick={() => setOuvert(false)} className="rounded p-1 hover:bg-muted">
          <ChevronRight className="size-4" />
        </button>
        {etat.fini && (
          <button
            type="button"
            title="Fermer"
            onClick={() => {
              sessionStorage.setItem("dinos-tracking-import-ferme", etat.id)
              setCache(etat.id)
            }}
            className="rounded p-1 hover:bg-muted"
          >
            <X className="size-4" />
          </button>
        )}
      </div>

      <div className="flex items-center gap-4 border-b p-3">
        <div className="relative grid shrink-0 place-items-center">
          <Cercle pct={pct} taille={84} epaisseur={8} />
          <div className="absolute flex flex-col items-center">
            <span className="text-lg font-medium tabular-nums">{pct}%</span>
            <span className="text-[10px] tabular-nums text-muted-foreground">
              {etat.faits}/{etat.total}
            </span>
          </div>
        </div>
        <div className="grid flex-1 grid-cols-2 gap-y-2">
          {compteur(etat.ajoutes.length, "Ajoutés", "text-emerald-400")}
          {compteur(etat.deja.length, "Déjà suivis", "")}
          {compteur(etat.prives.length, "Privés", "text-amber-400")}
          {compteur(etat.erreurs.length, etat.erreurs.some((x) => !/existe pas/.test(x.erreur)) ? "Introuvables ou refusés" : "Introuvables", "text-red-400")}
        </div>
      </div>

      <div className="flex gap-1 border-b px-3 py-2">
        {(
          [
            ["tous", "Tous"],
            ["ajoutes", "Ajoutés"],
            ["non", "Non ajoutés"],
          ] as const
        ).map(([v, t]) => (
          <button
            key={v}
            type="button"
            onClick={() => setFiltre(v)}
            className={cn(
              "rounded-md border px-2 py-0.5 text-xs",
              filtre === v ? "border-foreground/30 bg-muted text-foreground" : "text-muted-foreground",
            )}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {lignes.map((n) => {
          const s = STATUTS[statut(n)]
          return (
            <div key={n} className="flex items-center gap-2 border-b px-3 py-1.5 text-sm" title={erreurs.get(n)}>
              <span className="min-w-0 flex-1 truncate">@{n}</span>
              <span className={cn("shrink-0 rounded-md px-2 py-0.5 text-[11px]", s.classe)}>{s.texte}</span>
            </div>
          )
        })}
        {!lignes.length && <p className="p-3 text-xs text-muted-foreground">Aucun compte ici.</p>}
      </div>

      <div className="flex gap-2 border-t p-3">
        {!etat.fini && (
          <Button size="sm" variant="outline" className="flex-1" onClick={() => pause(!etat.pause)}>
            {etat.pause ? <Play /> : <Pause />} {etat.pause ? "Reprendre" : "Pause"}
          </Button>
        )}
        <Button
          size="sm"
          variant="outline"
          className="flex-1"
          disabled={!refuses.length}
          onClick={() => {
            navigator.clipboard.writeText(refuses.join("\n"))
            toast.success(`${refuses.length} compte(s) copié(s)`)
          }}
        >
          <Copy /> Copier les refusés
        </Button>
      </div>
    </aside>
  )
}
