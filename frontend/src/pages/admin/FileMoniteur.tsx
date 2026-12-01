// Moniteur > File : les relevés prévus des 24 prochaines heures (graphique heure par heure), puis trois listes :
// - File : les comptes qui attendent d'être relevés maintenant (et pourquoi) ;
// - Programmés : tournées automatiques et relevés programmés par l'API, à leur heure ;
// - Auto : les reels relevés tout seuls (pubs suivies, relances « décolle ») et l'heure du prochain relevé.
// Chaque ligne peut être retirée ; le nom du VA ouvre sa fiche.
import { useCallback, useEffect, useState } from "react"
import { X } from "lucide-react"
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { FenetrePersonne } from "@/components/FenetrePersonne"
import { Button } from "@/components/ui/button"
import { type ChartConfig, ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { heure, nombre } from "@/lib/format"
import { useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"

type DonneesFile = {
  file: { total: number; en_cours: number; prioritaires: number }
  heures: { heure: string; pubs: number; relances: number; api: number; tournee: number }[]
}
type VA = { id: number; nom: string } | null
type Listes = {
  file: { compte_id: number; username: string; raison: string; ajoute_le: string; en_cours: boolean; va: VA }[]
  file_autres: number
  programmes: {
    tournees: { quand: string; comptes: number }[]
    api: { id: number; quand: string; serveur: string; comptes: string[]; autres: number }[]
  }
  auto: {
    pubs: { id: number; username: string; prochain: string | null; prochain_type: string | null; legende: string; lien: string; va: VA }[]
    relances: { id: number; username: string; prochain: string; faites: number; total: number; alerte: string; type: string | null; lien: string | null; va: VA }[]
    autres: number
  }
}

const config = {
  tournee: { label: "Tournées automatiques", color: "#7F77DD" },
  api: { label: "Programmés (API)", color: "#BA7517" },
  pubs: { label: "Pubs suivies", color: "#378ADD" },
  relances: { label: "Relances « décolle »", color: "#1D9E75" },
} satisfies ChartConfig

const COLONNES = "grid grid-cols-[4rem_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)_2rem] items-center gap-x-3"

function Entete({ colonnes }: { colonnes: string[] }) {
  return (
    <div className={cn(COLONNES, "pb-1.5 text-xs text-muted-foreground")}>
      {colonnes.map((c, i) => (
        <span key={i}>{c}</span>
      ))}
      <span />
    </div>
  )
}

function NomVA({ va, ouvrir }: { va: VA; ouvrir: (id: number) => void }) {
  if (!va) return <span className="text-muted-foreground">–</span>
  return (
    <button onClick={() => ouvrir(va.id)} className="min-w-0 truncate text-left text-sky-400 hover:underline">
      {va.nom}
    </button>
  )
}

function Retirer({ titre, action }: { titre: string; action: () => void }) {
  return (
    <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-red-400" title={titre} aria-label={titre} onClick={action}>
      <X className="size-3.5" />
    </Button>
  )
}

export function FileMoniteur({ ouvrirCompte }: { ouvrirCompte: (username: string) => void }) {
  const [d, setD] = useState<DonneesFile | null>(null)
  const [l, setL] = useState<Listes | null>(null)
  const [onglet, setOnglet] = useState<"file" | "programmes" | "auto">("file")
  const [personne, setPersonne] = useState<number | null>(null)
  const fermerPersonne = useCallback(() => setPersonne(null), [])

  const charger = useCallback(() => {
    api<DonneesFile>("/moniteur/file").then(setD).catch(() => {})
    api<Listes>("/moniteur/listes").then(setL).catch(() => {})
  }, [])
  useEffect(() => {
    charger()
    const id = setInterval(() => document.visibilityState === "visible" && charger(), 60000)
    return () => clearInterval(id)
  }, [charger])
  useTempsReel(["releve", "pubs_suivies", "controle"], charger, 5000)

  async function retirer(chemin: string, message: string, methode: "DELETE" | "POST" = "DELETE") {
    try {
      await api(chemin, { methode })
      toast.success(message)
      charger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  if (!d || !l) return <Skeleton className="h-64" />
  const donnees = d.heures.map((h) => ({ ...h, nom: heure(h.heure) }))
  const nbProgrammes = l.programmes.tournees.length + l.programmes.api.length
  const nbAuto = l.auto.pubs.length + l.auto.relances.length
  const ONGLETS = [
    ["file", `File (${l.file.length})`],
    ["programmes", `Programmés (${nbProgrammes})`],
    ["auto", `Auto (${nbAuto})`],
  ] as const

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2 text-sm">
        <span className="rounded-md bg-muted px-2.5 py-1">
          <b>{nombre(d.file.total)}</b> compte(s) dans la file
        </span>
        <span className="rounded-md bg-muted px-2.5 py-1">
          <b>{d.file.en_cours}</b> en cours de relevé
        </span>
        <span className="rounded-md bg-muted px-2.5 py-1">
          <b>{d.file.prioritaires}</b> prioritaire(s)
        </span>
      </div>

      <div className="text-xs text-muted-foreground">Relevés prévus, heure par heure (les tournées comptent leurs comptes)</div>
      <ChartContainer config={config} className="h-52 w-full">
        <BarChart data={donnees} margin={{ left: 0, right: 4 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="nom" tickLine={false} axisLine={false} tickMargin={8} minTickGap={16} />
          <YAxis tickLine={false} axisLine={false} width={40} allowDecimals={false} />
          <ChartTooltip cursor={false} content={<ChartTooltipContent />} />
          <ChartLegend content={<ChartLegendContent />} />
          <Bar dataKey="tournee" stackId="a" fill="var(--color-tournee)" />
          <Bar dataKey="api" stackId="a" fill="var(--color-api)" />
          <Bar dataKey="relances" stackId="a" fill="var(--color-relances)" />
          <Bar dataKey="pubs" stackId="a" fill="var(--color-pubs)" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ChartContainer>

      <div className="flex gap-0.5 self-start rounded-md bg-muted p-0.5">
        {ONGLETS.map(([v, t]) => (
          <button
            key={v}
            onClick={() => setOnglet(v)}
            className={cn("rounded px-3 py-1 text-xs text-muted-foreground", onglet === v && "bg-background text-foreground shadow-sm")}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="text-sm">
        {onglet === "file" && (
          <>
            <p className="mb-2 text-xs text-muted-foreground">Comptes qui attendent d'être relevés maintenant, dans l'ordre où ils le seront.</p>
            {l.file.length === 0 ? (
              <p className="py-2 text-muted-foreground">La file est vide.</p>
            ) : (
              <>
                <Entete colonnes={["Ajouté", "Compte", "VA", "Pourquoi"]} />
                {l.file.map((x) => (
                  <div key={x.compte_id} className={cn(COLONNES, "border-t py-1.5")}>
                    <span className="tabular-nums text-muted-foreground">{heure(x.ajoute_le)}</span>
                    <button onClick={() => ouvrirCompte(x.username)} className="min-w-0 truncate text-left hover:underline">
                      @{x.username}
                    </button>
                    <NomVA va={x.va} ouvrir={setPersonne} />
                    <span className="truncate text-xs text-muted-foreground">{x.en_cours ? "en cours de relevé" : x.raison}</span>
                    <span className="flex justify-end">
                      {!x.en_cours && <Retirer titre="Retirer de la file" action={() => retirer(`/moniteur/file/${x.compte_id}`, "Retiré de la file")} />}
                    </span>
                  </div>
                ))}
              </>
            )}
            {l.file_autres > 0 && <p className="mt-1 text-xs text-muted-foreground">+ {l.file_autres} compte(s) d'autres serveurs</p>}
          </>
        )}

        {onglet === "programmes" && (
          <>
            <p className="mb-2 text-xs text-muted-foreground">Relevés prévus à une heure fixe : les tournées automatiques (Contrôle) et ceux programmés par l'API.</p>
            {nbProgrammes === 0 ? (
              <p className="py-2 text-muted-foreground">Rien de programmé dans les 24 h.</p>
            ) : (
              <>
                <Entete colonnes={["Heure", "Quoi", "Comptes", "Origine"]} />
                {l.programmes.tournees.map((t) => (
                  <div key={t.quand} className={cn(COLONNES, "border-t py-1.5")}>
                    <span className="tabular-nums">{heure(t.quand)}</span>
                    <span>Tournée automatique</span>
                    <span className="text-muted-foreground">{nombre(t.comptes)} comptes</span>
                    <span className="text-xs text-muted-foreground">Contrôle › Planning</span>
                    <span />
                  </div>
                ))}
                {l.programmes.api.map((a) => (
                  <div key={a.id} className={cn(COLONNES, "border-t py-1.5")}>
                    <span className="tabular-nums">{heure(a.quand)}</span>
                    <span className="min-w-0 truncate" title={a.comptes.map((c) => "@" + c).join(", ")}>
                      {a.comptes.slice(0, 3).map((c) => "@" + c).join(", ")}
                      {a.comptes.length > 3 && ` +${a.comptes.length - 3}`}
                    </span>
                    <span className="text-muted-foreground">{a.comptes.length + a.autres} compte(s)</span>
                    <span className="truncate text-xs text-muted-foreground">API · {a.serveur}</span>
                    <span className="flex justify-end">
                      <Retirer titre="Annuler ce relevé programmé" action={() => retirer(`/moniteur/programmes/${a.id}`, "Relevé programmé annulé")} />
                    </span>
                  </div>
                ))}
              </>
            )}
          </>
        )}

        {onglet === "auto" && (
          <>
            <p className="mb-2 text-xs text-muted-foreground">Reels relevés tout seuls : pubs suivies (1 h, 3 h, 24 h) et relances des pubs qui décollent.</p>
            {nbAuto === 0 ? (
              <p className="py-2 text-muted-foreground">Aucun reel en suivi automatique.</p>
            ) : (
              <>
                <Entete colonnes={["Prochain", "Reel", "VA", "Pourquoi"]} />
                {l.auto.pubs.map((p) => (
                  <div key={`p${p.id}`} className={cn(COLONNES, "border-t py-1.5")}>
                    <span className="tabular-nums">{p.prochain ? heure(p.prochain) : "–"}</span>
                    <a href={p.lien} target="_blank" rel="noreferrer" className="min-w-0 truncate hover:underline">
                      <span className="text-muted-foreground">@{p.username} · </span>
                      {p.legende || "Sans légende"}
                    </a>
                    <NomVA va={p.va} ouvrir={setPersonne} />
                    <span className="truncate text-xs text-muted-foreground">
                      pub suivie{p.prochain_type === "relance" ? " · relance" : p.prochain_type === "depart" ? " · départ" : ""}
                    </span>
                    <span className="flex justify-end">
                      <Retirer titre="Arrêter le suivi" action={() => retirer(`/pubs-suivies/${p.id}/arreter`, "Suivi arrêté", "POST")} />
                    </span>
                  </div>
                ))}
                {l.auto.relances.map((r) => (
                  <div key={`r${r.id}`} className={cn(COLONNES, "border-t py-1.5")}>
                    <span className="tabular-nums">{heure(r.prochain)}</span>
                    {r.lien ? (
                      <a href={r.lien} target="_blank" rel="noreferrer" className="min-w-0 truncate hover:underline">
                        <span className="text-muted-foreground">@{r.username} · </span>
                        {r.type ?? "pub"}
                      </a>
                    ) : (
                      <span className="truncate">@{r.username}</span>
                    )}
                    <NomVA va={r.va} ouvrir={setPersonne} />
                    <span className="truncate text-xs text-muted-foreground">
                      {r.alerte} · {r.faites} / {r.total}
                    </span>
                    <span className="flex justify-end">
                      <Retirer titre="Arrêter les relances" action={() => retirer(`/moniteur/relances/${r.id}`, "Relances arrêtées")} />
                    </span>
                  </div>
                ))}
              </>
            )}
            {l.auto.autres > 0 && <p className="mt-1 text-xs text-muted-foreground">+ {l.auto.autres} reel(s) d'autres serveurs</p>}
          </>
        )}
      </div>
      <FenetrePersonne personneId={personne} fermer={fermerPersonne} ouvrirCompte={(u) => { setPersonne(null); ouvrirCompte(u) }} />
    </div>
  )
}
