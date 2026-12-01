// Administration > Logs : tout ce qui se passe sur le site (erreurs, avertissements, événements).
import { useCallback, useEffect, useState } from "react"
import { ChevronRight, Search, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { Interrupteur } from "@/components/Interrupteur"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { dateHeure, fuseau, ilYa } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useTempsReel } from "@/lib/tempsReel"

type Niveau = "info" | "avertissement" | "erreur"
type Ligne = { id: number; niveau: Niveau; source: string; message: string; details: string | null; cree_le: string }
type Donnees = { lignes: Ligne[]; compteurs_24h: { niveau: Niveau; source: string; n: number }[] }

const NIVEAUX: { v: Niveau | null; texte: string; couleur: string }[] = [
  { v: null, texte: "Tout", couleur: "" },
  { v: "erreur", texte: "Erreurs", couleur: "text-red-400" },
  { v: "avertissement", texte: "Avertissements", couleur: "text-amber-300" },
  { v: "info", texte: "Infos", couleur: "text-sky-300" },
]
const SOURCES: Record<string, string> = {
  releve: "Relevés",
  tournee: "Tournées",
  connexion: "Connexions",
  proxy: "Proxys",
  alerte: "Alertes",
  serveur: "Serveur",
  api: "Site (API)",
  import: "Imports",
  discord: "Discord",
  "api-v1": "API REST (appels)",
  "cles-api": "API REST (clés)",
  menage: "Ménage de la base",
}
const PASTILLE: Record<Niveau, string> = {
  erreur: "bg-red-500/15 text-red-400",
  avertissement: "bg-amber-500/15 text-amber-300",
  info: "bg-sky-500/15 text-sky-300",
}

export function SectionLogs() {
  const [d, setD] = useState<Donnees | null>(null)
  const [niveau, setNiveau] = useState<Niveau | null>(null)
  const [source, setSource] = useState<string | null>(null)
  const [recherche, setRecherche] = useState("")
  const [direct, setDirect] = useState(true)
  const [ouverts, setOuverts] = useState<Set<number>>(new Set())

  const garder = useDerniereReponse()
  const charger = useCallback(() => {
    const q = new URLSearchParams()
    if (niveau) q.set("niveau", niveau)
    if (source) q.set("source", source)
    if (recherche.trim()) q.set("recherche", recherche.trim())
    garder(api<Donnees>(`/administration/logs?${q}`)).then(setD).catch((e) => toast.error(e.message))
  }, [niveau, source, recherche, garder])
  useEffect(() => {
    const t = setTimeout(charger, 250)
    return () => clearTimeout(t)
  }, [charger])
  // En direct : chaque nouvelle ligne arrive tout de suite (temps réel)
  useTempsReel(["logs"], () => {
    if (direct) charger()
  })

  const total24 = (n: Niveau) => (d?.compteurs_24h ?? []).filter((c) => c.niveau === n).reduce((t, c) => t + c.n, 0)
  const parSource = (s: string) => (d?.compteurs_24h ?? []).filter((c) => c.source === s).reduce((t, c) => t + c.n, 0)
  const basculer = (id: number) => {
    const s = new Set(ouverts)
    if (s.has(id)) s.delete(id)
    else s.add(id)
    setOuverts(s)
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="titre-page">Logs</h2>
        <span className="text-sm text-muted-foreground">
          24 h : <span className="text-red-400">{total24("erreur")} erreur(s)</span> ·{" "}
          <span className="text-amber-300">{total24("avertissement")} avertissement(s)</span> · {total24("info")} info(s)
        </span>
        <span className="flex-1" />
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <Interrupteur actif={direct} onChange={setDirect} label="En direct" /> En direct
        </label>
        <Button
          size="sm"
          variant="outline"
          onClick={async () => {
            if (!confirm("Vider tous les logs ?")) return
            try {
              await api("/administration/logs", { methode: "DELETE" })
              toast.success("Logs vidés")
              charger()
            } catch (e) {
              toast.error((e as Error).message)
            }
          }}
        >
          <Trash2 /> Vider
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1">
          {NIVEAUX.map((n) => (
            <Button key={n.texte} size="sm" variant={niveau === n.v ? "secondary" : "ghost"} className={cn("h-7", n.couleur)} onClick={() => setNiveau(n.v)}>
              {n.texte}
            </Button>
          ))}
        </div>
        <span className="h-5 w-px bg-border" />
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant={source === null ? "secondary" : "ghost"} className="h-7" onClick={() => setSource(null)}>
            Toutes les sources
          </Button>
          {Object.entries(SOURCES).map(([v, t]) => (
            <Button key={v} size="sm" variant={source === v ? "secondary" : "ghost"} className="h-7 gap-1.5" onClick={() => setSource(v)}>
              {t} <span className="text-xs text-muted-foreground">{parSource(v) || ""}</span>
            </Button>
          ))}
        </div>
        <span className="flex-1" />
        <div className="relative">
          <Search className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Chercher (compte, erreur…)" className="h-8 w-64 pl-8" />
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden panneau">
        <div className="grid grid-cols-[150px_110px_120px_minmax(0,1fr)] gap-3 border-b px-4 py-2 text-xs text-muted-foreground">
          <span>Quand</span>
          <span>Niveau</span>
          <span>Source</span>
          <span>Message</span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto font-mono text-[13px]">
          {d === null && <p className="px-4 py-6 font-sans text-sm text-muted-foreground">Chargement…</p>}
          {d?.lignes.length === 0 && <p className="px-4 py-6 font-sans text-sm text-muted-foreground">Rien à afficher.</p>}
          {d?.lignes.map((l) => (
            <div key={l.id} className="border-b last:border-b-0">
              <button
                onClick={() => l.details && basculer(l.id)}
                className={cn("grid w-full grid-cols-[150px_110px_120px_minmax(0,1fr)] items-start gap-3 px-4 py-1.5 text-left", l.details && "hover:bg-muted/40")}
              >
                <span className="text-muted-foreground" title={dateHeure(l.cree_le)}>
                  {new Date(l.cree_le).toLocaleString("fr-FR", { timeZone: fuseau(), day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                </span>
                <span>
                  <span className={cn("rounded px-1.5 py-0.5 font-sans text-[11px]", PASTILLE[l.niveau])}>{l.niveau}</span>
                </span>
                <span className="font-sans text-xs text-muted-foreground">{SOURCES[l.source] ?? l.source}</span>
                <span className="flex min-w-0 items-start gap-1">
                  {l.details && <ChevronRight className={cn("mt-0.5 size-3.5 shrink-0 transition-transform", ouverts.has(l.id) && "rotate-90")} />}
                  <span className={cn("break-words", l.niveau === "erreur" && "text-red-300")}>{l.message}</span>
                </span>
              </button>
              {l.details && ouverts.has(l.id) && (
                <pre className="mx-4 mb-2 max-h-72 overflow-auto rounded-md bg-muted/50 p-3 text-xs whitespace-pre-wrap text-muted-foreground">{l.details}</pre>
              )}
            </div>
          ))}
        </div>
        <div className="border-t px-4 py-2 text-xs text-muted-foreground">
          Les 500 dernières lignes · gardées 30 jours · {d?.lignes[0] ? `dernière ${ilYa(d.lignes[0].cree_le)}` : ""}
        </div>
      </div>
    </div>
  )
}
