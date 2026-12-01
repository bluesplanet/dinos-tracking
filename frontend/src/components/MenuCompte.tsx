// Menu de la personne connectée (en haut à droite) : Équipe, Utilisateurs, Serveurs, Voir comme…, Contrôle,
// Administration, Paramètres, Se déconnecter. Chacun ne voit que ce que son rôle permet.
import { useState } from "react"
import { ChevronDown, Eye, LogOut, Server, Settings, ShieldCheck, SlidersHorizontal, Trash2, UserCog, Users } from "lucide-react"

import { VoirComme } from "@/components/VoirComme"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { deconnexion } from "@/lib/auth"
import { NOMS_ROLES, nomUtilisateur } from "@/lib/noms"
import type { Moi } from "@/lib/types"

export type PageMenu = "equipe" | "utilisateurs" | "serveurs" | "controle" | "corbeille" | "administration" | "parametres"

/** Le rôle affiché sous le nom : Développeur, ou le rôle le plus haut sur les serveurs. */
function roleAffiche(moi: Moi) {
  if (moi.developpeur) return "Développeur"
  const roles = moi.serveurs.map((s) => s.role)
  const role = roles.includes("admin") ? "admin" : roles.includes("tl") ? "tl" : "utilisateur"
  const groupe = moi.serveurs.find((s) => s.role === role)?.groupe_nom
  return `${NOMS_ROLES[role]}${groupe && role === "tl" ? ` · ${groupe}` : ""}`
}

export function MenuCompte({ moi, ouvrir }: { moi: Moi; ouvrir: (page: PageMenu) => void }) {
  const [voirComme, setVoirComme] = useState(false)
  const [photoRatee, setPhotoRatee] = useState(false)
  const dev = moi.developpeur && !moi.vu_par
  const admin = moi.developpeur || moi.serveurs.some((s) => s.role === "admin")
  const equipe = admin || moi.serveurs.some((s) => s.role === "tl")
  const initiales = nomUtilisateur(moi).slice(0, 2).toUpperCase()

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" className="max-w-64">
            {moi.avatar && !photoRatee ? (
              <img
                src={`https://cdn.discordapp.com/avatars/${moi.discord_id}/${moi.avatar}.png?size=64`}
                alt=""
                className="size-5 rounded-full"
                onError={() => setPhotoRatee(true)}
              />
            ) : (
              <span className="flex size-5 items-center justify-center rounded-full bg-primary/15 text-[9px] font-semibold">{initiales}</span>
            )}
            <span className="hidden truncate sm:inline">{nomUtilisateur(moi)}</span>
            <ChevronDown className="opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel className="flex flex-col">
            <span className="truncate">{nomUtilisateur(moi)}</span>
            <span className="text-xs font-normal text-muted-foreground">{roleAffiche(moi)}</span>
          </DropdownMenuLabel>
          {(equipe || dev) && <DropdownMenuSeparator />}
          {equipe && (
            <DropdownMenuItem onSelect={() => ouvrir("equipe")}>
              <Users /> Équipe
            </DropdownMenuItem>
          )}
          {admin && (
            <DropdownMenuItem onSelect={() => ouvrir("utilisateurs")}>
              <UserCog /> Utilisateurs
            </DropdownMenuItem>
          )}
          {dev && (
            <>
              <DropdownMenuItem onSelect={() => ouvrir("serveurs")}>
                <Server /> Serveurs
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => setVoirComme(true)}>
                <Eye /> Voir comme…
              </DropdownMenuItem>
            </>
          )}
          {admin && !moi.vu_par && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => ouvrir("controle")}>
                <SlidersHorizontal /> Contrôle
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => ouvrir("corbeille")}>
                <Trash2 /> Corbeille
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => ouvrir("administration")}>
                <ShieldCheck /> Administration
              </DropdownMenuItem>
            </>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => ouvrir("parametres")}>
            <Settings /> Paramètres
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={deconnexion}>
            <LogOut /> Se déconnecter
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {dev && <VoirComme moiId={moi.id} ouvert={voirComme} setOuvert={setVoirComme} />}
    </>
  )
}
