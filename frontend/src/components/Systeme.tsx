// Briques communes à toutes les pages (même construction partout) :
// - EntetePage : titre de page + phrase à gauche, réglages / boutons à droite ;
// - Segment : le seul sélecteur à boutons groupés du site (périodes, filtres, onglets) ;
// - CaseChiffre : une case de chiffre (étiquette, grand chiffre, détail).
// Les styles sont dans index.css (.titre-page, .segment, .case-chiffre...).
import { cn } from "@/lib/utils"

export function EntetePage({
  titre,
  description,
  apresTitre,
  children,
  className,
}: {
  titre: React.ReactNode
  description?: React.ReactNode
  apresTitre?: React.ReactNode // petit badge à côté du titre (ex. « En direct »)
  children?: React.ReactNode // réglages et boutons, à droite
  className?: string
}) {
  return (
    <div className={cn("entete-page", className)}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="titre-page">{titre}</h2>
          {apresTitre}
        </div>
        {description && <p className="description-page">{description}</p>}
      </div>
      {children && <div className="entete-page-actions">{children}</div>}
    </div>
  )
}

export function Segment<T extends string | number | boolean>({
  valeur,
  options,
  onChange,
  className,
}: {
  valeur: T
  options: { v: T; texte: React.ReactNode }[]
  onChange: (v: T) => void
  className?: string
}) {
  return (
    <div className={cn("segment", className)} role="tablist">
      {options.map((o) => (
        <button
          key={String(o.v)}
          type="button"
          role="tab"
          aria-selected={valeur === o.v}
          data-actif={valeur === o.v || undefined}
          className="segment-option"
          onClick={() => onChange(o.v)}
        >
          {o.texte}
        </button>
      ))}
    </div>
  )
}

export function CaseChiffre({
  titre,
  valeur,
  detail,
  className,
  children,
}: {
  titre: React.ReactNode
  valeur: React.ReactNode
  detail?: React.ReactNode
  className?: string
  children?: React.ReactNode // ex. une petite barre de progression sous le chiffre
}) {
  return (
    <div className={cn("case-chiffre", className)}>
      <div className="case-chiffre-titre">{titre}</div>
      <div className="case-chiffre-valeur">{valeur}</div>
      {detail && <div className="case-chiffre-detail">{detail}</div>}
      {children}
    </div>
  )
}
