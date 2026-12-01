// Administration : même en-tête et même rangée de chiffres pour chaque section (rangé, symétrique).
import { cn } from "@/lib/utils"

/** Titre + phrase à gauche, boutons à droite. */
export function EnteteSection({ titre, description, children }: { titre: string; description?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="entete-page">
      <div className="mr-auto min-w-0">
        <h2 className="titre-page">{titre}</h2>
        {description && <p className="description-page">{description}</p>}
      </div>
      {children && <div className="entete-page-actions">{children}</div>}
    </div>
  )
}

export type Chiffre = { titre: string; valeur: React.ReactNode; detail?: React.ReactNode; ton?: "alerte" | "ok" }

/** 4 chiffres de la même taille, toujours alignés. */
export function Chiffres({ items }: { items: Chiffre[] }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {items.map((c) => (
        <div key={c.titre} className="case-chiffre">
          <div className="case-chiffre-titre">{c.titre}</div>
          <div
            className={cn(
              "case-chiffre-valeur",
              c.ton === "alerte" && "text-amber-400",
              c.ton === "ok" && "text-emerald-400",
            )}
          >
            {c.valeur}
          </div>
          {c.detail && <div className="case-chiffre-detail truncate">{c.detail}</div>}
        </div>
      ))}
    </div>
  )
}
