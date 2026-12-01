import type { Role, ServeurAcces } from "./types"

export const nomUtilisateur = (u: { nom: string | null; username: string | null } | null | undefined) =>
  u ? u.nom || u.username || "Sans nom" : "Personne"

export const NOMS_ROLES: Record<Role, string> = { admin: "Admin", tl: "TL", utilisateur: "Utilisateur" }

export const nomServeur = (s: Pick<ServeurAcces, "nom" | "guild_id"> | null | undefined) =>
  s ? s.nom || `Serveur ${s.guild_id}` : "?"
