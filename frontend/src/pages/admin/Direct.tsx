// Moniteur, partie « direct » : une carte par relecteur (ce qu'il fait maintenant, compte à rebours)
// et des pistes colorées par état (relève, pause, rotation d'IP, repos, connexion, erreur) + une piste par proxy.
import { useEffect, useRef, useState } from "react"

import { heure } from "@/lib/format"
import { cn } from "@/lib/utils"

export type Etat = "releve" | "pause" | "rotation" | "repos" | "connexion" | "erreur" | "attente" | "calme"
type Segment = { etat: Etat; compte: string | null; detail: string | null; debut: number; fin?: number | null; fin_prevue: number | null }
export type DonneesDirect = {
  maintenant: number
  relecteurs: Record<string, { actuel: Segment; segments: Segment[] }>
  rotations: { proxy_id: number; debut: number; fin: number | null; de: string | null; a: string | null; ok?: boolean }[]
  liste: { id: number; username: string; etat: string; repos_jusqu: string | null; proxy_id: number | null; proxy_nom: string | null; aujourdhui: number }[]
  proxys: { id: number; nom: string; ip: string | null; pays: string | null; etat: string }[]
  tournee: { en_cours: boolean; total: number; faits: number; restants: number; fin_estimee: string | null; debut: string | null; lance_par: string | null; heures_calmes: boolean; pause?: boolean }
  historique_rotations?: {
    id: number
    proxy_id: number | null
    proxy_nom: string | null
    debut: string
    fin: string | null
    de: string | null
    a: string | null
    ok: boolean | null
    cause: string | null
  }[]
}

export const COULEURS: Record<Etat, string> = {
  releve: "#1D9E75",
  pause: "#888780",
  rotation: "#7F77DD",
  repos: "#BA7517",
  connexion: "#378ADD",
  erreur: "#E24B4A",
  attente: "#5F5E5A",
  calme: "#5F5E5A",
}
const NOMS: Record<Etat, string> = {
  releve: "relève",
  pause: "pause",
  rotation: "rotation d'IP",
  repos: "repos (freiné)",
  connexion: "connexion",
  erreur: "erreur",
  attente: "attente",
  calme: "heures calmes",
}
const FENETRE = 10 * 60 // secondes affichées

function duree(s: number) {
  if (s < 60) return `${Math.max(0, Math.ceil(s))} s`
  if (s < 3600) return `${Math.ceil(s / 60)} min`
  return `${Math.floor(s / 3600)} h ${String(Math.round((s % 3600) / 60)).padStart(2, "0")}`
}

/** Le texte de l'état actuel, en grand, et sa ligne d'explication. */
function texteEtat(a: Segment | undefined, maintenant: number, etatCompte: string): { titre: string; detail: string; reste: number | null; total: number | null } {
  if (!a) {
    if (etatCompte === "code_demande") return { titre: "Code demandé", detail: "Instagram attend un code", reste: null, total: null }
    if (etatCompte === "refuse") return { titre: "Mot de passe refusé", detail: "à corriger dans Administration", reste: null, total: null }
    return { titre: "En attente", detail: "pas encore démarré", reste: null, total: null }
  }
  const reste = a.fin_prevue ? a.fin_prevue - maintenant : null
  const total = a.fin_prevue ? a.fin_prevue - a.debut : null
  switch (a.etat) {
    case "releve":
      return { titre: `Relève @${a.compte}`, detail: `publications et abonnés · depuis ${duree(maintenant - a.debut)}`, reste, total }
    case "pause":
      return { titre: "Pause", detail: reste != null ? `prochain compte dans ${duree(reste)}` : "entre deux comptes", reste, total }
    case "rotation":
      return { titre: "Rotation d'IP", detail: `le proxy change d'adresse · ${duree(maintenant - a.debut)}`, reste: null, total: null }
    case "repos":
      return { titre: "Au repos", detail: `${a.detail ?? "freiné par Instagram"} · reprend dans ${duree(reste ?? 0)}`, reste, total }
    case "connexion":
      return { titre: "Connexion…", detail: `à Instagram · ${duree(maintenant - a.debut)}`, reste: null, total: null }
    case "erreur":
      return { titre: "Erreur", detail: `${a.compte ? `@${a.compte} · ` : ""}${a.detail ?? ""}`, reste: null, total: null }
    case "calme":
      return { titre: "Heures calmes", detail: "aucun relevé pour l'instant", reste: null, total: null }
    default:
      return { titre: "En attente", detail: a.detail ?? "rien à relever pour l'instant", reste: null, total: null }
  }
}

