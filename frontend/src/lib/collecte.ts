// Types et calculs de la collecte : comptes relecteurs, proxys, estimation du débit.

export type EtatRelecteur = "nouveau" | "connexion" | "connecte" | "code_demande" | "refuse" | "repos" | "erreur"

export type Relecteur = {
  id: number
  username: string
  a_totp: boolean
  proxy_id: number | null
  proxy_nom: string | null
  proxy_auto: boolean
  actif: boolean
  etat: EtatRelecteur
  derniere_erreur: string | null
  repos_jusqu: string | null
  connecte_le: string | null
  code_demande_le: string | null
  ajoute_par: string | null
  via_lien: boolean
  releves_24h: number
  erreurs_24h: number
  en_service: boolean
}

export type Proxy = {
  id: number
  nom: string
  hote: string
  port: number
  identifiant: string | null
  type: "http" | "socks5"
  a_mot_de_passe: boolean
  a_rotation: boolean
  max_comptes: number
  ip: string | null
  pays: string | null
  operateur: string | null
  ip_le: string | null
  etat: "nouveau" | "ok" | "test" | "rotation" | "erreur"
  derniere_erreur: string | null
  comptes: string[]
}

export type ReglagesCollecte = {
  pause_entre_comptes: [number, number]
  publications_par_releve: number
  premier_releve_max: number
  relecteurs_simultanes: number
  par_proxy_simultanes: number
  sans_proxy_simultanes: number
  decalage_depart: number
  rotation_auto: boolean
  rotation_minutes: number
  relire_jours: number
  releves_max_jour: number
  repos_si_bloque: number
  essais_max: number
}

export type StatsCollecte = {
  duree_moyenne: number
  duree_mesuree: boolean
  derniere_heure: { ok: number; ko: number }
  dernieres_24h: { ok: number; ko: number }
  par_heure: { heure: string; ok: number; ko: number }[]
  relecteurs: { id: number; proxy_id: number | null; utilisable: boolean }[]
  nb_comptes: number
  en_service: number
}

export type EtatFile = {
  en_cours: boolean
  total: number
  faits: number
  restants: number
  en_service: number
  relecteurs_prets: number
  lance_par: string | null
  debut: string | null
  fin: string | null
}

export type Estimation = {
  simultanes: number
  limite: string
  parHeure: number
  minutesTournee: number | null
  cycle: number
}

/** Combien de comptes par heure avec ces réglages et ces relecteurs (même calcul que le serveur). */
export function estimer(stats: StatsCollecte, r: ReglagesCollecte): Estimation {
  const groupes = new Map<number | null, number>()
  for (const x of stats.relecteurs) if (x.utilisable) groupes.set(x.proxy_id, (groupes.get(x.proxy_id) ?? 0) + 1)
  let possibles = 0
  let parLimiteProxy = false
  for (const [pid, n] of groupes) {
    const limite = pid === null ? r.sans_proxy_simultanes : r.par_proxy_simultanes
    if (n > limite) parLimiteProxy = true
    possibles += Math.min(n, limite)
  }
  const simultanes = Math.min(possibles, r.relecteurs_simultanes)
  const nbRelecteurs = [...groupes.values()].reduce((a, b) => a + b, 0)
  const limite =
    nbRelecteurs === 0
      ? "aucun compte relecteur"
      : possibles > r.relecteurs_simultanes
        ? "la limite au total"
        : parLimiteProxy
          ? "la limite par proxy"
          : "le nombre de comptes relecteurs"
  const cycle = stats.duree_moyenne + (r.pause_entre_comptes[0] + r.pause_entre_comptes[1]) / 2
  const parHeure = simultanes > 0 ? (simultanes * 3600) / cycle : 0
  return { simultanes, limite, parHeure, minutesTournee: parHeure > 0 ? (stats.nb_comptes / parHeure) * 60 : null, cycle }
}

export function duree(minutes: number | null): string {
  if (minutes === null) return "—"
  if (minutes < 1) return "moins d'1 min"
  if (minutes < 60) return `${Math.round(minutes)} min`
  const h = Math.floor(minutes / 60)
  const m = Math.round(minutes % 60)
  return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`
}

export const ETATS_RELECTEUR: Record<EtatRelecteur, { texte: string; couleur: string }> = {
  nouveau: { texte: "En attente", couleur: "bg-muted text-muted-foreground" },
  connexion: { texte: "Connexion…", couleur: "bg-sky-500/15 text-sky-300" },
  connecte: { texte: "Connecté", couleur: "bg-emerald-500/15 text-emerald-300" },
  code_demande: { texte: "Code demandé", couleur: "bg-amber-500/15 text-amber-300" },
  refuse: { texte: "Mot de passe refusé", couleur: "bg-red-500/15 text-red-400" },
  repos: { texte: "Au repos", couleur: "bg-amber-500/15 text-amber-300" },
  erreur: { texte: "Erreur", couleur: "bg-red-500/15 text-red-400" },
}

export const ETATS_PROXY: Record<Proxy["etat"], { texte: string; couleur: string }> = {
  nouveau: { texte: "Pas testé", couleur: "bg-muted text-muted-foreground" },
  ok: { texte: "OK", couleur: "bg-emerald-500/15 text-emerald-300" },
  test: { texte: "Test…", couleur: "bg-sky-500/15 text-sky-300" },
  rotation: { texte: "Changement d'IP…", couleur: "bg-amber-500/15 text-amber-300" },
  erreur: { texte: "Ne répond pas", couleur: "bg-red-500/15 text-red-400" },
}
