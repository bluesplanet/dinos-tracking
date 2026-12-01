const nombreFr = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 })
const compactFr = new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 1 })

export const nombre = (v: number | null | undefined) => (v == null ? "–" : nombreFr.format(v))
export const compact = (v: number | null | undefined) => (v == null ? "–" : compactFr.format(v))
export const signe = (v: number | null | undefined) =>
  v == null ? "–" : (v > 0 ? "+" : "") + nombreFr.format(v)

// Fuseau horaire du site (réglé dans Contrôle), donné par /moi : toutes les heures l'utilisent
let fuseauSite = "Europe/Paris"
export function definirFuseau(f: string | null | undefined) {
  if (f) fuseauSite = f
}
export const fuseau = () => fuseauSite

export const dateHeure = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("fr-FR", { timeZone: fuseauSite, dateStyle: "short", timeStyle: "short" }) : "jamais"

/** « 21:05 » dans le fuseau du site */
export const heure = (d: string | Date | null | undefined) =>
  d ? new Date(d).toLocaleTimeString("fr-FR", { timeZone: fuseauSite, hour: "2-digit", minute: "2-digit" }) : "–"

/** « UTC+1 » : décalage actuel du fuseau du site */
export function decalage(f: string = fuseauSite): string {
  const partie = new Intl.DateTimeFormat("en-US", { timeZone: f, timeZoneName: "shortOffset" })
    .formatToParts(new Date())
    .find((p) => p.type === "timeZoneName")
  return (partie?.value ?? "GMT").replace("GMT", "UTC") || "UTC"
}

// "2026-11-23" -> "23/11"
export const jourCourt = (jour: string) => `${jour.slice(8, 10)}/${jour.slice(5, 7)}`

// Moyennes : arrondies à l'unité ("246 906" plutôt que "246 905,8")
export const entier = (v: number | null | undefined) => (v == null ? "–" : nombreFr.format(Math.round(v)))

/** « à l'instant », « il y a 5 min », « il y a 2 h », « hier », « il y a 3 j », « il y a 2 sem. », « il y a 4 mois » */
export function ilYa(iso: string | null | undefined): string {
  if (!iso) return "jamais"
  const secondes = (Date.now() - new Date(iso).getTime()) / 1000
  if (secondes < 60) return "à l'instant"
  const minutes = secondes / 60
  if (minutes < 60) return `il y a ${Math.floor(minutes)} min`
  const heures = minutes / 60
  if (heures < 24) return `il y a ${Math.floor(heures)} h`
  const jours = heures / 24
  if (jours < 2) return "hier"
  if (jours < 14) return `il y a ${Math.floor(jours)} j`
  if (jours < 60) return `il y a ${Math.floor(jours / 7)} sem.`
  if (jours < 730) return `il y a ${Math.floor(jours / 30)} mois`
  return `il y a ${Math.floor(jours / 365)} ans`
}

export const pourcent = (v: number | null | undefined) =>
  v == null ? "–" : `${v > 0 ? "+" : ""}${nombreFr.format(v)} %`
