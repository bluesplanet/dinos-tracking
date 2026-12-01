// Onglet Performances (admins et développeurs), à côté du Moniteur.
// Top : VA, équipes, comptes, serveurs (selon les serveurs choisis en haut), comparés à la période d'avant.
// Analyse : des questions utiles, chacune avec sa réponse ; les relevés faits plusieurs fois par jour
// donnent les premières heures d'un reel et ce qui se passe heure par heure.
import { useCallback, useEffect, useState } from "react"
import { Bar, BarChart, Cell, LabelList, Pie, PieChart, PolarAngleAxis, RadialBar, RadialBarChart, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { type ChartConfig, ChartContainer, ChartTooltip } from "@/components/ui/chart"

import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { compact, heure, nombre, signe } from "@/lib/format"
import { useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"
import { Segment } from "@/components/Systeme"

const VERT = "#1D9E75"
const BLEU = "#378ADD"
const ORANGE = "#BA7517"
const ROUGE = "#E24B4A"

type Mesures = { vues: number; abonnes: number; croissance: number | null; engagement: number | null }
type Ligne = { nom: string; detail: string | null; comptes: number; actuel: Mesures; avant: Mesures }
type DonneesTop = { jours: number; du: string; au: string; va: Ligne[]; equipes: Ligne[]; comptes: Ligne[]; serveurs: Ligne[] }

type DonneesAnalyse = {
  jours: number
  posts: number
  comptes: number
  releves_par_jour: number | null
  regularite: { barres: { palier: string; croissance: number | null; comptes: number }[] }
  demarrage: { courbe: { jour: number; part: number | null }[]; reels: number; faibles_restent: number | null }
  premieres_heures: { courbe: { heure: number; part: number | null }[]; reels: number; vues_premiere_heure: number | null }
  heures_vues: { vues: number[]; abonnes: number[]; assez: boolean }
  portee: { username: string; portee: number; reels: number }[]
  formats: { barres: { type: string; ratio: number; comptes: number }[]; meilleur: Record<string, number> }
  hors_norme: {
    n: number
    total: number
    part_reels?: number
    part_reels_autres?: number | null
    tranche?: string
    legende?: number
    legende_autres?: number | null
    hashtags?: number
    hashtags_autres?: number | null
    liste?: { username: string; type: string; ratio: number; lien: string; publie_le: string }[]
  }
  heures: { cle: number; ratio: number | null; posts: number }[]
  jours_semaine: { cle: number; ratio: number | null; posts: number }[]
  aujourdhui: {
    releves: number
    vues: number
    abonnes: number
    courbe: { heure: string; vues: number }[]
    comptes: { username: string; vues: number; abonnes: number }[]
  }
}

type Critere = "vues" | "abonnes" | "croissance" | "engagement"
const CRITERES: { v: Critere; texte: string }[] = [
  { v: "vues", texte: "Vues gagnées" },
  { v: "abonnes", texte: "Abonnés gagnés" },
  { v: "croissance", texte: "Croissance %" },
  { v: "engagement", texte: "Engagement" },
]
const NOMS_FORMATS: Record<string, string> = { reel: "Reels", carrousel: "Carrousels", photo: "Photos" }
const JOURS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
const JOURS_LONGS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
const virgule = (v: number) => String(v).replace(".", ",")

function Puces<T extends string | number>({ choix, valeur, onChange }: { choix: { v: T; texte: string }[]; valeur: T; onChange: (v: T) => void }) {
  return (
    <Segment valeur={valeur} options={choix} onChange={onChange} />
  )
}

export function Performances() {
  const [onglet, setOnglet] = useState<"top" | "analyse">(() => (localStorage.getItem("dinos-tracking-perf-onglet") === "analyse" ? "analyse" : "top"))
  function choisir(o: "top" | "analyse") {
    setOnglet(o)
    localStorage.setItem("dinos-tracking-perf-onglet", o)
  }
  return (
    <div className="page min-h-0 flex-1">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Performances</h2>
          <p className="description-page">Qui fait le plus de vues, et ce qui fait grandir les comptes (serveurs choisis en haut à droite).</p>
        </div>
        <div className="entete-page-actions">
          <Segment valeur={onglet} options={[{ v: "top", texte: "Top" }, { v: "analyse", texte: "Analyse" }] as { v: "top" | "analyse"; texte: string }[]} onChange={choisir} />
        </div>
      </div>
      {onglet === "top" ? <Top /> : <Analyse />}
    </div>
  )
}

// --- Top ------------------------------------------------------------------------
function Top() {
  const [jours, setJours] = useState(() => Number(localStorage.getItem("dinos-tracking-perf-jours")) || 30)
  const [critere, setCritere] = useState<Critere>(() => (localStorage.getItem("dinos-tracking-perf-critere") as Critere) || "vues")
  const [d, setD] = useState<DonneesTop | null>(null)
  const garder = useDerniereReponse()
  const charger = useCallback(() => {
    garder(api<DonneesTop>(`/performances/top?jours=${jours}`))
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [jours, garder])
  useEffect(charger, [charger])
  useTempsReel(["releve"], charger, 60000) // le serveur garde le Top 3 min

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <Puces
          choix={[{ v: 1, texte: "Aujourd'hui" }, { v: 7, texte: "7 j" }, { v: 30, texte: "30 j" }, { v: 90, texte: "90 j" }]}
          valeur={jours}
          onChange={(v) => {
            setJours(v)
            localStorage.setItem("dinos-tracking-perf-jours", String(v))
          }}
        />
        <span className="text-xs text-muted-foreground">Classé par</span>
        <Puces
          choix={CRITERES}
          valeur={critere}
          onChange={(v) => {
            setCritere(v)
            localStorage.setItem("dinos-tracking-perf-critere", v)
          }}
        />
      </div>
      {!d ? (
        <Skeleton className="h-96" />
      ) : (
        <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-2 lg:grid-rows-2">
          <Classement titre="VA" lignes={d.va} critere={critere} />
          <Classement titre="Équipes" lignes={d.equipes} critere={critere} />
          <Classement titre="Comptes" lignes={d.comptes} critere={critere} />
          <Classement titre="Serveurs" lignes={d.serveurs} critere={critere} />
        </div>
      )}
      <p className="text-xs text-muted-foreground">
        Rond : la part de chacun (même couleur que sa barre) · barre pâle : la période d'avant · survol : le détail.
      </p>
    </div>
  )
}

function valeurTexte(m: Mesures, c: Critere) {
  if (c === "vues") return compact(m.vues)
  if (c === "abonnes") return signe(m.abonnes)
  const v = m[c]
  return v == null ? "–" : `${virgule(v)} %`
}

function evolution(l: Ligne, c: Critere): { texte: string; bon: boolean } | null {
  const a = l.actuel[c]
  const b = l.avant[c]
  if (a == null || b == null) return null
  if (c === "croissance" || c === "engagement") {
    const diff = Math.round((a - b) * 10) / 10
    return { texte: `${diff > 0 ? "+" : ""}${virgule(diff)} pt`, bon: diff >= 0 }
  }
  if (!b) return null
  const p = Math.round(((a - b) / Math.abs(b)) * 100)
  return { texte: `${p > 0 ? "+" : ""}${p} %`, bon: p >= 0 }
}

// Une couleur par rang (le rond et les barres d'une carte ont les mêmes), gris pour « Autres »
const PALETTE = ["#378ADD", "#1D9E75", "#BA7517", "#D4537E", "#7F77DD", "#D85A30", "#639922", "#0F6E56"]
const GRIS_AUTRES = "#888780"
const configTop = { actuel: { label: "Période", color: "#378ADD" }, avant: { label: "Période d'avant", color: "#888780" } } satisfies ChartConfig
const PREMIERS = 8
const ROND = 6 // parts du rond : les 6 premiers, puis « Autres »

/** Rond (Recharts) : part de chacun dans le total (vues, abonnés), ou anneaux (croissance, engagement en %). */
function Rond({ lignes, critere }: { lignes: Ligne[]; critere: Critere }) {
  const additif = critere === "vues" || critere === "abonnes"
  const valeurs = lignes.map((l) => Math.max(0, l.actuel[critere] ?? 0))
  const total = valeurs.reduce((a, b) => a + b, 0)
  if (additif) {
    const parts = valeurs.slice(0, ROND).map((v, i) => ({ nom: lignes[i].nom, valeur: v, couleur: PALETTE[i] }))
    const reste = valeurs.slice(ROND).reduce((a, b) => a + b, 0)
    if (reste > 0) parts.push({ nom: "Autres", valeur: reste, couleur: GRIS_AUTRES })
    return (
      <div className="relative size-48 shrink-0">
        <ChartContainer config={configTop} className="size-full">
          <PieChart>
            <ChartTooltip
              content={({ active, payload }) => {
                const p = active && (payload?.[0]?.payload as (typeof parts)[number] | undefined)
                if (!p) return null
                return (
                  <div className="rounded-md border bg-popover px-2 py-1 text-xs shadow-md">
                    <b>{p.nom}</b> · {total ? Math.round((p.valeur / total) * 100) : 0} %
                  </div>
                )
              }}
            />
            <Pie data={parts} dataKey="valeur" nameKey="nom" innerRadius="62%" outerRadius="100%" paddingAngle={1} stroke="none" isAnimationActive={false}>
              {parts.map((p) => (
                <Cell key={p.nom} fill={p.couleur} />
              ))}
            </Pie>
          </PieChart>
        </ChartContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-lg font-semibold tabular-nums">{critere === "vues" ? compact(total) : signe(total)}</span>
          <span className="text-[11px] text-muted-foreground">{critere === "vues" ? "vues au total" : "abonnés au total"}</span>
        </div>
      </div>
    )
  }
  const max = Math.max(1, ...valeurs.slice(0, 5))
  const anneaux = Array.from({ length: 5 }, (_, i) =>
    i < valeurs.length
      ? { nom: lignes[i].nom, valeur: valeurs[i], part: (valeurs[i] / max) * 100, fill: PALETTE[i] }
      : { nom: "", valeur: 0, part: 0, fill: "transparent" },
  ).reverse()
  return (
    <div className="relative size-48 shrink-0">
      <ChartContainer config={configTop} className="size-full">
        <RadialBarChart data={anneaux} innerRadius="30%" outerRadius="100%" startAngle={90} endAngle={-270} barSize={9}>
          <PolarAngleAxis type="number" domain={[0, 100]} tick={false} />
          <ChartTooltip
            content={({ active, payload }) => {
              const p = active && (payload?.[0]?.payload as (typeof anneaux)[number] | undefined)
              if (!p || !p.nom) return null
              return (
                <div className="rounded-md border bg-popover px-2 py-1 text-xs shadow-md">
                  <b>{p.nom}</b> · {virgule(p.valeur)} %
                </div>
              )
            }}
          />
          <RadialBar dataKey="part" background={{ fill: "var(--muted)" }} cornerRadius={5} isAnimationActive={false} />
        </RadialBarChart>
      </ChartContainer>
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-[11px] text-muted-foreground">top 5</div>
    </div>
  )
}

/** Une carte du Top : le rond à gauche, le classement en barres à droite (mêmes couleurs par rang). */
function Classement({ titre, lignes, critere }: { titre: string; lignes: Ligne[]; critere: Critere }) {
  const [tout, setTout] = useState(false)
  const tries = [...lignes].sort((a, b) => (b.actuel[critere] ?? -Infinity) - (a.actuel[critere] ?? -Infinity))
  const visibles = tout ? tries : tries.slice(0, PREMIERS)
  const data = visibles.map((l, i) => ({
    rang: i + 1,
    nom: l.nom,
    detail: l.detail,
    actuel: l.actuel[critere] ?? 0,
    avant: l.avant[critere] ?? 0,
    texte: valeurTexte(l.actuel, critere),
    evolution: evolution(l, critere),
    avantTexte: valeurTexte(l.avant, critere),
    couleur: PALETTE[i] ?? GRIS_AUTRES,
  }))
  // Toujours 8 lignes de même hauteur : les barres commencent au même endroit dans chaque carte
  const vides = Array.from({ length: Math.max(0, PREMIERS - data.length) }, (_, k) => ({
    rang: 0,
    nom: "​".repeat(k + 1),
    detail: undefined as string | undefined,
    actuel: null as unknown as number,
    avant: null as unknown as number,
    texte: "",
    evolution: null as ReturnType<typeof evolution>,
    avantTexte: "",
    couleur: "transparent",
  }))
  const lignesGraphe = [...data, ...vides]
  return (
    <section className="flex min-h-0 flex-col panneau p-4">
      <div className="mb-3 flex items-baseline gap-2">
        <h3 className="text-sm font-medium">{titre}</h3>
        <span className="text-xs text-muted-foreground">{lignes.length}</span>
        {tries.length > PREMIERS && (
          <button className="ml-auto text-xs text-sky-400 hover:underline" onClick={() => setTout(!tout)}>
            {tout ? "Les 8 premiers" : `Voir les ${tries.length}`}
          </button>
        )}
      </div>
      {tries.length === 0 ? (
        <p className="m-auto text-xs text-muted-foreground">Rien pour l'instant</p>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[14rem_minmax(0,1fr)] items-center gap-4">
          <div className="flex items-center justify-center">
            <Rond lignes={tries} critere={critere} />
          </div>
          <div className={cn("flex min-h-0 flex-col justify-center self-stretch", tout && "justify-start overflow-y-auto")}>
            <ChartContainer config={configTop} className="w-full shrink-0" style={{ height: lignesGraphe.length * 30 + 8 }}>
              <BarChart data={lignesGraphe} layout="vertical" margin={{ left: 0, right: 96, top: 0, bottom: 0 }} barGap={-12}>
                <XAxis type="number" hide domain={[(v: number) => Math.min(0, v), "dataMax"]} />
                <YAxis
                  type="category"
                  dataKey="nom"
                  tickLine={false}
                  axisLine={false}
                  width={104}
                  interval={0}
                  tick={({ x, y, payload, index }) => (
                    <text x={Number(x) - 4} y={Number(y)} dy={4} textAnchor="end" fontSize={11} className="fill-foreground">
                      {index < data.length && <tspan className="fill-muted-foreground">{index + 1}. </tspan>}
                      {String(payload.value).length > 13 ? `${String(payload.value).slice(0, 12)}…` : payload.value}
                    </text>
                  )}
                />
                <ChartTooltip
                  cursor={false}
                  content={({ active, payload }) => {
                    const p = active && (payload?.[0]?.payload as (typeof data)[number] | undefined)
                    if (!p || !p.rang) return null
                    return (
                      <div className="rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-md">
                        <div className="font-medium">
                          {p.rang}. {p.nom}
                          {p.detail && <span className="ml-1 font-normal text-muted-foreground">{p.detail}</span>}
                        </div>
                        <div>
                          {p.texte}{" "}
                          {p.evolution && <span className={p.evolution.bon ? "text-emerald-400" : "text-red-400"}>{p.evolution.texte}</span>}
                        </div>
                        <div className="text-muted-foreground">avant : {p.avantTexte}</div>
                      </div>
                    )
                  }}
                />
                <Bar dataKey="avant" barSize={12} radius={4} fill="var(--color-avant)" fillOpacity={0.25} isAnimationActive={false} />
                <Bar dataKey="actuel" barSize={12} radius={4} isAnimationActive={false}>
                  {lignesGraphe.map((p, i) => (
                    <Cell key={i} fill={p.couleur} />
                  ))}
                  <LabelList
                    dataKey="texte"
                    position="right"
                    content={({ x, y, width, height, value, index }) => {
                      const e = data[Number(index)]?.evolution
                      return (
                        <text x={Number(x) + Math.max(0, Number(width)) + 6} y={Number(y) + Number(height) / 2} dy={4} fontSize={11}>
                          <tspan className="fill-foreground font-medium">{value}</tspan>
                          {e && (
                            <tspan dx={4} fontSize={10} className={e.bon ? "fill-emerald-400" : "fill-red-400"}>
                              {e.texte}
                            </tspan>
                          )}
                        </text>
                      )
                    }}
                  />
                </Bar>
              </BarChart>
            </ChartContainer>
          </div>
        </div>
      )}
    </section>
  )
}

// --- Analyse --------------------------------------------------------------------------
const VIDE = "Pas encore assez de données : la réponse viendra avec les prochains relevés."

/** Carte : petit titre, chiffre clé en gros, phrase courte, puis le graphique en pleine largeur. */
function Carte({ titre, chiffre, couleur, phrase, droite, pied, children, className }: {
  titre: string
  chiffre: string | null
  couleur?: string
  phrase?: string | null
  droite?: React.ReactNode
  pied?: React.ReactNode
  children?: React.ReactNode
  className?: string
}) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-3 panneau p-4", className)}>
      <div className="flex min-h-7 items-center gap-2">
        <h3 className="flex-1 text-sm text-muted-foreground">{titre}</h3>
        {droite}
      </div>
      {chiffre == null ? (
        <p className="text-sm text-muted-foreground">{VIDE}</p>
      ) : (
        <>
          <div>
            <div className={cn("text-3xl leading-none font-semibold tabular-nums", couleur)}>{chiffre}</div>
            {phrase && <p className="mt-1.5 text-sm text-muted-foreground">{phrase}</p>}
          </div>
          {children && <div className="mt-auto">{children}</div>}
          {pied && <p className="text-xs text-muted-foreground">{pied}</p>}
        </>
      )}
    </section>
  )
}

