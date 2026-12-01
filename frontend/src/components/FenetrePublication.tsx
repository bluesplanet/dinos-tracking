// Fenêtre d'une publication, par-dessus un fond flou : miniature (avec « Voir sur Instagram »
// posé dessus), légende complète, hashtags et mentions, chiffres, comparaison au compte, évolution.
import { useEffect, useState } from "react"
import { ArrowUpRight, ImageOff } from "lucide-react"
import { Area, AreaChart, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { BASE_API } from "@/lib/auth"
import { compact, ilYa, jourCourt, nombre } from "@/lib/format"
import { cn } from "@/lib/utils"

type Detail = {
  pk: string
  code: string
  type: string
  publie_le: string
  legende: string | null
  vues: number | null
  likes: number | null
  commentaires: number | null
  miniature: string | null
  username: string
  lien: string
  engagement: number | null
  comparaison: { sur: "vues" | "likes"; fois: number } | null
  evolution: { jour: string; vues: number | null; likes: number | null; commentaires: number | null }[]
}

const config = {
  vues: { label: "Vues", color: "#3b82f6" },
  likes: { label: "Likes", color: "#3b82f6" },
} satisfies ChartConfig

/** Les #hashtags et @mentions d'une légende, sans doublons. */
function etiquettes(legende: string | null) {
  const texte = legende ?? ""
  const hashtags = [...new Set(texte.match(/#[\p{L}\p{N}_]+/gu) ?? [])]
  const mentions = [...new Set(texte.match(/@[\p{L}\p{N}_.]+/gu) ?? [])]
  return { hashtags, mentions }
}

export function FenetrePublication({ pk, fermer }: { pk: string | null; fermer: () => void }) {
  const [d, setD] = useState<Detail | null>(null)

  useEffect(() => {
    if (!pk) return
    setD(null)
    api<Detail>(`/publications/${encodeURIComponent(pk)}/detail`)
      .then(setD)
      .catch((e) => {
        toast.error(e.message)
        fermer()
      })
  }, [pk, fermer])

  const { hashtags, mentions } = etiquettes(d?.legende ?? null)
  const serie = d?.vues != null ? "vues" : "likes"

  return (
    <Dialog open={pk != null} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="gap-0 overflow-hidden p-0 sm:max-w-2xl" overlayClassName="bg-black/50 backdrop-blur-sm">
        {!d ? (
          <div className="flex flex-col gap-3 p-5">
            <DialogTitle className="sr-only">Chargement</DialogTitle>
            <DialogDescription className="sr-only">Chargement de la publication</DialogDescription>
            <Skeleton className="h-64" />
            <Skeleton className="h-16" />
          </div>
        ) : (
          <div className="grid sm:grid-cols-[240px_minmax(0,1fr)]">
            {/* Miniature, avec le bouton posé dessus en transparent */}
            <div className="relative min-h-60 bg-muted">
              {d.miniature ? (
                <img src={`${BASE_API}/images/${encodeURIComponent(d.miniature)}`} alt="" className="absolute inset-0 size-full object-cover" />
              ) : (
                <div className="absolute inset-0 flex items-center justify-center text-muted-foreground">
                  <ImageOff className="size-6" />
                </div>
              )}
              <a
                href={d.lien}
                target="_blank"
                rel="noreferrer"
                className="absolute inset-x-3 bottom-3 flex items-center justify-center gap-1.5 rounded-full border border-white/25 bg-black/40 px-3 py-2 text-xs font-medium text-white backdrop-blur-md transition hover:bg-black/60"
              >
                Voir sur Instagram <ArrowUpRight className="size-3.5" />
              </a>
            </div>

            <div className="flex min-w-0 flex-col gap-3 p-5">
              <div className="flex items-center gap-2 pr-6">
                <Badge variant="secondary">{d.type}</Badge>
                <DialogTitle className="truncate text-sm font-normal text-muted-foreground">
                  @{d.username} · {ilYa(d.publie_le)}
                </DialogTitle>
              </div>
              <DialogDescription className="max-h-28 overflow-y-auto text-sm whitespace-pre-line text-foreground">
                {d.legende || "Sans légende"}
              </DialogDescription>

              {(hashtags.length > 0 || mentions.length > 0) && (
                <div className="flex flex-wrap gap-1">
                  {hashtags.map((h) => (
                    <span key={h} className="rounded-full bg-sky-500/15 px-2 py-0.5 text-xs text-sky-300">{h}</span>
                  ))}
                  {mentions.map((m) => (
                    <span key={m} className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{m}</span>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-4 gap-2">
                <Chiffre titre="Vues" valeur={d.vues == null ? "Non publiques" : compact(d.vues)} />
                <Chiffre titre="Likes" valeur={compact(d.likes)} />
                <Chiffre titre="Com." valeur={compact(d.commentaires)} />
                <Chiffre titre="Engag." valeur={d.engagement == null ? "–" : `${nombre(d.engagement)} %`} />
              </div>

              {d.comparaison && (
                <p className="text-xs text-muted-foreground">
                  <span className={cn(d.comparaison.fois >= 1 ? "text-emerald-400" : "text-red-400")}>
                    {nombre(Math.round((d.comparaison.fois >= 1 ? d.comparaison.fois : 1 / d.comparaison.fois) * 10) / 10)} ×{" "}
                    {d.comparaison.fois >= 1 ? "plus" : "moins"} de {d.comparaison.sur}
                  </span>{" "}
                  que la moyenne du compte
                </p>
              )}

              <div>
                <div className="mb-1 text-xs text-muted-foreground">{serie === "vues" ? "Vues" : "Likes"} depuis la publication</div>
                {d.evolution.length < 2 ? (
                  <p className="text-xs text-muted-foreground">La courbe apparaîtra après quelques relevés.</p>
                ) : (
                  <ChartContainer config={config} className="h-24 w-full">
                    <AreaChart data={d.evolution} margin={{ left: 0, right: 4 }}>
                      <XAxis dataKey="jour" tickLine={false} axisLine={false} tickFormatter={jourCourt} minTickGap={24} />
                      <YAxis tickLine={false} axisLine={false} width={40} tickFormatter={(v) => compact(v)} />
                      <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="line" labelFormatter={(j) => jourCourt(String(j))} />} />
                      <Area dataKey={serie} type="monotone" fill="#3b82f6" fillOpacity={0.15} stroke="#3b82f6" strokeWidth={2} />
                    </AreaChart>
                  </ChartContainer>
                )}
              </div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function Chiffre({ titre, valeur }: { titre: string; valeur: string }) {
  return (
    <div className="rounded-lg bg-muted/60 px-2.5 py-2">
      <div className="text-[11px] text-muted-foreground">{titre}</div>
      <div className="font-semibold tabular-nums">{valeur}</div>
    </div>
  )
}
