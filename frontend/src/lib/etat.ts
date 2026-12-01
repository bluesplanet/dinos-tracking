// État d'un compte, montré par la couleur du tour de sa photo.
export type Anneau = "vert" | "rouge" | "orange" | "gris"

const JOURS_INACTIF = 7

/** rouge : relevé raté ou perte d'abonnés · orange : pas de post depuis 7 j · vert : gagne · gris : stable / pas relevé */
export function etatCompte(c: { derniere_erreur: string | null; gain_pct: number | null; dernier_post: string | null; dernier_releve?: string | null }): Anneau {
  if (c.derniere_erreur) return "rouge"
  if (c.gain_pct != null && c.gain_pct < 0) return "rouge"
  const ancien = !c.dernier_post || new Date(c.dernier_post).getTime() < Date.now() - JOURS_INACTIF * 864e5
  if (ancien && c.dernier_releve !== null) return "orange"
  if (c.gain_pct != null && c.gain_pct > 0) return "vert"
  return "gris"
}

export const TEXTE_ETAT: Record<Anneau, string> = {
  vert: "Gagne des abonnés",
  rouge: "Perd des abonnés ou relevé raté",
  orange: "Pas de post depuis 7 jours",
  gris: "Stable ou pas encore relevé",
}
