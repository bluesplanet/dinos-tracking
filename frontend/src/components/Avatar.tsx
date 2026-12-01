// Photo de profil d'un compte Instagram (copiée par le relevé), ou ses initiales en couleur.
import { useState } from "react"

import { BASE_API } from "@/lib/auth"
import type { Anneau } from "@/lib/etat"
import { cn } from "@/lib/utils"

const COULEURS = [
  "bg-violet-500/20 text-violet-300",
  "bg-emerald-500/20 text-emerald-300",
  "bg-orange-500/20 text-orange-300",
  "bg-pink-500/20 text-pink-300",
  "bg-sky-500/20 text-sky-300",
  "bg-amber-500/20 text-amber-300",
]

function initiales(username: string) {
  const mots = username.replace(/^demo\./, "").split(/[._]/).filter(Boolean)
  return ((mots[0]?.[0] ?? "?") + (mots[1]?.[0] ?? "")).toUpperCase()
}

function couleur(username: string) {
  let h = 0
  for (const c of username) h = (h * 31 + c.charCodeAt(0)) >>> 0
  return COULEURS[h % COULEURS.length]
}

const ANNEAUX: Record<Anneau, string> = {
  vert: "ring-2 ring-emerald-500 ring-offset-2 ring-offset-background",
  rouge: "ring-2 ring-red-500 ring-offset-2 ring-offset-background",
  orange: "ring-2 ring-amber-500 ring-offset-2 ring-offset-background",
  gris: "ring-2 ring-zinc-500 ring-offset-2 ring-offset-background",
}

export function Avatar({
  username,
  photo,
  taille = 32,
  className,
  anneau,
}: {
  username: string
  photo: string | null
  taille?: number
  className?: string
  anneau?: Anneau // tour de couleur selon l'état du compte
}) {
  const [erreur, setErreur] = useState(false)
  className = cn(anneau && ANNEAUX[anneau], className)
  const style = { width: taille, height: taille, fontSize: Math.round(taille * 0.36) }
  if (photo && !erreur) {
    return (
      <img loading="lazy"
        src={`${BASE_API}/images/${encodeURIComponent(photo)}`}
        alt=""
        style={style}
        className={cn("shrink-0 rounded-full object-cover", className)}
        onError={() => setErreur(true)}
      />
    )
  }
  return (
    <div style={style} className={cn("flex shrink-0 items-center justify-center rounded-full font-medium", couleur(username), className)}>
      {initiales(username)}
    </div>
  )
}
