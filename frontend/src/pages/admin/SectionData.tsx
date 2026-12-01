// Administration > Data (développeurs) : tout ce que les relevés gardent dans la base, en chiffres.
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { EnteteSection } from "@/pages/admin/Entete"
import { compact, dateHeure, jourCourt, nombre } from "@/lib/format"

type Top = { nom: string; n: number }
type Donnees = {
  taille: string
  comptes: { total: number; bios: number; liens: number; verifies: number; pros: number; categories: number }
  profils: { lignes: number; changements: number }
  abonnes: { instantanes: number; depuis: string | null; jours_comptes: number }
  publications: Record<string, number | null> & { plus_ancienne: string | null }
  legendes: { n: number; publications: number }
  instantanes_publications: { n: number; publications: number; par_publication: number | null }
  hashtags: { utilisations: number; uniques: number }
  combinaisons: { n: number; uniques: number }
  mentions: { utilisations: number; uniques: number }
  tops: Record<"hashtags" | "combinaisons" | "mentions" | "musiques" | "lieux" | "categories", Top[]>
  collecte: { releves: number; reussis: number; tournees: number }
  images: { n: number; octets: number }
  instantanes_par_jour: { jour: string; n: number }[]
  tables: { table: string; role: string; lignes: number; taille: number }[]
}

const octets = (o: number) => (o < 1024 * 1024 ? `${Math.round(o / 1024)} Ko` : `${(o / 1024 / 1024).toFixed(1).replace(".", ",")} Mo`)

function Bloc({ titre, lignes }: { titre: string; lignes: [string, React.ReactNode][] }) {
  return (
    <section className="panneau">
      <div className="panneau-tete">
        <h3>{titre}</h3>
      </div>
      <div className="flex flex-col gap-1 p-4 text-sm">
        {lignes.map(([t, v]) => (
          <div key={t} className="flex justify-between gap-3">
            <span className="text-muted-foreground">{t}</span>
            <span className="text-right tabular-nums">{v}</span>
          </div>
        ))}
      </div>
    </section>
  )
}

