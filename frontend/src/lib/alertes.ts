// Alertes personnalisées et notifications.

export type TypeAlerte = "sans_pub" | "creneau" | "nouvelle_pub" | "vues_baisse" | "releve_rate" | "prive" | "va_min" | "texte_requis" | "decolle" | "sans_story"
export type ChampTexte = "username" | "nom" | "biographie" | "lien_externe"
export type RoleAlerte = "dev" | "admin" | "tl" | "va"

export type Alerte = {
  id: number
  nom: string
  type: TypeAlerte
  params: {
    jours?: number
    pct?: number
    debut?: string
    fin?: string
    jours_semaine?: number[]
    minimum?: number
    textes?: string[]
    mode?: "un" | "tous"
    champs?: ChampTexte[]
    vues?: number
    heures?: number
    delai?: number
    intervalle?: number
    relances?: number
  }
  couleur: string
  roles: RoleAlerte[]
  cible: { type: "tous" | "equipes" | "comptes" | "va"; ids?: number[] }
  actif: boolean
  aujourdhui: number
  serveur_id: number | null
  serveur_nom?: string | null
  modifiable?: boolean
}

export type Notification = {
  id: number
  message: string
  cree_le: string
  compte_id: number | null
  username: string | null
  photo: string | null
  alerte_id: number
  alerte_nom: string
  couleur: string
  type: TypeAlerte
  va: string | null
  lu: boolean
}

export const TYPES_ALERTE: { v: TypeAlerte; texte: string; aide: string }[] = [
  { v: "sans_pub", texte: "Pas de pub depuis X jours", aide: "Aucune publication depuis le nombre de jours choisi." },
  { v: "creneau", texte: "Pas de pub dans un créneau", aide: "Prévient à la fin du créneau si le compte n'a rien publié pendant." },
  { v: "nouvelle_pub", texte: "Nouvelle pub publiée", aide: "Prévient dès qu'un relevé trouve une nouvelle publication." },
  { v: "vues_baisse", texte: "Perte de vues", aide: "Vues des posts de 3 à 10 jours (médiane) en baisse de X % par rapport aux posts des semaines d'avant. Il faut au moins 3 posts de chaque côté." },
  { v: "releve_rate", texte: "Relevé raté", aide: "Le dernier relevé du compte n'a pas marché." },
  { v: "prive", texte: "Compte privé", aide: "Le compte est passé en privé." },
  { v: "sans_story", texte: "Pas de story depuis X heures", aide: "Une story reste 24 h en ligne : à 24 h, l'alerte part dès qu'il n'y a plus aucune story. Vérifié à chaque relevé." },
  { v: "decolle", texte: "Pub qui décolle", aide: "Une pub (reel ou vidéo) fait N vues en moins de X heures : on prévient et on relève le compte de nouveau, plusieurs fois." },
  { v: "va_min", texte: "Comptes minimum par VA", aide: "Un VA a moins de comptes suivis que le minimum choisi." },
  { v: "texte_requis", texte: "Compte ajouté sans le texte requis", aide: "À chaque ajout de compte : son nom, sa bio ou son lien doit contenir un des textes choisis. Le compte est quand même ajouté." },
]

export const CHAMPS_TEXTE: { v: ChampTexte; texte: string }[] = [
  { v: "username", texte: "Nom d'utilisateur" },
  { v: "nom", texte: "Nom" },
  { v: "biographie", texte: "Bio" },
  { v: "lien_externe", texte: "Lien" },
]

export const ROLES_ALERTE: { v: RoleAlerte; texte: string }[] = [
  { v: "tl", texte: "TL" },
  { v: "admin", texte: "Admin" },
  { v: "dev", texte: "Dev" },
  { v: "va", texte: "VA" },
]

export const COULEURS_ALERTE = ["#E24B4A", "#BA7517", "#639922", "#378ADD", "#7F77DD", "#D4537E", "#888780"]
export const JOURS = ["L", "M", "M", "J", "V", "S", "D"]

/** Le réglage de l'alerte en quelques mots : « depuis 1 jour », « entre 20:00 et 21:00 · lun-ven »... */
export function resumeAlerte(a: Pick<Alerte, "type" | "params">): string {
  const p = a.params
  switch (a.type) {
    case "sans_pub":
      return `depuis ${p.jours ?? 1} jour${(p.jours ?? 1) > 1 ? "s" : ""}`
    case "creneau": {
      const j = p.jours_semaine ?? [0, 1, 2, 3, 4, 5, 6]
      const jours = j.length === 7 ? "tous les jours" : j.join() === "0,1,2,3,4" ? "lun-ven" : j.map((x) => JOURS[x]).join(" ")
      return `entre ${p.debut} et ${p.fin} · ${jours}`
    }
    case "nouvelle_pub":
      return "dès qu'une pub est trouvée"
    case "vues_baisse":
      return `plus de ${p.pct ?? 40} % de vues en moins`
    case "releve_rate":
      return "dernier relevé en erreur"
    case "prive":
      return "passé en privé"
    case "sans_story":
      return (p.heures ?? 24) >= 24 ? "aucune story en ligne" : `pas de story depuis ${p.heures} h`
    case "decolle": {
      const v = new Intl.NumberFormat("fr-FR").format(p.vues ?? 10000)
      const r = p.relances ?? 0
      return `${v} vues en ${p.heures ?? 3} h` + (r ? ` · relevé dans ${p.delai ?? 30} min, puis toutes les ${p.intervalle ?? 30} min (${r} fois)` : " · sans relance")
    }
    case "va_min":
      return `moins de ${p.minimum ?? 5} comptes par VA`
    case "texte_requis": {
      const t = (p.textes ?? []).map((x) => `« ${x} »`)
      return `ajout sans ${t.join(p.mode === "tous" ? " et " : " ou ") || "texte"}`
    }
  }
}
