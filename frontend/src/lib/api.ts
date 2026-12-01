import { BASE_API } from "./auth"

let jeton: string | null = null
let serveursChoisis: number[] = []

export function definirJeton(t: string | null) {
  jeton = t
}
export const jetonActuel = () => jeton

/** Les serveurs sélectionnés en haut de page, envoyés à chaque requête (vide = tous). */
export function definirServeurs(ids: number[]) {
  serveursChoisis = ids
}

// Mode « Voir comme » (développeurs) : id de la personne regardée, gardé pour l'onglet
const CLE_VOIR_COMME = "dinos-tracking-voir-comme"
export const voirComme = (): string | null => sessionStorage.getItem(CLE_VOIR_COMME)
export function definirVoirComme(id: number | null) {
  if (id === null) sessionStorage.removeItem(CLE_VOIR_COMME)
  else sessionStorage.setItem(CLE_VOIR_COMME, String(id))
}

export class ErreurApi extends Error {
  statut: number
  constructor(message: string, statut: number) {
    super(message)
    this.statut = statut
  }
}

export async function api<T>(chemin: string, options: { methode?: string; corps?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${jeton}` }
  if (serveursChoisis.length) headers["X-Serveurs"] = serveursChoisis.join(",")
  if (voirComme()) headers["X-Voir-Comme"] = voirComme()!
  if (options.corps !== undefined) headers["Content-Type"] = "application/json"
  const reponse = await fetch(BASE_API + chemin, {
    method: options.methode ?? "GET",
    headers,
    body: options.corps !== undefined ? JSON.stringify(options.corps) : undefined,
  })
  const donnees = await reponse.json().catch(() => null)
  if (!reponse.ok) {
    const detail = donnees?.detail
    const message = typeof detail === "string" ? detail : detail ? "Données invalides" : `Erreur ${reponse.status}`
    if (reponse.status === 403 && reponse.headers.get("X-Acces") === "refuse") {
      window.dispatchEvent(new CustomEvent("acces-retire", { detail: message }))
    }
    throw new ErreurApi(message, reponse.status)
  }
  return donnees as T
}
