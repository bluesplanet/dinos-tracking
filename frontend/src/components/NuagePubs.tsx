// Nuage de points des reels SUIVIS (Recharts, comme les autres graphiques du site) : heure de publication et vues
// après 1 h, 3 h ou 24 h (liste déroulante). Une couleur par jour, petits boutons de jours, clic sur un point = la pub.
import { useMemo, useState } from "react"
import { CartesianGrid, Scatter, ScatterChart, XAxis, YAxis } from "recharts"

import { type ChartConfig, ChartContainer, ChartTooltip } from "@/components/ui/chart"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { compact } from "@/lib/format"
import { cn } from "@/lib/utils"

export type PointNuage = {
  pk: string
  lien: string
  jour: number // 0 = lundi
  date: string
  heure: number // 19.5 = 19 h 30
  en_cours: boolean
  points: Record<"60" | "180" | "1440", { vues: number | null; mesure: boolean }>
}

export const JOURS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
export const COULEURS_JOURS = ["#378ADD", "#1D9E75", "#BA7517", "#D4537E", "#7F77DD", "#D85A30", "#639922"]
const APRES = { "60": "1 h", "180": "3 h", "1440": "24 h" } as const
const config = Object.fromEntries(JOURS.map((j, i) => [j, { label: j, color: COULEURS_JOURS[i] }])) satisfies ChartConfig

type Point = { x: number; y: number; p: PointNuage; mesure: boolean }

export function NuagePubs({ points, ouvrir }: { points: PointNuage[]; ouvrir: (pk: string) => void }) {
  const [apres, setApres] = useState<keyof typeof APRES>("180")
  const [jours, setJours] = useState<Set<number>>(new Set([0, 1, 2, 3, 4, 5, 6]))

  const series = useMemo(
    () =>
      JOURS.map((_, j) =>
        points
          .filter((p) => p.jour === j && jours.has(j) && p.points[apres].vues != null)
          .map((p): Point => ({ x: p.heure, y: p.points[apres].vues!, p, mesure: p.points[apres].mesure })),
      ),
    [points, jours, apres],
  )
  const total = series.reduce((n, s) => n + s.length, 0)

  function basculer(j: number) {
    const n = new Set(jours)
    if (n.has(j)) n.delete(j)
    else n.add(j)
    setJours(n.size ? n : new Set([0, 1, 2, 3, 4, 5, 6]))
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1">
        {JOURS.map((n, j) => (
          <button
            key={n}
            onClick={() => basculer(j)}
            className={cn(
              "flex h-6 items-center gap-1 rounded-md border px-1.5 text-[11px]",
              jours.has(j) ? "border-foreground/25 bg-muted text-foreground" : "text-muted-foreground opacity-50",
            )}
          >
            <span className="size-1.5 rounded-full" style={{ background: COULEURS_JOURS[j] }} />
            {n}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-1.5 text-[11px] text-muted-foreground">
          Après
          <Select value={apres} onValueChange={(v) => setApres(v as keyof typeof APRES)}>
            <SelectTrigger size="sm" className="h-6 gap-1 px-2 text-[11px] [&_svg:not([class*='size-'])]:size-3">
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              {Object.entries(APRES).map(([v, t]) => (
                <SelectItem key={v} value={v} className="text-xs">
                  {t}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
      </div>
      {points.length === 0 ? (
        <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          Aucun reel suivi pour l'instant. Clique sur « Suivre » à côté d'une pub récente.
        </p>
      ) : (
        <ChartContainer config={config} className="h-60 w-full">
          <ScatterChart margin={{ left: 0, right: 8, top: 8 }}>
            <CartesianGrid />
            <XAxis
              type="number"
              dataKey="x"
              domain={[0, 24]}
              ticks={[0, 3, 6, 9, 12, 15, 18, 21, 24]}
              tickFormatter={(h) => `${h} h`}
              tickLine={false}
              axisLine={false}
            />
            <YAxis type="number" dataKey="y" tickFormatter={(v) => compact(v)} tickLine={false} axisLine={false} width={44} />
            <ChartTooltip
              cursor={false}
              content={({ active, payload }) => {
                const d = active && (payload?.[0]?.payload as Point | undefined)
                if (!d) return null
                const h = Math.floor(d.p.heure)
                const m = Math.round((d.p.heure - h) * 60)
                return (
                  <div className="rounded-md border bg-popover px-2 py-1 text-xs shadow-md">
                    <b>
                      {JOURS[d.p.jour]} {d.p.date} · {String(h).padStart(2, "0")}:{String(m).padStart(2, "0")}
                    </b>
                    <div>
                      {compact(d.y)} vues après {APRES[apres]}
                      {d.mesure ? "" : " (estimé)"}
                    </div>
                  </div>
                )
              }}
            />
            {series.map((s, j) => (
              <Scatter
                key={JOURS[j]}
                data={s}
                fill={COULEURS_JOURS[j]}
                className="cursor-pointer"
                onClick={(e: { payload?: Point }) => e.payload && ouvrir(e.payload.p.pk)}
                shape={(props: { cx?: number; cy?: number; payload?: Point }) => (
                  <circle
                    cx={props.cx}
                    cy={props.cy}
                    r={5}
                    fill={props.payload?.mesure ? COULEURS_JOURS[j] : "var(--background)"}
                    fillOpacity={0.9}
                    stroke={COULEURS_JOURS[j]}
                    strokeWidth={props.payload?.mesure ? 1 : 2}
                  />
                )}
              />
            ))}
          </ScatterChart>
        </ChartContainer>
      )}
      <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground">
        <span>{total} reel(s)</span>
        <span className="flex items-center gap-1"><span className="size-2 rounded-full bg-muted-foreground" /> mesuré</span>
        <span className="flex items-center gap-1"><span className="size-2 rounded-full border-2 border-muted-foreground" /> estimé</span>
      </div>
    </div>
  )
}
