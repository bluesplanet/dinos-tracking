// Onglet Moniteur (admins et développeurs) : ce qui tourne en direct (tournée, frise des relecteurs,
// prochains comptes) et le bilan des relevés (réussis / erreurs par jour sur 30 jours, ou par tournée).
import { useCallback, useEffect, useRef, useState } from "react"
import { Pause, Play, Shuffle, Square } from "lucide-react"
import { Bar, CartesianGrid, ComposedChart, Line, XAxis, YAxis } from "recharts"
import { toast } from "sonner"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { type ChartConfig, ChartContainer, ChartTooltip } from "@/components/ui/chart"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import type { EtatRelecteur, Proxy } from "@/lib/collecte"
import { heure, ilYa, nombre } from "@/lib/format"
import { useTempsReel } from "@/lib/tempsReel"
import { Direct, type DonneesDirect } from "@/pages/admin/Direct"
import { FileMoniteur } from "@/pages/admin/FileMoniteur"
import { cn } from "@/lib/utils"
import { CaseChiffre, Segment } from "@/components/Systeme"

type Donnees = {
  maintenant: string
  tournee: { en_cours: boolean; total: number; faits: number; restants: number; fin_estimee: string | null; debut: string | null; lance_par: string | null; heures_calmes: boolean }
  prochains: string[]
  relecteurs: { id: number; username: string; etat: EtatRelecteur; repos_jusqu: string | null; proxy_nom: string | null; en_service: boolean; en_cours: string | null }[]
  frise: { relecteur_id: number; debut: string; fin: string; ok: boolean; username: string | null }[]
  debit_minute: number
  proxys: { nom: string; etat: Proxy["etat"]; ip: string | null; pays: string | null; comptes: number }[]
  mois: { jours: number; aujourdhui: number }
  trente: { par_jour: { date: string; ok: number; ko: number }[]; ok: number; ko: number }
  par_tournee: { id: number; debut: string; fin: string | null; lance_par: string | null; automatique: boolean; total: number; ok: number; ko: number }[]
  par_relecteur: { username: string; ok: number; ko: number }[]
  causes: { cause: string; n: number }[]
  a_jour: { a_jour: number; total: number }
}

const VERT = "#1D9E75"
const ROUGE = "#E24B4A"
const ORANGE = "#BA7517"
const BLEU = "#378ADD"
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 1000) / 10 : 0)
const pctTexte = (v: number) => `${String(v).replace(".", ",")} %`

function Carte({ titre, droite, children, className }: { titre?: string; droite?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("panneau", !titre && "p-4", className)}>
      {titre && (
        <div className="panneau-tete">
          <h3>{titre}</h3>
          <span className="flex-1" />
          {droite}
        </div>
      )}
      {titre ? <div className="p-4">{children}</div> : children}
    </section>
  )
}

function Jauge({ titre, valeur, detail, couleur, direct, vide }: { titre: string; valeur: number; detail: string; couleur: string; direct?: boolean; vide?: boolean }) {
  return (
    <CaseChiffre
      titre={
        <>
          {direct && <span className="size-1.5 animate-pulse rounded-full bg-emerald-400" />}
          {titre}
        </>
      }
      valeur={vide ? "–" : pctTexte(valeur)}
      detail={detail}
    >
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
        <div className="h-1.5 rounded-full transition-all duration-700" style={{ width: `${Math.min(100, valeur)}%`, background: couleur }} />
      </div>
    </CaseChiffre>
  )
}

/** Anneau d'avancement de la tournée. */
function Anneau({ faits, total }: { faits: number; total: number }) {
  const p = total ? faits / total : 0
  return (
    <svg viewBox="0 0 120 120" className="size-36" role="img" aria-label={`Tournée : ${faits} sur ${total}`}>
      <circle cx="60" cy="60" r="50" fill="none" stroke="var(--muted)" strokeWidth="10" />
      <circle
        cx="60"
        cy="60"
        r="50"
        fill="none"
        stroke={VERT}
        strokeWidth="10"
        strokeLinecap="round"
        strokeDasharray="314"
        strokeDashoffset={314 - 314 * p}
        transform="rotate(-90 60 60)"
        style={{ transition: "stroke-dashoffset .7s" }}
      />
      <text x="60" y="58" textAnchor="middle" fontSize="22" fontWeight="600" fill="currentColor">
        {Math.round(p * 100)} %
      </text>
      <text x="60" y="76" textAnchor="middle" fontSize="10" className="fill-muted-foreground">
        {faits} / {total}
      </text>
    </svg>
  )
}

