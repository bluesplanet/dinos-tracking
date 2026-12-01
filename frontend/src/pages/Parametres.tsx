// Page Paramètres (tout le monde) : son compte, l'apparence, le démarrage, la liste des comptes,
// la vue globale, les notifications, et « À propos » (version, conditions, confidentialité, licences). Les préférences sont gardées sur cet ordinateur.
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { APropos } from "@/components/APropos"
import { Interrupteur } from "@/components/Interrupteur"
import { api } from "@/lib/api"
import { TRIS as TRIS_COMPTES } from "@/pages/VueComptes"
import { decalage, fuseau, heure } from "@/lib/format"
import { NOMS_ROLES, nomServeur, nomUtilisateur } from "@/lib/noms"
import { CLES, type Style, type Taille, type Theme, alertesMasquees, appliquerApparence, masquerAlertes, style, taille, theme, toutRemettre } from "@/lib/preferences"
import type { Moi } from "@/lib/types"
import { cn } from "@/lib/utils"
import { Segment } from "@/components/Systeme"

const PERIODES = [
  { jours: 0, texte: "La dernière utilisée" },
  { jours: 7, texte: "7 j" },
  { jours: 30, texte: "30 j" },
  { jours: 90, texte: "3 mois" },
  { jours: 365, texte: "1 an" },
  { jours: 3650, texte: "Tout" },
]
const TRIS = TRIS_COMPTES.map((t) => ({ v: t.valeur, texte: t.texte }))

function Choix<T extends string | number>({ valeur, options, onChange }: { valeur: T; options: { v: T; texte: string }[]; onChange: (v: T) => void }) {
  return (
    <Segment valeur={valeur} options={options} onChange={onChange} />
  )
}

function Bloc({ titre, sousTitre, children }: { titre: string; sousTitre?: string; children: React.ReactNode }) {
  return (
    <section className="panneau">
      <div className="panneau-tete">
        <h3>{titre}</h3>
        {sousTitre && <p className="w-full text-xs text-muted-foreground">{sousTitre}</p>}
      </div>
      <div className="flex flex-col">{children}</div>
    </section>
  )
}

function Ligne({ titre, aide, children }: { titre: string; aide?: string; children: React.ReactNode }) {
  return (
    <div className="panneau-ligne">
      <div className="min-w-0">
        <div className="text-sm font-medium">{titre}</div>
        {aide && <div className="mt-0.5 text-xs text-muted-foreground">{aide}</div>}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">{children}</div>
    </div>
  )
}