function Groupe({ titre, colonnes, children }: { titre: string; colonnes: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-3 text-sm font-medium text-muted-foreground">
        {titre}
        <div className="h-px flex-1 bg-border" />
      </div>
      <div className={cn("grid gap-3", colonnes)}>{children}</div>
    </div>
  )
}

/** Colonnes qui prennent toute la largeur ; les colonnes « fortes » sont pleines, les autres pâles. */
function Colonnes({ valeurs, etiquettes, couleur = BLEU, fortes = [], hauteur = 80, unite = "", valeursVisibles = false, pas = 1 }: {
  valeurs: (number | null)[]
  etiquettes: string[]
  couleur?: string
  fortes?: number[]
  hauteur?: number
  unite?: string
  valeursVisibles?: boolean
  pas?: number
}) {
  const max = Math.max(0.0001, ...valeurs.map((v) => v ?? 0))
  const place = hauteur - (valeursVisibles ? 16 : 0)
  return (
    <div>
      <div className="flex items-end gap-[3px]" style={{ height: hauteur }}>
        {valeurs.map((v, i) => (
          <div key={i} className="flex h-full min-w-0 flex-1 flex-col justify-end" title={`${etiquettes[i]} : ${v == null ? "–" : virgule(v) + unite}`}>
            {valeursVisibles && v != null && <span className="mb-0.5 text-center text-[11px] tabular-nums text-muted-foreground">{virgule(v)}{unite}</span>}
            <div className="rounded-t-sm" style={{ height: v && v > 0 ? Math.max(2, (v / max) * place) : 0, background: couleur, opacity: fortes.includes(i) ? 1 : 0.4 }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-[3px] text-[11px] text-muted-foreground">
        {etiquettes.map((t, i) => (
          <span key={i} className="min-w-0 flex-1 text-center whitespace-nowrap">
            {i % pas === 0 ? t : ""}
          </span>
        ))}
      </div>
    </div>
  )
}

/** Écart en % au-dessus (vert) ou en dessous (rouge) de l'habitude du compte. */
function Ecarts({ valeurs, etiquettes }: { valeurs: (number | null)[]; etiquettes: string[] }) {
  const max = Math.max(10, ...valeurs.map((v) => Math.abs(v ?? 0)))
  const H = 44
  const h = (v: number) => Math.max(2, (Math.abs(v) / max) * (H - 16))
  return (
    <div>
      <div className="flex gap-1">
        {valeurs.map((v, i) => (
          <div key={i} className="flex min-w-0 flex-1 flex-col" title={`${etiquettes[i]} : ${v == null ? "pas assez de publications" : `${v > 0 ? "+" : ""}${v} %`}`}>
            <div className="flex flex-col justify-end" style={{ height: H }}>
              {v != null && v >= 0 && (
                <>
                  <span className="text-center text-[11px] tabular-nums text-muted-foreground">{v > 0 ? `+${v}` : "0"}</span>
                  {v > 0 && <div className="rounded-t-sm" style={{ height: h(v), background: VERT }} />}
                </>
              )}
            </div>
            <div className="h-px bg-foreground/25" />
            <div className="flex flex-col" style={{ height: H }}>
              {v != null && v < 0 && (
                <>
                  <div className="rounded-b-sm" style={{ height: h(v), background: ROUGE, opacity: 0.8 }} />
                  <span className="text-center text-[11px] tabular-nums text-muted-foreground">{v}</span>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-1 text-[11px] text-muted-foreground">
        {etiquettes.map((t, i) => (
          <span key={i} className="min-w-0 flex-1 text-center">{t}</span>
        ))}
      </div>
    </div>
  )
}

/** Courbe cumulée de la journée (vues gagnées depuis minuit), en pleine largeur. */
function Journee({ courbe }: { courbe: { heure: string; vues: number }[] }) {
  if (courbe.length < 2) return <div className="h-24" />
  const debut = new Date(courbe[0].heure).getTime()
  const fin = Math.max(Date.now(), new Date(courbe[courbe.length - 1].heure).getTime())
  const max = Math.max(1, ...courbe.map((c) => c.vues))
  const x = (t: string) => ((new Date(t).getTime() - debut) / Math.max(1, fin - debut)) * 300
  const y = (v: number) => 98 - (v / max) * 94
  const d = courbe.map((c) => `${x(c.heure)},${y(c.vues)}`).join(" ")
  const dernier = courbe[courbe.length - 1].heure
  return (
    <div className="min-w-0">
      <svg viewBox="0 0 300 100" preserveAspectRatio="none" className="h-24 w-full" role="img">
        <polygon points={`${x(courbe[0].heure)},100 ${d} ${x(dernier)},100`} fill={VERT} opacity={0.14} />
        <polyline points={d} fill="none" stroke={VERT} strokeWidth={2} vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="mt-1 flex justify-between text-[11px] text-muted-foreground">
        <span>{heure(courbe[0].heure)}</span>
        <span>dernier relevé {heure(dernier)}</span>
      </div>
    </div>
  )
}

function Analyse() {
  const [jours, setJours] = useState(() => Number(localStorage.getItem("dinos-tracking-perf-jours-analyse")) || 90)
  const [d, setD] = useState<DonneesAnalyse | null>(null)
  const [heuresAbonnes, setHeuresAbonnes] = useState(false)
  const [parJour, setParJour] = useState(false)
  const [voirHors, setVoirHors] = useState(false)
  const [toutePortee, setToutePortee] = useState(false)
  const garder = useDerniereReponse()
  const charger = useCallback(() => {
    garder(api<DonneesAnalyse>(`/performances/analyse?jours=${jours}`))
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [jours, garder])
  useEffect(charger, [charger])
  useTempsReel(["releve"], charger, 120000) // le serveur garde l'Analyse 2 min

  const entete = (
    <div className="flex flex-wrap items-center gap-3">
      <Puces
        choix={[{ v: 30, texte: "30 j" }, { v: 90, texte: "90 j" }, { v: 365, texte: "1 an" }]}
        valeur={jours}
        onChange={(v) => {
          setJours(v)
          localStorage.setItem("dinos-tracking-perf-jours-analyse", String(v))
        }}
      />
      {d && (
        <span className="text-xs text-muted-foreground">
          {nombre(d.posts)} publications · {d.comptes} comptes
          {d.releves_par_jour != null && ` · ${virgule(d.releves_par_jour)} relevés par compte et par jour`}
        </span>
      )}
    </div>
  )
  if (!d) return <div className="flex flex-col gap-3">{entete}<Skeleton className="h-96" /></div>

  // Aujourd'hui
  const a = d.aujourdhui

  // Premières heures d'un reel
  const ph = d.premieres_heures
  const part = (h: number) => ph.courbe.find((c) => c.heure === h)?.part
  const okHeures = ph.reels >= 3 && part(24) != null
  const iH24 = ph.courbe.findIndex((c) => c.heure === 24)

  // J1-J7
  const dm = d.demarrage
  const j = (n: number) => dm.courbe.find((c) => c.jour === n)?.part
  const okDemarrage = dm.reels >= 3 && j(1) != null

  // À quelle heure ça monte : les 3 heures d'affilée qui pèsent le plus
  const tab = heuresAbonnes ? d.heures_vues.abonnes : d.heures_vues.vues
  let meilleure = 0
  let somme3 = 0
  for (let h = 0; h < 24; h++) {
    const s = tab[h] + tab[(h + 1) % 24] + tab[(h + 2) % 24]
    if (s > somme3) {
      somme3 = s
      meilleure = h
    }
  }
  const okMontee = d.heures_vues.assez && somme3 > 0

  // Quand poster : écart à la moyenne des publications du compte
  const serie = parJour ? d.jours_semaine : d.heures
  const moyenne = (() => {
    const tot = serie.reduce((s, x) => s + (x.ratio ?? 0) * x.posts, 0)
    const n = serie.reduce((s, x) => s + (x.ratio != null ? x.posts : 0), 0)
    return n ? tot / n : null
  })()
  const relatif = serie.map((x) => (x.ratio != null && moyenne && x.posts >= 3 ? Math.round((x.ratio / moyenne - 1) * 100) : null))
  const iBest = relatif.reduce<number>((b, v, i) => (v != null && (relatif[b] == null || v > (relatif[b] as number)) ? i : b), 0)
  const best = relatif[iBest]
  const etiquettesSerie = parJour ? JOURS : serie.map((x) => `${x.cle} h`)

  // Format
  const fm = d.formats.barres
  const meilleurFormat = [...fm].sort((x, y) => y.ratio - x.ratio)[0]
  const maxFormat = Math.max(1.5, ...fm.map((f) => f.ratio))

  // Régularité : le palier qui grandit le plus
  const reg = d.regularite.barres
  const regOk = reg.filter((b) => b.croissance != null && b.comptes > 0)
  const regBest = regOk.length >= 2 ? regOk.reduce((m, b) => ((b.croissance ?? -Infinity) > (m.croissance ?? -Infinity) ? b : m)) : null
  const iRegBest = regBest ? reg.indexOf(regBest) : -1

  // Portée
  const po = d.portee
  const au30 = po.filter((p) => p.portee >= 30).length
  const maxPortee = Math.max(100, ...po.map((p) => p.portee))

  const hn = d.hors_norme

  return (
    <div className="flex flex-col gap-5">
      {entete}

      <Groupe titre="Aujourd'hui" colonnes="grid-cols-1">
        {a.releves ? (
          <section className="grid items-center gap-5 panneau p-4 md:grid-cols-[10rem_minmax(0,1fr)] xl:grid-cols-[10rem_minmax(0,1fr)_16rem]">
            <div className="flex gap-6 md:flex-col md:gap-3">
              <div>
                <div className="text-3xl leading-none font-semibold tabular-nums">{compact(a.vues)}</div>
                <div className="mt-1 text-xs text-muted-foreground">vues depuis minuit</div>
              </div>
              <div>
                <div className={cn("text-xl leading-none font-semibold tabular-nums", a.abonnes >= 0 ? "text-emerald-400" : "text-red-400")}>{signe(a.abonnes)}</div>
                <div className="mt-1 text-xs text-muted-foreground">abonnés · {nombre(a.releves)} relevés</div>
              </div>
            </div>
            <Journee courbe={a.courbe} />
            {a.comptes.length > 0 && (
              <div className="flex flex-col text-sm md:col-span-2 xl:col-span-1">
                {a.comptes.slice(0, 5).map((c) => (
                  <div key={c.username} className="flex justify-between gap-2 border-t py-1 first:border-t-0">
                    <span className="truncate">@{c.username}</span>
                    <span className="tabular-nums text-muted-foreground">
                      {compact(c.vues)} · <span className={c.abonnes >= 0 ? "text-emerald-400" : "text-red-400"}>{signe(c.abonnes)}</span>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        ) : (
          <p className="panneau p-4 text-sm text-muted-foreground">Pas encore de relevé aujourd'hui.</p>
        )}
      </Groupe>

      <Groupe titre="La vie d'un reel" colonnes="lg:grid-cols-2">
        <Carte
          titre="Les premières heures"
          chiffre={okHeures ? `${part(24)} %` : null}
          phrase={`des vues de 48 h sont faites en 24 h. ${part(3) ?? "–"} % dès 3 h.`}
          pied={`${ph.reels} reels suivis${ph.vues_premiere_heure ? ` · ${compact(ph.vues_premiere_heure)} vues la 1re heure en médiane` : ""}`}
        >
          <Colonnes valeurs={ph.courbe.map((c) => c.part)} etiquettes={ph.courbe.map((c) => `${c.heure} h`)} couleur={VERT} fortes={[iH24]} unite=" %" valeursVisibles />
        </Carte>
        <Carte
          titre="Un reel se joue-t-il dès le premier jour ?"
          chiffre={okDemarrage ? `${j(1)} %` : null}
          phrase={`des vues de la semaine arrivent le 1er jour, ${j(3) ?? "–"} % en 3 jours.${dm.faibles_restent != null ? ` Sous la moyenne de son compte à J+1 : le reste dans ${dm.faibles_restent} % des cas.` : ""}`}
          pied={`${dm.reels} reels avec au moins 7 jours de relevés`}
        >
          <Colonnes valeurs={dm.courbe.map((c) => c.part)} etiquettes={dm.courbe.map((c) => `J${c.jour}`)} couleur={BLEU} fortes={[0]} unite=" %" valeursVisibles />
        </Carte>
      </Groupe>

      <Groupe titre="Quand publier" colonnes="lg:grid-cols-2">
        <Carte
          titre={heuresAbonnes ? "À quelle heure arrivent les abonnés" : "À quelle heure les vues montent"}
          chiffre={okMontee ? `${meilleure} h – ${(meilleure + 3) % 24} h` : null}
          phrase={`${virgule(Math.round(somme3))} % ${heuresAbonnes ? "des abonnés" : "des vues"} de la journée (12,5 % si c'était égal).`}
          droite={<Puces choix={[{ v: "vues", texte: "Vues" }, { v: "abonnes", texte: "Abonnés" }]} valeur={heuresAbonnes ? "abonnes" : "vues"} onChange={(v) => setHeuresAbonnes(v === "abonnes")} />}
        >
          <Colonnes valeurs={tab} etiquettes={tab.map((_, h) => `${h} h`)} fortes={[meilleure, (meilleure + 1) % 24, (meilleure + 2) % 24]} couleur={VERT} unite=" %" pas={3} />
        </Carte>
        <Carte
          titre={parJour ? "Quel jour poster" : "À quelle heure poster"}
          chiffre={best != null ? `${best > 0 ? "+" : ""}${best} %` : null}
          couleur={best != null && best >= 0 ? "text-emerald-400" : "text-red-400"}
          phrase={parJour ? `le ${JOURS_LONGS[iBest]}, par rapport à l'habitude du compte.` : `entre ${serie[iBest]?.cle} h et ${(serie[iBest]?.cle ?? 0) + 3} h, par rapport à l'habitude du compte.`}
          droite={<Puces choix={[{ v: "heure", texte: "Heure" }, { v: "jour", texte: "Jour" }]} valeur={parJour ? "jour" : "heure"} onChange={(v) => setParJour(v === "jour")} />}
        >
          <Ecarts valeurs={relatif} etiquettes={etiquettesSerie} />
        </Carte>
      </Groupe>

      <Groupe titre="Ce qui fait grandir" colonnes="md:grid-cols-2 xl:grid-cols-3">
        <Carte
          titre="Quel format marche"
          chiffre={fm.length >= 2 ? NOMS_FORMATS[meilleurFormat.type] ?? meilleurFormat.type : null}
          phrase={meilleurFormat ? `${signe(Math.round((meilleurFormat.ratio - 1) * 100))} % de likes par rapport à l'habitude du compte. Meilleur format sur ${d.formats.meilleur[meilleurFormat.type] ?? 0} compte(s).` : null}
        >
          <div className="grid grid-cols-[5.5rem_minmax(0,1fr)_3rem] items-center gap-x-2 gap-y-2 text-sm">
            {fm.map((f) => (
              <div key={f.type} className="contents">
                <span>{NOMS_FORMATS[f.type] ?? f.type}</span>
                <div className="relative h-2 rounded-full bg-muted">
                  <div className="h-2 rounded-full" style={{ width: `${(f.ratio / maxFormat) * 100}%`, background: f === meilleurFormat ? VERT : BLEU, opacity: f === meilleurFormat ? 1 : 0.5 }} />
                  <div className="absolute -top-1 h-4 w-px bg-foreground/40" style={{ left: `${(1 / maxFormat) * 100}%` }} title="Habitude du compte" />
                </div>
                <span className="text-right tabular-nums text-muted-foreground">× {virgule(f.ratio)}</span>
              </div>
            ))}
          </div>
        </Carte>

        <Carte
          titre="Publier régulièrement fait-il grandir"
          chiffre={regBest ? `${signe(regBest.croissance)} %` : null}
          couleur={regBest && (regBest.croissance ?? 0) >= 0 ? "text-emerald-400" : "text-red-400"}
          phrase={regBest ? `d'abonnés par mois quand la plus longue pause est de ${regBest.palier}.` : null}
          pied={reg.map((b) => `${b.palier} : ${b.comptes}`).join(" · ") + " comptes"}
        >
          <Colonnes valeurs={reg.map((b) => b.croissance)} etiquettes={reg.map((b) => b.palier)} fortes={[iRegBest]} couleur={VERT} unite=" %" valeursVisibles hauteur={72} />
        </Carte>

        <Carte
          titre="Qui touche au-delà de ses abonnés"
          chiffre={po.length ? `${au30} / ${po.length}` : null}
          phrase="comptes touchent plus de 30 % de leurs abonnés avec un reel moyen."
          droite={po.length > 4 && (
            <button className="text-xs text-sky-400 hover:underline" onClick={() => setToutePortee((v) => !v)}>
              {toutePortee ? "Moins" : `Voir les ${po.length}`}
            </button>
          )}
        >
          <div className="flex flex-col gap-1.5 text-sm">
            {(toutePortee ? po : po.slice(0, 4)).map((p) => (
              <div key={p.username} className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)_3.5rem] items-center gap-2">
                <span className="truncate" title={`@${p.username} · ${p.reels} reels`}>@{p.username}</span>
                <div className="relative h-2 rounded-full bg-muted">
                  <div className="h-2 rounded-full" style={{ width: `${Math.min(100, (p.portee / maxPortee) * 100)}%`, background: p.portee >= 30 ? VERT : ORANGE }} />
                  <div className="absolute -top-1 h-4 w-px bg-foreground/40" style={{ left: `${(30 / maxPortee) * 100}%` }} title="Repère : 30 %" />
                </div>
                <span className="text-right tabular-nums text-muted-foreground">{virgule(p.portee)} %</span>
              </div>
            ))}
          </div>
        </Carte>
      </Groupe>

      <section className="flex flex-col gap-2 panneau p-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <h3 className="text-sm text-muted-foreground">Hors norme</h3>
          <span className="text-xs text-muted-foreground">publications à plus de 3 fois l'habitude de leur compte</span>
          {hn.n > 0 && (
            <button className="ml-auto text-xs text-sky-400 hover:underline" onClick={() => setVoirHors((v) => !v)}>
              {voirHors ? "Masquer" : "Les voir"}
            </button>
          )}
        </div>
        {hn.n > 0 ? (
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            <span><span className="font-semibold tabular-nums">{hn.n}</span> <span className="text-muted-foreground">sur {nombre(hn.total)}</span></span>
            <span><span className="font-semibold tabular-nums">{hn.part_reels} %</span> <span className="text-muted-foreground">sont des reels (autres : {hn.part_reels_autres ?? "–"} %)</span></span>
            {hn.tranche && <span><span className="text-muted-foreground">souvent publiées</span> <span className="font-semibold">{hn.tranche}</span></span>}
            {hn.legende != null && <span><span className="font-semibold tabular-nums">{hn.legende}</span> <span className="text-muted-foreground">car. de légende (autres : {hn.legende_autres ?? "–"})</span></span>}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Aucune pour l'instant.</p>
        )}
        {voirHors && (
          <div className="grid max-h-56 gap-x-6 overflow-y-auto text-sm md:grid-cols-2 xl:grid-cols-3">
            {hn.liste?.map((p) => (
              <a key={p.lien} href={p.lien} target="_blank" rel="noreferrer" className="flex justify-between gap-2 border-t py-1 hover:bg-muted/40">
                <span className="truncate">@{p.username} · {p.type}</span>
                <span className="tabular-nums text-emerald-400">× {virgule(p.ratio)}</span>
              </a>
            ))}
          </div>
        )}
      </section>

      <p className="text-xs text-muted-foreground">
        Chaque compte est comparé à lui-même : un petit et un gros compte comptent pareil. Vues pour les reels et vidéos, likes pour le reste.
      </p>
    </div>
  )
}