export function Direct({ d }: { d: DonneesDirect }) {
  // Horloge locale calée sur celle du serveur, pour que tout avance chaque seconde
  const [decalage] = useState(() => d.maintenant * 1000 - Date.now())
  const [, setTic] = useState(0)
  const [largeur, setLargeur] = useState(800)
  const boite = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const id = setInterval(() => setTic((t) => t + 1), 1000)
    return () => clearInterval(id)
  }, [])
  useEffect(() => {
    if (!boite.current) return
    const obs = new ResizeObserver(([e]) => setLargeur(Math.max(320, Math.round(e.contentRect.width))))
    obs.observe(boite.current)
    return () => obs.disconnect()
  }, [])
  const maintenant = (Date.now() + decalage) / 1000

  const W = largeur
  const X0 = 120
  const L = 34
  const x = (t: number) => X0 + ((t - (maintenant - FENETRE)) / FENETRE) * (W - X0)
  const proxysUtiles = d.proxys
  const hauteur = (d.liste.length + proxysUtiles.length) * L + 34

  return (
    <div className="flex flex-col gap-4">
      {/* Une carte par relecteur */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
        {d.liste.map((r) => {
          const a = d.relecteurs[String(r.id)]?.actuel
          const t = texteEtat(a, maintenant, r.etat)
          const couleur = a ? COULEURS[a.etat] : "#888780"
          const vivant = a && (a.etat === "releve" || a.etat === "connexion" || a.etat === "rotation")
          const avance = t.total && t.reste != null ? Math.min(100, Math.max(0, 100 - (t.reste / t.total) * 100)) : a?.etat === "releve" ? 60 : 100
          return (
            <div key={r.id} className="flex flex-col gap-1 panneau p-4">
              <div className="flex items-center gap-2 text-sm">
                <span className="font-medium">@{r.username}</span>
                <span className="ml-auto text-xs text-muted-foreground">{r.proxy_nom ?? "sans proxy"}</span>
              </div>
              <div className="mt-1 flex items-center gap-2 text-base font-semibold" style={{ color: couleur }}>
                <span className={cn("size-2 rounded-full", vivant && "animate-pulse")} style={{ background: couleur }} />
                <span className="truncate">{t.titre}</span>
              </div>
              <div className="truncate text-xs text-muted-foreground">{t.detail}</div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
                <div className={cn("h-1.5 rounded-full transition-all duration-1000 ease-linear", vivant && !t.total && "animate-pulse")} style={{ width: `${avance}%`, background: couleur }} />
              </div>
              <div className="text-xs text-muted-foreground">{r.aujourdhui} relevé(s) aujourd'hui</div>
            </div>
          )
        })}
      </div>

      {/* Les pistes */}
      <section className="panneau p-4">
        <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="text-sm font-medium">Ce qui s'est passé (10 dernières minutes)</h3>
          <span className="flex-1" />
          {(["releve", "pause", "rotation", "repos", "connexion", "erreur"] as Etat[]).map((e) => (
            <span key={e} className="flex items-center gap-1 text-xs text-muted-foreground">
              <span className="size-2.5 rounded-sm" style={{ background: COULEURS[e], opacity: e === "pause" ? 0.5 : 1 }} />
              {NOMS[e]}
            </span>
          ))}
        </div>
        <div ref={boite} className="w-full">
          <svg viewBox={`0 0 ${W} ${hauteur}`} width={W} height={hauteur} role="img" aria-label="Pistes d'états des relecteurs et des proxys">
            {d.liste.map((r, i) => {
              const y = i * L + 4
              const info = d.relecteurs[String(r.id)]
              const segs = info ? [...info.segments, { ...info.actuel, fin: maintenant }] : []
              return (
                <g key={r.id}>
                  <text x={0} y={y + 16} fontSize="12" fill="currentColor">
                    @{r.username}
                  </text>
                  <rect x={X0} y={y + 3} width={W - X0} height={20} rx={4} className="fill-muted" opacity={0.4} />
                  {segs.map((s, j) => {
                    if (s.etat === "attente" || s.etat === "calme") return null
                    const x1 = Math.max(X0, x(s.debut))
                    const x2 = Math.min(W, x(s.fin ?? maintenant))
                    if (x2 <= X0 || x2 - x1 < 0.5) return null
                    const w = Math.max(s.etat === "erreur" ? 3 : 1.5, x2 - x1 - 1)
                    const texte = s.etat === "releve" ? `@${s.compte}` : s.etat === "repos" ? "repos" : s.etat === "rotation" ? "rotation IP" : s.etat === "connexion" ? "connexion" : ""
                    return (
                      <g key={j}>
                        <rect x={x1} y={y + 4} width={w} height={18} rx={3} fill={COULEURS[s.etat]} opacity={s.etat === "pause" ? 0.4 : 0.9}>
                          <title>
                            {NOMS[s.etat]}
                            {s.compte ? ` @${s.compte}` : ""}
                            {s.detail ? ` · ${s.detail}` : ""} · {heure(new Date(s.debut * 1000))}
                          </title>
                        </rect>
                        {texte && w > texte.length * 6 + 8 && (
                          <text x={x1 + 4} y={y + 17} fontSize="10" fill="#fff" pointerEvents="none">
                            {texte}
                          </text>
                        )}
                      </g>
                    )
                  })}
                </g>
              )
            })}
            {proxysUtiles.length > 0 && <line x1={0} x2={W} y1={d.liste.length * L + 2} y2={d.liste.length * L + 2} stroke="var(--border)" strokeWidth={0.5} />}
            {proxysUtiles.map((p, i) => {
              const y = (d.liste.length + i) * L + 8
              const rots = d.rotations.filter((r) => r.proxy_id === p.id)
              return (
                <g key={p.id}>
                  <text x={0} y={y + 12} fontSize="11" className="fill-muted-foreground">
                    {p.nom}
                  </text>
                  <text x={0} y={y + 24} fontSize="9" className="fill-muted-foreground">
                    {p.etat === "rotation" ? "changement d'IP…" : `${p.ip ?? "?"}${p.pays ? ` · ${p.pays}` : ""}`}
                  </text>
                  <rect x={X0} y={y + 3} width={W - X0} height={20} rx={4} className="fill-muted" opacity={0.4} />
                  {rots.map((r, j) => {
                    const x1 = Math.max(X0, x(r.debut))
                    const x2 = Math.min(W, x(r.fin ?? maintenant))
                    if (x2 <= X0) return null
                    const w = Math.max(6, x2 - x1)
                    return (
                      <g key={j}>
                        <rect x={x1} y={y + 4} width={w} height={18} rx={3} fill={r.ok === false ? COULEURS.erreur : COULEURS.rotation} className={r.fin ? "" : "animate-pulse"}>
                          <title>
                            Changement d'IP {r.de ?? "?"} → {r.a ?? (r.fin ? "échec" : "en cours")} · {heure(new Date(r.debut * 1000))}
                          </title>
                        </rect>
                        {x1 + w + 170 < W ? (
                          <text x={x1 + w + 5} y={y + 17} fontSize="10" fill={COULEURS.rotation}>
                            {r.de ?? "?"} → {r.a ?? (r.fin ? "échec" : "…")}
                          </text>
                        ) : (
                          x1 - 175 > X0 && (
                            <text x={x1 - 5} y={y + 17} fontSize="10" textAnchor="end" fill={COULEURS.rotation}>
                              {r.de ?? "?"} → {r.a ?? (r.fin ? "échec" : "…")}
                            </text>
                          )
                        )}
                      </g>
                    )
                  })}
                </g>
              )
            })}
            {[10, 5, 0].map((m) => (
              <text
                key={m}
                x={x(maintenant - m * 60)}
                y={hauteur - 4}
                fontSize="10"
                textAnchor={m === 0 ? "end" : m === 10 ? "start" : "middle"}
                className="fill-muted-foreground"
              >
                {m ? `-${m} min` : "maintenant"}
              </text>
            ))}
            <line x1={W - 1} x2={W - 1} y1={2} y2={hauteur - 16} stroke={COULEURS.releve} strokeWidth={1.5} />
          </svg>
        </div>
      </section>
    </div>
  )
}