type Barre = { etiquette: string; ok: number; ko: number; titre: string; vide?: boolean }

const configGraphe = {
  ok: { label: "Réussis", color: VERT },
  ko: { label: "Erreurs", color: ROUGE },
  taux: { label: "Taux de réussite", color: BLEU },
} satisfies ChartConfig

/** Barres réussis / erreurs empilées, avec la ligne du taux de réussite (axe de droite). */
function Graphe({ barres }: { barres: Barre[] }) {
  const data = barres.map((b) => ({
    ...b,
    ok: b.vide ? null : b.ok,
    ko: b.vide ? null : b.ko,
    taux: b.vide || b.ok + b.ko === 0 ? null : pct(b.ok, b.ok + b.ko),
  }))
  const tauxMin = Math.min(100, ...data.map((x) => x.taux ?? 100))
  const bas = Math.min(90, Math.floor(tauxMin / 5) * 5)
  return (
    <ChartContainer config={configGraphe} className="h-56 w-full">
      <ComposedChart data={data} margin={{ left: 0, right: 0, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} strokeOpacity={0.4} />
        <XAxis dataKey="etiquette" tickLine={false} axisLine={false} fontSize={10} interval="preserveStartEnd" minTickGap={8} />
        <YAxis yAxisId="n" tickLine={false} axisLine={false} fontSize={10} width={36} allowDecimals={false} tickFormatter={(v) => nombre(v)} />
        <YAxis
          yAxisId="t"
          orientation="right"
          domain={[bas, 100]}
          tickLine={false}
          axisLine={false}
          fontSize={10}
          width={44}
          tickFormatter={(v) => `${v} %`}
        />
        <ChartTooltip
          cursor={{ fill: "var(--muted)", opacity: 0.4 }}
          content={({ active, payload }) => {
            const p = active && (payload?.[0]?.payload as (typeof data)[number] | undefined)
            if (!p || p.vide) return null
            return (
              <div className="rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-md">
                <div className="mb-0.5 font-medium">{p.titre}</div>
                <div className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: VERT }} />{nombre(p.ok ?? 0)} réussi(s)</div>
                <div className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: ROUGE }} />{nombre(p.ko ?? 0)} erreur(s)</div>
                <div className="flex items-center gap-1.5">
                  <span className="size-2 rounded-full" style={{ background: BLEU }} />
                  {p.taux == null ? "aucun relevé" : `${pctTexte(p.taux)} de réussite`}
                </div>
              </div>
            )
          }}
        />
        <Bar yAxisId="n" dataKey="ok" stackId="r" fill="var(--color-ok)" fillOpacity={0.85} maxBarSize={42} isAnimationActive={false} />
        <Bar yAxisId="n" dataKey="ko" stackId="r" fill="var(--color-ko)" radius={[3, 3, 0, 0]} maxBarSize={42} isAnimationActive={false} />
        <Line
          yAxisId="t"
          dataKey="taux"
          type="monotone"
          stroke="var(--color-taux)"
          strokeWidth={2}
          dot={{ r: 2.5, fill: "var(--color-taux)" }}
          activeDot={{ r: 4 }}
          connectNulls
          isAnimationActive={false}
        />
      </ComposedChart>
    </ChartContainer>
  )
}

const CAUSES: Record<string, string> = { programme: "programmée", blocage: "blocage Instagram", manuel: "à la main" }