function Liste({ titre, total, items }: { titre: string; total?: string; items: Top[] }) {
  const max = Math.max(1, ...items.map((i) => i.n))
  return (
    <section className="panneau p-4">
      <div className="mb-2 flex items-baseline gap-2">
        <h4 className="text-sm font-medium">{titre}</h4>
        {total && <span className="text-xs text-muted-foreground">{total}</span>}
      </div>
      {items.length === 0 && <p className="text-xs text-muted-foreground">Rien pour l'instant</p>}
      <div className="flex flex-col gap-1 text-xs">
        {items.map((i) => (
          <div key={i.nom} className="grid grid-cols-[minmax(0,1fr)_5rem_2.5rem] items-center gap-2">
            <span className="truncate" title={i.nom}>{i.nom}</span>
            <div className="h-1.5 rounded-full bg-muted">
              <div className="h-1.5 rounded-full bg-sky-500/70" style={{ width: `${(i.n / max) * 100}%` }} />
            </div>
            <span className="text-right tabular-nums">{nombre(i.n)}</span>
          </div>
        ))}
      </div>
    </section>
  )
}

export function SectionData() {
  const [d, setD] = useState<Donnees | null>(null)
  useEffect(() => {
    api<Donnees>("/administration/data")
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [])
  if (!d) return <Skeleton className="h-96" />
  const p = d.publications
  const n = (k: string) => nombre(p[k] as number)
  const maxJour = Math.max(1, ...d.instantanes_par_jour.map((x) => x.n))

  return (
    <div className="flex min-h-0 flex-col gap-4 overflow-y-auto">
      <EnteteSection titre="Data" description={`PostgreSQL · ${d.taille} · tout ce que les relevés gardent, réutilisable pour l'analyse`} />

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Bloc
          titre="Comptes et profils"
          lignes={[
            ["Comptes", nombre(d.comptes.total)],
            ["Avec une bio", nombre(d.comptes.bios)],
            ["Avec un lien", nombre(d.comptes.liens)],
            ["Vérifiés", nombre(d.comptes.verifies)],
            ["Professionnels", nombre(d.comptes.pros)],
            ["Catégories", nombre(d.comptes.categories)],
            ["Historique des profils", nombre(d.profils.lignes)],
            ["Changements de profil", nombre(d.profils.changements)],
          ]}
        />
        <Bloc
          titre="Abonnés, relevé après relevé"
          lignes={[
            ["Relevés gardés", nombre(d.abonnes.instantanes)],
            ["Jours × comptes", nombre(d.abonnes.jours_comptes)],
            ["Relevés par compte et par jour", d.abonnes.jours_comptes ? String(Math.round((d.abonnes.instantanes / d.abonnes.jours_comptes) * 10) / 10).replace(".", ",") : "–"],
            ["Depuis", d.abonnes.depuis ? dateHeure(d.abonnes.depuis) : "–"],
            ["Relevés faits (journal)", nombre(d.collecte.releves)],
            ["Réussis", nombre(d.collecte.reussis)],
            ["Tournées", nombre(d.collecte.tournees)],
          ]}
        />
        <Bloc
          titre="Publications"
          lignes={[
            ["Publications", n("total")],
            ["Reels / vidéos", `${n("reels")} / ${n("videos")}`],
            ["Carrousels / photos", `${n("carrousels")} / ${n("photos")}`],
            ["Plus ancienne", p.plus_ancienne ? dateHeure(p.plus_ancienne) : "–"],
            ["Vues cumulées", compact(p.vues as number)],
            ["Likes cumulés", compact(p.likes as number)],
            ["Commentaires cumulés", compact(p.commentaires as number)],
            ["Données brutes gardées", n("brut")],
          ]}
        />
        <Bloc
          titre="Vues et likes, relevé après relevé"
          lignes={[
            ["Relevés gardés", nombre(d.instantanes_publications.n)],
            ["Publications suivies", nombre(d.instantanes_publications.publications)],
            ["Relevés par publication", d.instantanes_publications.par_publication != null ? String(d.instantanes_publications.par_publication).replace(".", ",") : "–"],
            ["Images gardées", `${nombre(d.images.n)} · ${octets(d.images.octets)}`],
          ]}
        />
        <Bloc
          titre="Légendes"
          lignes={[
            ["Avec une légende", n("legendes")],
            ["Caractères", compact(p.caracteres as number)],
            ["Longueur moyenne", `${n("longueur_moyenne")} car.`],
            ["Légendes modifiées (anciennes gardées)", nombre(d.legendes.n)],
            ["Texte alternatif", n("texte_alternatif")],
          ]}
        />
        <Bloc
          titre="Hashtags et mentions"
          lignes={[
            ["Hashtags utilisés", nombre(d.hashtags.utilisations)],
            ["Hashtags différents", nombre(d.hashtags.uniques)],
            ["Combinaisons (paires)", nombre(d.combinaisons.n)],
            ["Combinaisons différentes", nombre(d.combinaisons.uniques)],
            ["Publications avec hashtags", n("avec_hashtags")],
            ["Mentions", `${nombre(d.mentions.utilisations)} · ${nombre(d.mentions.uniques)} comptes`],
          ]}
        />
        <Bloc
          titre="Détails des publications"
          lignes={[
            ["Avec un lieu", n("avec_lieu")],
            ["Personnes identifiées", n("avec_identifies")],
            ["Collaborations", n("collaborations")],
            ["Avec une musique", n("avec_musique")],
            ["Son original", n("son_original")],
            ["Partenariats payés", n("partenariats")],
            ["Durée moyenne d'une vidéo", p.duree_moyenne != null ? `${String(p.duree_moyenne).replace(".", ",")} s` : "–"],
            ["Médias par carrousel", p.medias_carrousel != null ? String(p.medias_carrousel).replace(".", ",") : "–"],
          ]}
        />
        <section className="panneau p-4">
          <h4 className="mb-2 text-sm font-medium">Relevés de comptes par jour</h4>
          <div className="flex h-28 items-end gap-1">
            {d.instantanes_par_jour.map((x) => (
              <div key={x.jour} className="flex flex-1 flex-col items-center gap-1" title={`${jourCourt(x.jour)} : ${x.n}`}>
                <div className="w-full rounded-sm bg-emerald-500/70" style={{ height: `${(x.n / maxJour) * 88}px` }} />
                <span className="text-[9px] text-muted-foreground">{jourCourt(x.jour).slice(0, 2)}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        <Liste titre="Hashtags les plus utilisés" total={`${nombre(d.hashtags.uniques)} différents`} items={d.tops.hashtags} />
        <Liste titre="Hashtags utilisés ensemble" total={`${nombre(d.combinaisons.uniques)} paires`} items={d.tops.combinaisons} />
        <Liste titre="Comptes mentionnés" total={`${nombre(d.mentions.uniques)} différents`} items={d.tops.mentions} />
        <Liste titre="Musiques" items={d.tops.musiques} />
        <Liste titre="Lieux" items={d.tops.lieux} />
        <Liste titre="Catégories des comptes" items={d.tops.categories} />
      </div>

      <section className="panneau p-4">
        <h4 className="mb-2 text-sm font-medium">Toutes les tables</h4>
        <div className="grid gap-x-8 gap-y-1 text-sm lg:grid-cols-2">
          {d.tables.map((t) => (
            <div key={t.table} className="grid grid-cols-[minmax(0,1fr)_5rem_4.5rem] gap-2">
              <span className="truncate" title={t.table}>
                {t.role} <span className="text-xs text-muted-foreground">{t.table}</span>
              </span>
              <span className="text-right tabular-nums">{nombre(t.lignes)}</span>
              <span className="text-right text-xs tabular-nums text-muted-foreground">{octets(t.taille)}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