export function Parametres({ moi }: { moi: Moi }) {
  const lire = (cle: string, defaut = "") => localStorage.getItem(cle) || defaut
  const [p, setP] = useState(() => ({
    theme: theme(),
    style: style(),
    taille: taille(),
    vue: lire(CLES.vueDemarrage),
    filtre: lire(CLES.filtreDefaut, "tous"),
    tri: lire(CLES.tri, "abonnes"),
    reduite: lire(CLES.listeReduite) === "1",
    periode: Number(lire(CLES.periodeDefaut, "0")),
    mes: lire(CLES.globaleMes) === "1",
  }))
  const [alertes, setAlertes] = useState<{ id: number; nom: string; couleur: string }[]>([])
  const [masquees, setMasquees] = useState<number[]>(() => alertesMasquees(moi.id))
  const voitLesAutres = moi.developpeur || moi.serveurs.some((s) => s.role !== "utilisateur")

  useEffect(() => {
    api<{ id: number; nom: string; couleur: string }[]>("/notifications/alertes").then(setAlertes).catch(() => {})
  }, [])

  function garder(cle: string, valeur: string | null, changement: Partial<typeof p>) {
    if (valeur === null || valeur === "" || valeur === "0") localStorage.removeItem(cle)
    else localStorage.setItem(cle, valeur)
    setP({ ...p, ...changement })
    appliquerApparence()
    toast.success("Enregistré")
  }

  return (
    <div className="page w-full">
      <div className="entete-page">
        <div className="mr-auto min-w-0">
          <h2 className="titre-page">Paramètres</h2>
          <p className="description-page">Tes préférences, gardées sur cet ordinateur.</p>
        </div>
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-2">
      <div className="flex flex-col gap-4">

      <Bloc titre="Mon compte">
        <Ligne titre={nomUtilisateur(moi)} aide={moi.username ? `@${moi.username} sur Discord` : undefined}>
          <span className="text-xs text-muted-foreground">
            Heure du site : {heure(new Date())} · {fuseau().replace(/_/g, " ")} ({decalage()})
          </span>
        </Ligne>
        {moi.developpeur && (
          <Ligne titre="Développeur" aide="Accès à tout, sur tous les serveurs.">
            <span className="rounded-md bg-violet-500/15 px-2 py-0.5 text-xs text-violet-300">Développeur</span>
          </Ligne>
        )}
        {moi.serveurs.map((s) => (
          <Ligne key={s.id} titre={nomServeur(s)} aide={s.groupe_nom ? `Équipe ${s.groupe_nom}` : "Pas d'équipe"}>
            <span className="rounded-md bg-muted px-2 py-0.5 text-xs">{NOMS_ROLES[s.role]}</span>
          </Ligne>
        ))}
      </Bloc>

      <Bloc titre="Apparence">
        <Ligne titre="Style" aide="Aurore : graphite et bleu acier en sombre, ivoire et rose poudré en clair, panneaux soignés. Classique : l'ancien style, neutre.">
          <Choix<Style>
            valeur={p.style}
            options={[{ v: "aurore", texte: "Aurore" }, { v: "classique", texte: "Classique" }]}
            onChange={(v) => garder(CLES.style, v === "aurore" ? null : v, { style: v })}
          />
        </Ligne>
        <Ligne titre="Thème">
          <Choix<Theme>
            valeur={p.theme}
            options={[{ v: "sombre", texte: "Sombre" }, { v: "clair", texte: "Clair" }]}
            onChange={(v) => garder(CLES.theme, v === "sombre" ? null : v, { theme: v })}
          />
        </Ligne>
        <Ligne titre="Taille du texte">
          <Choix<Taille>
            valeur={p.taille}
            options={[{ v: "normale", texte: "Normale" }, { v: "grande", texte: "Grande" }]}
            onChange={(v) => garder(CLES.taille, v === "normale" ? null : v, { taille: v })}
          />
        </Ligne>
      </Bloc>

      <Bloc titre="Au démarrage">
        <Ligne titre="Page ouverte en arrivant">
          <Choix
            valeur={p.vue}
            options={[{ v: "", texte: "La dernière ouverte" }, { v: "comptes", texte: "Comptes" }, { v: "globale", texte: "Vue globale" }]}
            onChange={(v) => garder(CLES.vueDemarrage, v, { vue: v })}
          />
        </Ligne>
      </Bloc>

      </div>
      <div className="flex flex-col gap-4">
      <Bloc titre="Liste des comptes">
        <Ligne titre="Filtre au démarrage" aide="Ce que la liste montre en arrivant.">
          <Choix
            valeur={p.filtre}
            options={[
              { v: "tous", texte: "Tous" },
              { v: "mes", texte: "Mes comptes" },
              { v: "favoris", texte: "Favoris" },
              { v: "urgents", texte: "Urgents" },
            ]}
            onChange={(v) => garder(CLES.filtreDefaut, v === "tous" ? null : v, { filtre: v })}
          />
        </Ligne>
        <Ligne titre="Trier par">
          <Select value={p.tri} onValueChange={(v) => garder(CLES.tri, v, { tri: v })}>
            <SelectTrigger className="w-60">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TRIS.map((t) => (
                <SelectItem key={t.v} value={t.v}>{t.texte}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Ligne>
        <Ligne titre="Liste réduite" aide="Juste les photos sur le côté, pour laisser plus de place à la fiche.">
          <Interrupteur actif={p.reduite} onChange={(v) => garder(CLES.listeReduite, v ? "1" : null, { reduite: v })} label="Liste réduite" />
        </Ligne>
      </Bloc>

      <Bloc titre="Vue globale">
        <Ligne titre="Période par défaut">
          <Choix
            valeur={p.periode}
            options={PERIODES.map((x) => ({ v: x.jours, texte: x.texte }))}
            onChange={(v) => garder(CLES.periodeDefaut, String(v), { periode: v })}
          />
        </Ligne>
        {voitLesAutres && (
          <Ligne titre="Seulement mes comptes" aide="Sinon, tous les comptes que tu peux voir (ton équipe, ton serveur...).">
            <Interrupteur actif={p.mes} onChange={(v) => garder(CLES.globaleMes, v ? "1" : null, { mes: v })} label="Seulement mes comptes" />
          </Ligne>
        )}
      </Bloc>

      <Bloc titre="Notifications" sousTitre="Coupe les alertes que tu ne veux pas voir dans ta cloche.">
        {alertes.length === 0 && <Ligne titre="Aucune alerte ne te concerne pour l'instant.">{null}</Ligne>}
        {alertes.map((a) => {
          const active = !masquees.includes(a.id)
          return (
            <Ligne key={a.id} titre={a.nom}>
              <span className="flex items-center gap-3">
                <span className="size-2.5 rounded-full" style={{ background: a.couleur }} />
                <Interrupteur
                  actif={active}
                  label={`Recevoir ${a.nom}`}
                  onChange={(v) => {
                    const suivant = v ? masquees.filter((x) => x !== a.id) : [...masquees, a.id]
                    setMasquees(suivant)
                    masquerAlertes(moi.id, suivant)
                    toast.success(v ? `« ${a.nom} » réactivée` : `« ${a.nom} » masquée`)
                  }}
                />
              </span>
            </Ligne>
          )
        })}
        <Ligne titre="Bulles et tours de couleur" aide="Fait revenir les bulles vertes des filtres et les tours de couleur des photos.">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              localStorage.removeItem(`dinos-tracking-vus-${moi.id}`)
              localStorage.removeItem(`dinos-tracking-etats-vus-${moi.id}`)
              toast.success("Remis à zéro")
            }}
          >
            Remettre à zéro
          </Button>
        </Ligne>
      </Bloc>

      </div>
      </div>
      <APropos />
      <div className={cn("flex justify-end")}>
        <Button
          variant="ghost"
          onClick={() => {
            if (!confirm("Remettre tous tes paramètres par défaut sur cet ordinateur ?")) return
            toutRemettre(moi.id)
            toast.success("Paramètres remis par défaut")
            location.reload()
          }}
        >
          Tout remettre par défaut
        </Button>
      </div>
    </div>
  )
}