export function Moniteur({
  dev,
  lectureSeule = false,
  relever,
  ouvrirCompte,
}: {
  dev: boolean
  lectureSeule?: boolean
  relever: () => void
  ouvrirCompte: (username: string) => void
}) {
  const [annuler, setAnnuler] = useState(false)
  const [d, setD] = useState<Donnees | null>(null)
  const [direct, setDirect] = useState<DonneesDirect | null>(null)
  const dernierLourd = useRef(0)
  const [vue, setVue] = useState<"jours" | "tournees">(() => (localStorage.getItem("dinos-tracking-moniteur-vue") as "jours" | "tournees") || "jours")

  const charger = useCallback(() => {
    dernierLourd.current = Date.now()
    api<Donnees>("/moniteur")
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [])
  const chargerDirect = useCallback(() => {
    api<DonneesDirect>("/moniteur/direct").then(setDirect).catch(() => {})
  }, [])
  useEffect(() => {
    charger()
    chargerDirect()
    const id = setInterval(charger, 30000)
    const id2 = setInterval(chargerDirect, 20000) // secours si le temps réel est coupé
    return () => {
      clearInterval(id)
      clearInterval(id2)
    }
  }, [charger, chargerDirect])
  // Chaque changement d'état d'un relecteur : direct tout de suite ; statistiques au plus toutes les 10 s
  useTempsReel(["activite", "releve", "relecteurs", "proxys"], () => {
    chargerDirect()
    if (Date.now() - dernierLourd.current > 10000) charger()
  }, 2000) // pendant une tournée : au plus un rechargement du direct toutes les 2 s

  if (!d) return <Skeleton className="m-6 h-96" />

  const t = direct?.tournee ?? d.tournee
  const reussite30 = pct(d.trente.ok, d.trente.ok + d.trente.ko)
  const barres: Barre[] =
    vue === "jours"
      ? Array.from({ length: 30 }, (_, i) => {
          const jour = new Date()
          jour.setDate(jour.getDate() - 29 + i)
          const cle = `${jour.getFullYear()}-${String(jour.getMonth() + 1).padStart(2, "0")}-${String(jour.getDate()).padStart(2, "0")}`
          const j = d.trente.par_jour.find((x) => x.date === cle)
          return {
            etiquette: String(jour.getDate()),
            ok: j?.ok ?? 0,
            ko: j?.ko ?? 0,
            titre: i === 29 ? "Aujourd'hui" : jour.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }),
          }
        })
      : d.par_tournee.map((x) => ({
          etiquette: heure(x.debut),
          ok: x.ok,
          ko: x.ko,
          titre: `Tournée du ${new Date(x.debut).toLocaleDateString("fr-FR")} à ${heure(x.debut)} (${x.lance_par ?? "?"})`,
        }))
  const enPause = !!direct?.tournee?.pause
  async function commande(chemin: string, corps?: unknown, message?: string) {
    try {
      await api(chemin, { methode: "POST", corps })
      if (message) toast.success(message)
      chargerDirect()
      charger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  const rotations = direct?.historique_rotations ?? []
  const totalRelecteurs = d.par_relecteur.reduce((s, r) => s + r.ok + r.ko, 0)
  const totalCauses = d.causes.reduce((s, c) => s + c.n, 0)

  return (
    <div className="page">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Moniteur</h2>
          <p className="description-page">Les relevés en direct, la file et la santé des relecteurs.</p>
        </div>
        <span className={cn("flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs", enPause ? "bg-amber-500/15 text-amber-300" : t.en_cours ? "bg-emerald-500/15 text-emerald-300" : "bg-muted text-muted-foreground")}>
          <span className={cn("size-1.5 rounded-full bg-current", t.en_cours && !enPause && "animate-pulse")} />
          {enPause ? "En pause" : t.en_cours ? (t.heures_calmes ? "En pause (heures calmes)" : "En direct") : "Rien ne tourne"}
        </span>
        {t.debut && (
          <span className="text-sm text-muted-foreground">
            {t.en_cours ? "Tournée" : "Dernière tournée"} lancée {ilYa(t.debut)} ({t.lance_par})
          </span>
        )}
        <span className="flex-1" />
        <Button size="sm" onClick={relever} disabled={lectureSeule} title={lectureSeule ? "Mode « Voir comme » : lecture seule" : undefined}>
          <Play /> Lancer une collecte
        </Button>
        {dev && (
          <>
            <Button
              size="sm"
              variant="outline"
              onClick={() => commande("/moniteur/collecte/pause", { pause: !enPause }, enPause ? "Collecte reprise" : "Collecte en pause")}
            >
              {enPause ? <Play /> : <Pause />} {enPause ? "Reprendre" : "Pause"}
            </Button>
            <Button size="sm" variant="outline" disabled={!t.restants} onClick={() => setAnnuler(true)}>
              <Square /> Annuler
            </Button>
          </>
        )}
      </div>
      {enPause && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm text-amber-300">
          Collecte en pause : les relecteurs finissent leur compte puis attendent. Les tournées automatiques s'ajoutent à la file.
        </div>
      )}
      <AlertDialog open={annuler} onOpenChange={setAnnuler}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Annuler la collecte ?</AlertDialogTitle>
            <AlertDialogDescription>
              Les {t.restants} compte(s) de la file ne seront pas relevés. Ceux en cours de relevé finissent. Rien n'est effacé.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Garder</AlertDialogCancel>
            <AlertDialogAction onClick={() => commande("/moniteur/collecte/annuler", undefined, "Collecte annulée")}>Annuler la collecte</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* En direct : anneau + prochains | frise */}
      <div className="grid gap-4 lg:grid-cols-[240px_minmax(0,1fr)]">
        <Carte className="flex flex-col items-center gap-1">
          <Anneau faits={t.faits} total={t.total} />
          <span className="text-xs text-muted-foreground">{t.en_cours ? "Tournée en cours" : "Dernière tournée"}</span>
          {t.en_cours && t.fin_estimee && <span className="text-sm font-medium">fin vers {heure(t.fin_estimee)}</span>}
          <div className="mt-2 w-full border-t pt-2">
            <div className="mb-1 text-xs font-medium">Prochains comptes</div>
            {d.prochains.length === 0 ? (
              <div className="text-xs text-muted-foreground">File vide</div>
            ) : (
              d.prochains.map((u, i) => (
                <div key={u} className="flex gap-2 border-t py-1 text-xs first:border-t-0">
                  <span className="w-3 text-muted-foreground">{i + 1}</span>@{u}
                </div>
              ))
            )}
            {t.restants > d.prochains.length && <div className="mt-1 text-xs text-muted-foreground">{t.restants} dans la file</div>}
          </div>
        </Carte>
        <div className="min-w-0">{direct ? <Direct d={direct} /> : <Skeleton className="h-64" />}</div>
      </div>

      {/* File : ce qui attend et les relevés programmés (pubs suivies, relances, API, tournées) */}
      <Carte titre="File et relevés programmés (24 h)">
        <FileMoniteur ouvrirCompte={ouvrirCompte} />
      </Carte>

      {/* Rotations d'IP des proxys (24 h) */}
      {dev && (
        <Carte titre="Rotations d'IP (24 h)">
          {rotations.length === 0 ? (
            <p className="text-sm text-muted-foreground">Aucune rotation d'IP ces dernières 24 h.</p>
          ) : (
            <div className="flex flex-col">
              {rotations.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t py-1.5 text-sm first:border-t-0">
                  <Shuffle className={cn("size-4", r.ok === false ? "text-red-400" : "text-violet-400")} />
                  <span className="w-12 tabular-nums text-muted-foreground">{heure(r.debut)}</span>
                  <span className="font-medium">{r.proxy_nom ?? "Proxy supprimé"}</span>
                  <span className="tabular-nums text-muted-foreground">
                    {r.ok === false ? "raté" : `${r.de ?? "?"} → ${r.a ?? "?"}`}
                  </span>
                  <span className="ml-auto rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">{CAUSES[r.cause ?? ""] ?? r.cause}</span>
                </div>
              ))}
            </div>
          )}
        </Carte>
      )}

      {/* Pourcentages */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Jauge titre="Tournée en cours" valeur={pct(t.faits, t.total)} detail={`${t.faits} / ${t.total}${t.en_cours ? ` · ${t.restants} restant(s)` : ""}`} couleur={VERT} direct={t.en_cours} />
        <Jauge
          titre="Réussite (30 j)"
          valeur={reussite30}
          vide={d.trente.ok + d.trente.ko === 0}
          detail={d.trente.ok + d.trente.ko === 0 ? "aucun relevé" : `${nombre(d.trente.ok)} réussis · ${nombre(d.trente.ko)} erreur(s)`}
          couleur={reussite30 >= 95 ? VERT : reussite30 >= 85 ? ORANGE : ROUGE}
        />
        <Jauge titre="Comptes à jour (24 h)" valeur={pct(d.a_jour.a_jour, d.a_jour.total)} detail={`${d.a_jour.a_jour} / ${d.a_jour.total} comptes relevés`} couleur={BLEU} />
        <Jauge titre="Mois écoulé" valeur={pct(d.mois.aujourdhui, d.mois.jours)} detail={`jour ${d.mois.aujourdhui} / ${d.mois.jours}`} couleur="#7F77DD" />
      </div>

      {/* Relevés et erreurs */}
      <Carte
        titre={vue === "jours" ? "Relevés des 30 derniers jours" : "Relevés par tournée lancée (20 dernières)"}
        droite={
          <Segment
            valeur={vue}
            options={[{ v: "jours", texte: "Par jour" }, { v: "tournees", texte: "Par tournée" }] as { v: "jours" | "tournees"; texte: string }[]}
            onChange={(v) => {
              setVue(v)
              localStorage.setItem("dinos-tracking-moniteur-vue", v)
            }}
          />
        }
      >
        <div className="mb-1 flex gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1"><span className="size-2 rounded-full" style={{ background: VERT }} /> réussis</span>
          <span className="flex items-center gap-1"><span className="size-2 rounded-full" style={{ background: ROUGE }} /> erreurs</span>
          <span className="flex items-center gap-1"><span className="size-2 rounded-full" style={{ background: BLEU }} /> taux de réussite</span>
        </div>
        {vue === "jours" && d.trente.ok + d.trente.ko === 0 ? (
          <p className="py-6 text-sm text-muted-foreground">Aucun relevé sur 30 jours.</p>
        ) : barres.length === 0 ? (
          <p className="py-6 text-sm text-muted-foreground">Pas encore de tournée.</p>
        ) : (
          <Graphe barres={barres} />
        )}
      </Carte>

      {/* Par relecteur, causes des erreurs */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Carte titre="Part de chaque relecteur (30 j)">
          {d.par_relecteur.length === 0 && <p className="text-sm text-muted-foreground">Aucun relevé sur 30 jours.</p>}
          {d.par_relecteur.map((r) => {
            const total = r.ok + r.ko
            const reussite = pct(r.ok, total)
            return (
              <div key={r.username} className="grid grid-cols-[120px_minmax(0,1fr)_52px] items-center gap-3 border-t py-2 text-sm first:border-t-0">
                <span className="truncate font-medium">@{r.username}</span>
                <div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                    <div className="h-1.5 rounded-full" style={{ width: `${pct(total, totalRelecteurs)}%`, background: reussite < 95 ? ORANGE : VERT }} />
                  </div>
                  <span className="text-xs text-muted-foreground">
                    {nombre(total)} relevés · {pctTexte(reussite)} réussis
                  </span>
                </div>
                <span className="text-right tabular-nums">{pctTexte(pct(total, totalRelecteurs))}</span>
              </div>
            )
          })}
        </Carte>
        <Carte titre="D'où viennent les erreurs (30 j)">
          {d.causes.length === 0 && <p className="text-sm text-muted-foreground">Aucune erreur sur 30 jours.</p>}
          {d.causes.map((c) => (
            <div key={c.cause} className="grid grid-cols-[minmax(0,1fr)_140px_52px] items-center gap-3 border-t py-2 text-sm first:border-t-0">
              <span className="truncate">{c.cause}</span>
              <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                <div className="h-1.5 rounded-full" style={{ width: `${pct(c.n, totalCauses)}%`, background: ROUGE }} />
              </div>
              <span className="text-right tabular-nums">{pctTexte(pct(c.n, totalCauses))}</span>
            </div>
          ))}
        </Carte>
      </div>
    </div>
  )
}
