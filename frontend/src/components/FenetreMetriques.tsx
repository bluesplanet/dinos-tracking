// Fenêtre « Métriques » d'un compte (icône à côté de son nom), de haut en bas :
// analyse (jours, heures, durée, rythme, conseils), nuage des reels suivis, à faire (si besoin), meilleures pubs.
// « × » = comparé à un reel normal du compte (ses vues habituelles).
import { useCallback, useEffect, useState } from "react"
import { AlertTriangle, Repeat, TrendingDown } from "lucide-react"
import { Bar, BarChart, Cell, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { FenetrePublication } from "@/components/FenetrePublication"
import { COULEURS_JOURS, NuagePubs, type PointNuage } from "@/components/NuagePubs"
import { type ChartConfig, ChartContainer, ChartTooltip } from "@/components/ui/chart"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { BASE_API } from "@/lib/auth"
import { compact } from "@/lib/format"
import { cn } from "@/lib/utils"

type CartePub = { pk: string; miniature: string | null; vues: number | null; likes: number | null; jour: string; heure: string; date: string; fois: number | null }
type Ligne = { ratio: number | null; n: number }
type Metriques = {
  habitude: number | null
  meilleures: Record<"jour" | "semaine" | "mois", CartePub[]>
  a_faire: { type: string; texte: string; pk?: string }[]
  analyse: null | {
    pubs_analysees: number
    jours: (Ligne & { jour: string })[]
    heures: (Ligne & { tranche: string })[]
    durees: (Ligne & { tranche: string })[]
    rythme: { par_semaine: number; plus_longue_pause_jours: number | null; apres_pause: number | null }
    conseils: string[]
  }
  nuage: PointNuage[]
}

const virgule = (v: number) => String(Math.round(v * 10) / 10).replace(".", ",")
const GRIS = "var(--muted-foreground)"
const config = { ratio: { label: "×", color: "#378ADD" } } satisfies ChartConfig

/** Barres horizontales (Recharts) : « × » par jour / tranche ; grise = moins de 3 pubs. */
function Barres({ lignes, couleurs }: { lignes: { nom: string; ratio: number | null; n: number }[]; couleurs: string | string[] }) {
  // Échelle commune : au moins 1,5× (une barre grise reste courte, une barre seule ne remplit pas tout)
  const max = Math.max(1.5, ...lignes.map((l) => l.ratio ?? 0))
  const data = lignes.map((l, i) => ({
    ...l,
    valeur: l.ratio ?? 0.12,
    couleur: l.ratio == null ? GRIS : Array.isArray(couleurs) ? couleurs[i] : couleurs,
  }))
  return (
    <ChartContainer config={config} className="w-full" style={{ height: Math.max(120, lignes.length * 22) }}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 8, top: 0, bottom: 0 }}>
        <XAxis type="number" hide domain={[0, max]} />
        <YAxis type="category" dataKey="nom" tickLine={false} axisLine={false} width={64} fontSize={11} interval={0} />
        <ChartTooltip
          cursor={false}
          content={({ active, payload }) => {
            const d = active && (payload?.[0]?.payload as (typeof data)[number] | undefined)
            if (!d) return null
            return (
              <div className="rounded-md border bg-popover px-2 py-1 text-xs shadow-md">
                <b>{d.nom}</b> · {d.ratio == null ? `${d.n} pub(s) : trop peu` : `${virgule(d.ratio)}× · ${d.n} pubs`}
              </div>
            )
          }}
        />
        <Bar dataKey="valeur" radius={4} barSize={10}>
          {data.map((d) => (
            <Cell key={d.nom} fill={d.couleur} fillOpacity={d.ratio == null ? 0.3 : 0.9} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}

/** Phrase avec **gras** (conseils du serveur). */
function Phrase({ texte }: { texte: string }) {
  return (
    <div>
      {texte.split("**").map((morceau, i) => (i % 2 ? <b key={i}>{morceau}</b> : <span key={i}>{morceau}</span>))}
    </div>
  )
}

function Carte({ titre, children, className }: { titre: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("rounded-lg border p-2.5 text-sm leading-relaxed", className)}>
      <div className="mb-1 text-xs text-muted-foreground">{titre}</div>
      {children}
    </div>
  )
}

const PERIODES = [
  ["jour", "Jour"],
  ["semaine", "Semaine"],
  ["mois", "Mois"],
] as const

export function FenetreMetriques({ username, ouvert, fermer }: { username: string; ouvert: boolean; fermer: () => void }) {
  const [m, setM] = useState<Metriques | null>(null)
  const [pub, setPub] = useState<string | null>(null)
  const [periode, setPeriode] = useState<"jour" | "semaine" | "mois">("semaine")
  const fermerPub = useCallback(() => setPub(null), [])

  useEffect(() => {
    if (!ouvert) return
    setM(null)
    api<Metriques>(`/comptes/${encodeURIComponent(username)}/metriques`).then(setM).catch((e) => toast.error(e.message))
  }, [ouvert, username])

  const a = m?.analyse
  const icones: Record<string, React.ReactNode> = {
    lent: <TrendingDown className="size-4 shrink-0 text-red-400" />,
    refaire: <Repeat className="size-4 shrink-0 text-sky-400" />,
  }
  const titre = (t: string, aide?: string) => (
    <div className="mt-1 flex items-baseline gap-2 text-sm font-medium">
      {t}
      {aide && <span className="text-xs font-normal text-muted-foreground">{aide}</span>}
    </div>
  )

  return (
    <>
      <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
          <DialogTitle>@{username}</DialogTitle>
          <DialogDescription>× = comparé à un reel normal{m?.habitude ? ` (${compact(m.habitude)} vues)` : ""}</DialogDescription>
          {!m ? (
            <Skeleton className="h-96" />
          ) : (
            <div className="flex flex-col gap-3">
              {/* À faire : seulement s'il y a quelque chose */}
              {m.a_faire.length > 0 && (
                <>
                  {titre("À faire aujourd'hui")}
                  <div className="flex flex-col">
                    {m.a_faire.map((x, i) => (
                      <button
                        key={i}
                        disabled={!x.pk}
                        onClick={() => x.pk && setPub(x.pk)}
                        className="flex items-center gap-2 py-1 text-left text-sm enabled:hover:underline"
                      >
                        {icones[x.type] ?? <AlertTriangle className="size-4 shrink-0 text-amber-400" />} {x.texte}
                      </button>
                    ))}
                  </div>
                </>
              )}

              {/* Analyse */}
              {!a ? (
                <p className="text-sm text-muted-foreground">Analyse dès qu'il y aura une dizaine de reels de plus de 7 jours.</p>
              ) : (
                <>
                  {titre(`Analyse sur ${a.pubs_analysees} reels`)}
                  <div className="grid gap-2 md:grid-cols-3">
                    <Carte titre="Vues selon le jour de publication">
                      <Barres lignes={a.jours.map((j) => ({ nom: j.jour, ratio: j.ratio, n: j.n }))} couleurs={COULEURS_JOURS} />
                    </Carte>
                    <Carte titre="Vues selon l'heure de publication">
                      <Barres lignes={a.heures.map((h) => ({ nom: h.tranche, ratio: h.ratio, n: h.n }))} couleurs="#378ADD" />
                    </Carte>
                    <Carte titre="Vues selon la durée du reel">
                      <Barres lignes={a.durees.map((d) => ({ nom: d.tranche, ratio: d.ratio, n: d.n }))} couleurs="#1D9E75" />
                    </Carte>
                  </div>
                  <p className="-mt-1 text-[11px] text-muted-foreground">Barre grise : moins de 3 pubs, pas assez pour conclure · survol : nombre de pubs</p>
                  <div className="grid gap-2 md:grid-cols-2">
                    <Carte titre="Rythme">
                      Ce compte publie <b>{virgule(a.rythme.par_semaine)} fois par semaine</b>.
                      {a.rythme.apres_pause != null && (
                        <>
                          {" "}Après une pause de 3 jours ou plus, la pub suivante fait{" "}
                          {a.rythme.apres_pause < 1 ? (
                            <span className="text-red-400">moins de vues ({virgule(a.rythme.apres_pause)}×) : mieux vaut ne pas s'arrêter.</span>
                          ) : (
                            <span className="text-emerald-400">autant ou plus de vues ({virgule(a.rythme.apres_pause)}×).</span>
                          )}
                        </>
                      )}
                    </Carte>
                    <Carte titre="Conseils">
                      {a.conseils.length ? a.conseils.map((c) => <Phrase key={c} texte={c} />) : <span className="text-muted-foreground">Pas encore assez de pubs.</span>}
                    </Carte>
                  </div>
                </>
              )}

              {/* Nuage des reels suivis : seulement s'il y en a */}
              {m.nuage.length > 0 && (
                <>
                  {titre("Heure de pub et vues", "reels suivis · clic = la pub")}
                  <NuagePubs points={m.nuage} ouvrir={setPub} />
                </>
              )}

              {/* Meilleures pubs */}
              <div className="mt-1 flex items-center gap-2">
                <span className="text-sm font-medium">Meilleures pubs</span>
                <div className="ml-auto flex gap-0.5 rounded-md bg-muted p-0.5">
                  {PERIODES.map(([v, t]) => (
                    <button
                      key={v}
                      onClick={() => setPeriode(v)}
                      className={cn("rounded px-2.5 py-0.5 text-[11px] text-muted-foreground", periode === v && "bg-background text-foreground shadow-sm")}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </div>
              {m.meilleures[periode].length === 0 ? (
                <p className="text-sm text-muted-foreground">Aucune pub sur cette période.</p>
              ) : (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {m.meilleures[periode].map((p) => (
                    <button key={p.pk} onClick={() => setPub(p.pk)} className="overflow-hidden rounded-lg border text-left hover:bg-muted/40">
                      <div className="h-16 bg-muted">
                        {p.miniature && <img loading="lazy" src={`${BASE_API}/images/${encodeURIComponent(p.miniature)}`} alt="" className="size-full object-cover" />}
                      </div>
                      <div className="px-2 py-1.5 text-xs">
                        <b>{p.vues != null ? compact(p.vues) : `${compact(p.likes)} likes`}</b>
                        {p.fois != null && <span className={cn("ml-1", p.fois >= 1 ? "text-emerald-400" : "text-red-400")}>{virgule(p.fois)}×</span>}
                        <div className="text-muted-foreground">
                          {p.jour.toLowerCase()}. {p.date} · {p.heure}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
      <FenetrePublication pk={pub} fermer={fermerPub} />
    </>
  )
}
