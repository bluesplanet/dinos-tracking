// Formes des données renvoyées par le backend (backend/App/Api/routes.py)

export type Role = "admin" | "tl" | "utilisateur"

// Un serveur Discord auquel la personne connectée a accès, avec son rôle dessus
export type ServeurAcces = {
  id: number
  guild_id: string
  nom: string | null
  role: Role
  groupe_id: number | null
  groupe_nom: string | null
}

export type Moi = {
  fuseau?: string
  id: number
  discord_id: string
  username: string | null
  nom: string | null
  developpeur: boolean
  avatar?: string | null // hash de la photo Discord
  serveurs: ServeurAcces[]
  vu_par?: { id: number; nom: string | null } // présent en mode « Voir comme »
}

// Une personne du site (liste « Voir comme »)
export type Personne = {
  id: number
  discord_id: string
  username: string | null
  nom: string | null
  derniere_connexion: string | null
  developpeur: boolean
  nb_comptes: number
  serveurs: { serveur_id: number; serveur_nom: string | null; guild_id: string; role: Role; groupe_nom: string | null }[]
}

// Un serveur Discord de la personne connectée (pour l'ajouter en un clic)
export type ServeurDiscord = { guild_id: string; nom: string | null; deja_ajoute: boolean }

// Un compte Instagram suivi sur un serveur
export type Suivi = {
  id: number
  serveur_id: number
  serveur_nom: string | null
  actif: boolean
  ajoute_le: string
  proprietaire_id: number | null
  proprietaire_nom: string | null
  proprietaire_username: string | null
  compte_id: number
  username: string
  nom: string | null
  prive: boolean | null
  dernier_releve: string | null
  abonnes: number | null
}

// Une personne sur un serveur
export type Membre = {
  id: number
  discord_id: string
  username: string | null
  nom: string | null
  derniere_connexion: string | null
  role: Role
  groupe_id: number | null
  groupe_nom: string | null
  actif: boolean
  rejoint_le: string
  nb_comptes: number
  developpeur: boolean
  dev_fixe?: boolean
  banni_le?: string | null
}

export type Groupe = {
  id: number
  serveur_id: number
  nom: string
  cree_le: string
  nb_membres: number
  tls: string | null
}

// Un serveur dans la liste du développeur
export type Serveur = {
  id: number
  guild_id: string
  nom: string | null
  actif: boolean
  ajoute_le: string
  nb_membres: number
  nb_suivis: number
  nb_equipes: number
  nb_alertes: number
  nb_admins: number
  nb_tl: number
  dernier_releve: string | null
  un_admin_id: number | null
}




export type EtatReleve = {
  en_cours: boolean
  pause?: boolean
  debut: string | null
  fin: string | null
  erreur: string | null
  resultats: { username: string; abonnes?: number; publications_lues?: number; erreur?: string }[]
  lance_par: string | null
  lance_par_id: number | null
  total: number
  faits: number
  restants: number
  en_service: number
  relecteurs_prets: number
  fin_estimee: string | null
  heures_calmes: boolean
}


// Vue « Comptes » : un compte dans la liste du côté gauche (GET /vue/comptes)
export type CompteListe = {
  compte_id: number
  username: string
  nom: string | null
  photo: string | null
  demo: boolean
  dernier_releve: string | null
  derniere_erreur: string | null
  suivi_id: number
  serveur_id: number
  proprietaire_id: number | null
  proprietaire_nom: string | null
  proprietaire_username: string | null
  abonnes: number | null
  gain: number | null
  gain_pct: number | null
  vues_total: number
  dernier_post: string | null
  favori: boolean
  urgent: string | null
}

export type PublicationFiche = {
  pk: string
  code: string
  type: string
  publie_le: string
  legende: string | null
  vues: number | null
  likes: number | null
  commentaires: number | null
  miniature: string | null
  lien: string
}

// Vue « Comptes » : la fiche d'un compte (GET /comptes/{u}/fiche)
export type FicheCompte = {
  stories_actives: number | null
  derniere_story: string | null
  stories_le: string | null
  username: string
  nom: string | null
  photo: string | null
  demo: boolean
  prive: boolean | null
  dernier_releve: string | null
  cree_le?: string | null
  derniere_erreur: string | null
  suivis: {
    id: number
    serveur_id: number
    serveur_nom: string | null
    proprietaire_id: number | null
    proprietaire_nom: string | null
    proprietaire_username: string | null
    actif: boolean
    retire_le: string | null
    motif: string | null
  }[]
  favori: boolean
  abonnes: number | null
  gain: number | null
  gain_pct: number | null
  vues_total: number
  urgent: string | null
  vues_par_jour: { jour: string; vues: number; posts: number }[]
  publications: PublicationFiche[]
}

// Vue globale (GET /vue/globale)
export type VueGlobale = {
  jours: number
  kpi: {
    vues: number
    vues_evolution: number | null
    abonnes: number
    gain: number
    posts: number
    posts_par_jour: number
    comptes: number
    personnes: number
    urgents: number
  }
  vues_par_jour: { jour: string; vues: number }[]
  abonnes_par_jour: { jour: string; abonnes: number }[]
  top_publications: (PublicationFiche & { username: string; photo: string | null })[]
  top_comptes: { jour: TopCompte[]; semaine: TopCompte[] }
  croissances: { username: string; photo: string | null; gain_pct: number; gain: number }[]
}
export type TopCompte = { username: string; photo: string | null; vues: number }

// Petite fenêtre d'un propriétaire (GET /personnes/{id})
export type FichePersonne = {
  id: number
  discord_id: string
  username: string | null
  nom: string | null
  derniere_connexion: string | null
  roles: { serveur_nom: string | null; role: Role; groupe_nom: string | null; tls: string | null }[]
  comptes: CompteListe[]
  kpi: { comptes: number; vues_periode: number; abonnes: number; gain: number }
}
