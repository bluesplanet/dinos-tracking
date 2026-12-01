// Vue globale : chiffres, vues par jour, abonnés au total, top publications, top comptes, croissances.
import { useCallback, useEffect, useState } from "react"
import { ImageOff } from "lucide-react"
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { FenetrePublication } from "@/components/FenetrePublication"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { useTempsReel } from "@/lib/tempsReel"
import { BASE_API } from "@/lib/auth"
import { compact, ilYa, jourCourt, nombre, pourcent, signe } from "@/lib/format"
import type { VueGlobale as Donnees } from "@/lib/types"
import { cn } from "@/lib/utils"
import { CaseChiffre, Segment } from "@/components/Systeme"

const PERIODES = [
  { jours: 7, texte: "7 j" },
  { jours: 30, texte: "30 j" },
  { jours: 90, texte: "3 mois" },
  { jours: 365, texte: "1 an" },
  { jours: 3650, texte: "Tout" },
]
const configVues = { vues: { label: "Vues", color: "#3b82f6" } } satisfies ChartConfig
const configAbonnes = { abonnes: { label: "Abonnés", color: "#10b981" } } satisfies ChartConfig
const configCroissance = { gain_pct: { label: "Abonnés", color: "#10b981" } } satisfies ChartConfig

export function VueGlobale({
  version,
  ouvrirCompte,
  voitLesAutres,
}: {
  version: number
  ouvrirCompte: (username: string) => void
  voitLesAutres: boolean // admin / TL / développeur : peut choisir « Mes comptes »
}) {
  const [jours, setJours] = useState(
    () => Number(localStorage.getItem("dinos-tracking-periode-defaut")) || Number(localStorage.getItem("dinos-tracking-periode")) || 30,
  )
  const [mesChoisi, setMes] = useState(() => localStorage.getItem("dinos-tracking-globale-mes") === "1")
  const mes = voitLesAutres && mesChoisi // simple utilisateur : ne voit que ses comptes, pas de choix
  const [d, setD] = useState<Donnees | null>(null)
  const [topPeriode, setTopPeriode] = useState<"jour" | "semaine">("semaine")
  const [pub, setPub] = useState<string | null>(null) // fenêtre d'une publication
  const fermerPub = useCallback(() => setPub(null), [])

  const garder = useDerniereReponse()
  useEffect(() => {
    setD(null)
    garder(api<Donnees>(`/vue/globale?jours=${jours}${mes ? "&mes=true" : ""}`)).then(setD).catch((e) => toast.error(e.message))
  }, [jours, mes, version, garder])
  // Temps réel : comptes ajoutés ou retirés -> chiffres rechargés (sans effacer l'écran)
  useTempsReel(["comptes"], () => {
    garder(api<Donnees>(`/vue/globale?jours=${jours}${mes ? "&mes=true" : ""}`)).then(setD).catch(() => {})
  }, 5000)

  function choisirMes(valeur: boolean) {
    setMes(valeur)
    localStorage.setItem("dinos-tracking-globale-mes", valeur ? "1" : "0")
  }

  function choisirPeriode(j: number) {
    setJours(j)
    localStorage.setItem("dinos-tracking-periode", String(j))
  }

  const tops = d?.top_comptes[topPeriode] ?? []

  // Clic sur une barre (top comptes, croissances) : ouvre le compte
  function clicBarre(e: unknown) {
    const ligne = e as { username?: string; payload?: { username?: string } }
    const username = ligne.payload?.username ?? ligne.username
    if (username) ouvrirCompte(username)
  }

  return (
    <div className="page w-full">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Vue globale</h2>
          <p className="description-page">Tous les comptes de tes serveurs, sur la période choisie.</p>
        </div>
        <div className="entete-page-actions">
          {voitLesAutres && (
            <Segment valeur={mes} options={[{ v: true, texte: "Mes comptes" }, { v: false, texte: "Tous" }] as { v: boolean; texte: string }[]} onChange={choisirMes} />
          )}
          <Segment valeur={jours} options={PERIODES.map((p) => ({ v: p.jours, texte: p.texte }))} onChange={choisirPeriode} />
        </div>
      </div>

      {/* Chiffres */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {!d ? (
          Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-24" />)
        ) : (
          <>
            {/* Vues des posts PUBLIÉS dans la période (≠ « vues gagnées » de Performances et du résumé Discord) */}
            <Kpi titre="Vues des posts publiés" valeur={compact(d.kpi.vues)} detail={pourcent(d.kpi.vues_evolution)} signeDetail={d.kpi.vues_evolution} />
            <Kpi titre="Abonnés" valeur={compact(d.kpi.abonnes)} detail={signe(d.kpi.gain)} signeDetail={d.kpi.gain} />
            <Kpi titre="Posts" valeur={nombre(d.kpi.posts)} detail={`${nombre(d.kpi.posts_par_jour)} / jour`} />
            <Kpi titre="Comptes" valeur={nombre(d.kpi.comptes)} detail={`${d.kpi.personnes} personne(s)`} />
            <Kpi titre="Urgents" valeur={nombre(d.kpi.urgents)} detail="à regarder" alerte={d.kpi.urgents > 0} />
          </>
        )}
      </div>

      {/* Courbes */}
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle className="text-sm">Vues par jour</CardTitle>
            <CardDescription>Vues des posts publiés chaque jour</CardDescription>
          </CardHeader>
          <CardContent>
            {!d ? (
              <Skeleton className="h-56" />
            ) : (
              <ChartContainer config={configVues} className="h-56 w-full">
                <AreaChart data={d.vues_par_jour} margin={{ left: 0, right: 8 }}>
                  <defs>
                    <linearGradient id="gVues" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="var(--color-vues)" stopOpacity={0.5} />
                      <stop offset="95%" stopColor="var(--color-vues)" stopOpacity={0.05} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="jour" tickLine={false} axisLine={false} tickMargin={8} tickFormatter={jourCourt} minTickGap={28} />
                  <YAxis tickLine={false} axisLine={false} width={48} tickFormatter={(v) => compact(v)} />
                  <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="line" labelFormatter={(j) => jourCourt(String(j))} />} />
                  <Area dataKey="vues" type="monotone" fill="url(#gVues)" stroke="var(--color-vues)" strokeWidth={2} />
                </AreaChart>
              </ChartContainer>
            )}
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-sm">Abonnés au total</CardTitle>
            <CardDescription>Tous les comptes additionnés</CardDescription>
          </CardHeader>
          <CardContent>
            {!d ? (
              <Skeleton className="h-56" />
            ) : (
              <ChartContainer config={configAbonnes} className="h-56 w-full">
                <AreaChart data={d.abonnes_par_jour} margin={{ left: 0, right: 8 }}>
                  <defs>
                    <linearGradient id="gAbonnes" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="var(--color-abonnes)" stopOpacity={0.5} />
                      <stop offset="95%" stopColor="var(--color-abonnes)" stopOpacity={0.05} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="jour" tickLine={false} axisLine={false} tickMargin={8} tickFormatter={jourCourt} minTickGap={28} />
                  <YAxis tickLine={false} axisLine={false} width={48} tickFormatter={(v) => compact(v)} domain={["auto", "auto"]} />
                  <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="line" labelFormatter={(j) => jourCourt(String(j))} />} />
                  <Area dataKey="abonnes" type="monotone" fill="url(#gAbonnes)" stroke="var(--color-abonnes)" strokeWidth={2} />
                </AreaChart>
              </ChartContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Top publications de la semaine */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Top publications de la semaine</CardTitle>
          <CardDescription>Les posts des 7 derniers jours qui font le plus de vues</CardDescription>
        </CardHeader>
        <CardContent>
          {!d ? (
            <Skeleton className="h-52" />
          ) : d.top_publications.length === 0 ? (
            <p className="text-sm text-muted-foreground">Aucun post cette semaine.</p>
          ) : (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6">
              {d.top_publications.map((p) => (
                <div key={p.pk} className="overflow-hidden rounded-xl border">
                  <button className="relative block aspect-[4/3] w-full bg-muted" onClick={() => setPub(p.pk)} aria-label="Voir le détail du post">
                    {p.miniature ? (
                      <img loading="lazy" src={`${BASE_API}/images/${encodeURIComponent(p.miniature)}`} alt="" className="size-full object-cover" />
                    ) : (
                      <div className="flex size-full items-center justify-center text-muted-foreground">
                        <ImageOff className="size-5" />
                      </div>
                    )}
                    <span className="absolute bottom-2 left-2 rounded-md bg-black/60 px-2 py-0.5 text-xs font-medium text-white">
                      {p.vues == null ? `${compact(p.likes)} likes` : `${compact(p.vues)} vues`}
                    </span>
                  </button>
                  <div className="flex items-center gap-2 p-2">
                    <button className="min-w-0 flex-1 truncate text-left text-xs hover:underline" onClick={() => ouvrirCompte(p.username)}>
                      @{p.username} <span className="text-muted-foreground">· {ilYa(p.publie_le)}</span>
                    </button>
                    <Button asChild variant="outline" size="sm" className="h-7 rounded-full px-3 text-xs">
                      <a href={p.lien} target="_blank" rel="noreferrer">Voir</a>
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Top comptes + croissances */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between">
            <div className="flex flex-col gap-1.5">
              <CardTitle className="text-sm">Top comptes</CardTitle>
              <CardDescription>{topPeriode === "jour" ? "Vues des posts publiés aujourd'hui" : "Vues des posts des 7 derniers jours"}</CardDescription>
            </div>
            <div className="flex rounded-lg bg-muted p-0.5">
              {(["jour", "semaine"] as const).map((p) => (
                <Button key={p} size="sm" variant={topPeriode === p ? "secondary" : "ghost"} className={cn("h-7 px-3 text-xs", topPeriode === p && "bg-background")} onClick={() => setTopPeriode(p)}>
                  {p === "jour" ? "Jour" : "Semaine"}
                </Button>
              ))}
            </div>
          </CardHeader>
          <CardContent>
            {!d ? (
              <Skeleton className="h-52" />
            ) : tops.length === 0 ? (
              <p className="py-10 text-center text-sm text-muted-foreground">{topPeriode === "jour" ? "Aucun post aujourd'hui pour l'instant." : "Aucun post cette semaine."}</p>
            ) : (
              <ChartContainer config={configVues} className="w-full" style={{ height: tops.length * 40 + 10 }}>
                <BarChart data={tops} layout="vertical" margin={{ left: 0, right: 56 }}>
                  <XAxis type="number" hide />
                  <YAxis
                    type="category"
                    dataKey="username"
                    tickLine={false}
                    axisLine={false}
                    width={120}
                    tickFormatter={(u: string) => (u.length > 16 ? `${u.slice(0, 15)}…` : u)}
                  />
                  <ChartTooltip cursor={false} content={<ChartTooltipContent hideIndicator />} />
                  <Bar dataKey="vues" fill="var(--color-vues)" radius={4} onClick={(e) => clicBarre(e)} className="cursor-pointer">
                    <LabelList dataKey="vues" position="right" className="fill-muted-foreground" fontSize={12} formatter={(v) => compact(Number(v))} />
                  </Bar>
                </BarChart>
              </ChartContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Croissances</CardTitle>
            <CardDescription>Évolution des abonnés sur la période</CardDescription>
          </CardHeader>
          <CardContent>
            {!d ? (
              <Skeleton className="h-52" />
            ) : d.croissances.length === 0 ? (
              <p className="py-10 text-center text-sm text-muted-foreground">Pas encore assez de relevés pour comparer.</p>
            ) : (
              <ChartContainer config={configCroissance} className="w-full" style={{ height: d.croissances.length * 34 + 10 }}>
                <BarChart data={d.croissances} layout="vertical" margin={{ left: 0, right: 56 }}>
                  <XAxis
                    type="number"
                    hide
                    domain={[(min: number) => Math.min(0, min) * 1.7 - 1, (max: number) => Math.max(0, max) * 1.25 + 1]}
                  />
                  <YAxis
                    type="category"
                    dataKey="username"
                    tickLine={false}
                    axisLine={false}
                    width={120}
                    tickFormatter={(u: string) => (u.length > 16 ? `${u.slice(0, 15)}…` : u)}
                  />
                  <ChartTooltip cursor={false} content={<ChartTooltipContent hideIndicator formatter={(v) => pourcent(Number(v))} />} />
                  <Bar dataKey="gain_pct" radius={4} onClick={(e) => clicBarre(e)} className="cursor-pointer">
                    {d.croissances.map((c) => (
                      <Cell key={c.username} fill={c.gain_pct >= 0 ? "#10b981" : "#ef4444"} />
                    ))}
                    <LabelList dataKey="gain_pct" content={(p) => <EtiquetteCroissance {...(p as EtiquetteProps)} />} />
                  </Bar>
                </BarChart>
              </ChartContainer>
            )}
          </CardContent>
        </Card>
      </div>
      <FenetrePublication pk={pub} fermer={fermerPub} />
    </div>
  )
}

type EtiquetteProps = { x?: number | string; y?: number | string; width?: number | string; height?: number | string; value?: unknown }

// Valeur au bout de la barre : à droite si ça monte, à gauche si ça baisse (sans toucher les noms)
function EtiquetteCroissance({ x = 0, y = 0, width = 0, height = 0, value }: EtiquetteProps) {
  const v = Number(value)
  const debut = Math.min(Number(x), Number(x) + Number(width))
  const fin = Math.max(Number(x), Number(x) + Number(width))
  return (
    <text
      x={v >= 0 ? fin + 6 : debut - 6}
      y={Number(y) + Number(height) / 2}
      dy={4}
      textAnchor={v >= 0 ? "start" : "end"}
      className="fill-muted-foreground"
      fontSize={12}
    >
      {pourcent(v)}
    </text>
  )
}

function Kpi({ titre, valeur, detail, signeDetail, alerte }: { titre: string; valeur: string; detail?: string; signeDetail?: number | null; alerte?: boolean }) {
  return (
    <CaseChiffre
      className={cn(alerte && "border-red-500/40")}
      titre={titre}
      valeur={<span className={cn(alerte && "text-red-400")}>{valeur}</span>}
      detail={
        detail && (
          <span className={cn(signeDetail != null && signeDetail > 0 && "text-emerald-500", signeDetail != null && signeDetail < 0 && "text-red-400")}>
            {detail}
          </span>
        )
      }
    />
  )
}
