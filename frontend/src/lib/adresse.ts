// Adresses des pages (/comptes, /comptes/@nom, /moniteur, /administration/proxys...) :
// liens partageables, boutons « retour / suivant » du navigateur, F5 garde la page.
import { useSyncExternalStore } from "react"

export type Vue =
  | "comptes"
  | "globale"
  | "moniteur"
  | "performances"
  | "equipe"
  | "utilisateurs"
  | "serveurs"
  | "controle"
  | "corbeille"
  | "administration"
  | "parametres"

export const CHEMINS: Record<Vue, string> = {
  comptes: "/comptes",
  globale: "/vue-globale",
  moniteur: "/moniteur",
  performances: "/performances",
  equipe: "/equipe",
  utilisateurs: "/utilisateurs",
  serveurs: "/serveurs",
  controle: "/controle",
  corbeille: "/corbeille",
  administration: "/administration",
  parametres: "/parametres",
}

const PAR_CHEMIN = Object.fromEntries(Object.entries(CHEMINS).map(([v, c]) => [c.slice(1), v as Vue])) as Record<string, Vue>
const EVENEMENT = "adresse-changee"

function abonner(f: () => void) {
  window.addEventListener("popstate", f)
  window.addEventListener(EVENEMENT, f)
  return () => {
    window.removeEventListener("popstate", f)
    window.removeEventListener(EVENEMENT, f)
  }
}

/** Le chemin actuel (se met à jour quand on navigue ou qu'on fait « retour »). */
export function useChemin(): string {
  return useSyncExternalStore(abonner, () => location.pathname)
}

/** Va à une adresse. `remplacer` : sans créer d'entrée dans l'historique (choix automatique). */
export function naviguer(chemin: string, remplacer = false) {
  if (chemin === location.pathname) return
  if (remplacer) history.replaceState(null, "", chemin)
  else history.pushState(null, "", chemin)
  window.dispatchEvent(new Event(EVENEMENT))
}

export type Adresse = { vue: Vue | null; compte: string | null; morceaux: string[] }

/** « /comptes/@nom.compte » -> { vue: "comptes", compte: "nom.compte" } ; « /administration/proxys » -> morceaux. */
export function lireChemin(chemin: string): Adresse {
  const morceaux = chemin
    .split("/")
    .filter(Boolean)
    .map((m) => {
      try {
        return decodeURIComponent(m)
      } catch {
        return m
      }
    })
  const vue = PAR_CHEMIN[morceaux[0] ?? ""] ?? null
  const compte = vue === "comptes" && morceaux[1]?.startsWith("@") ? morceaux[1].slice(1).toLowerCase() : null
  return { vue, compte, morceaux: morceaux.slice(1) }
}

export const cheminCompte = (username: string) => `/comptes/@${encodeURIComponent(username)}`
