// Préférences de chacun, gardées sur cet ordinateur (localStorage) : thème, taille du texte,
// démarrage, liste des comptes, alertes masquées dans la cloche...

export type Theme = "sombre" | "clair"
export type Style = "aurore" | "classique"
export type Taille = "normale" | "grande"

export const CLES = {
  theme: "dinos-tracking-theme",
  style: "dinos-tracking-style",
  taille: "dinos-tracking-taille",
  vueDemarrage: "dinos-tracking-vue-demarrage",
  filtreDefaut: "dinos-tracking-filtre-defaut",
  tri: "dinos-tracking-tri",
  listeReduite: "dinos-tracking-liste-reduite",
  periodeDefaut: "dinos-tracking-periode-defaut",
  globaleMes: "dinos-tracking-globale-mes",
  triNotifications: "dinos-tracking-tri-notifications",
}
const cleMasquees = (moiId: number) => `dinos-tracking-alertes-masquees-${moiId}`

export const theme = (): Theme => (localStorage.getItem(CLES.theme) as Theme) || "sombre"
export const taille = (): Taille => (localStorage.getItem(CLES.taille) as Taille) || "normale"
export const style = (): Style => (localStorage.getItem(CLES.style) === "classique" ? "classique" : "aurore")

/** Applique le thème et la taille du texte à la page (au démarrage et à chaque changement). */
export function appliquerApparence() {
  document.documentElement.classList.toggle("dark", theme() === "sombre")
  document.documentElement.classList.toggle("style-aurore", style() === "aurore")
  document.documentElement.style.fontSize = taille() === "grande" ? "112.5%" : ""
}

export function alertesMasquees(moiId: number): number[] {
  try {
    return JSON.parse(localStorage.getItem(cleMasquees(moiId)) || "[]")
  } catch {
    return []
  }
}
export function masquerAlertes(moiId: number, ids: number[]) {
  localStorage.setItem(cleMasquees(moiId), JSON.stringify(ids))
  window.dispatchEvent(new Event("dinos-tracking-preferences"))
}

/** Remet toutes les préférences de cet ordinateur par défaut (sans déconnecter). */
export function toutRemettre(moiId: number) {
  for (const cle of Object.values(CLES)) localStorage.removeItem(cle)
  localStorage.removeItem(cleMasquees(moiId))
  localStorage.removeItem(`dinos-tracking-vus-${moiId}`)
  localStorage.removeItem(`dinos-tracking-etats-vus-${moiId}`)
  appliquerApparence()
}
