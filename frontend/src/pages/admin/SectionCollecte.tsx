// Administration > Collecte : comment les relevés tournent (en parallèle, par proxy...), avec
// l'estimation du débit qui change en direct quand on modifie les réglages, et les mesures réelles.
import { useCallback, useEffect, useState } from "react"
import { Gauge, RotateCcw } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { ChampNombre } from "@/components/ChampNombre"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { EnteteSection } from "@/pages/admin/Entete"
import { type EtatFile, type ReglagesCollecte, type StatsCollecte, duree, estimer } from "@/lib/collecte"
import { nombre } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useTempsReel } from "@/lib/tempsReel"

type Donnees = { stats: StatsCollecte; releve: EtatFile; reglages: ReglagesCollecte; defauts: ReglagesCollecte }

type CleNombre = Exclude<keyof ReglagesCollecte, "pause_entre_comptes" | "rotation_auto" | "rotation_minutes">
const CHAMPS: { cle: CleNombre; texte: string; aide: string; groupe: "parallele" | "releve" }[] = [
  { cle: "relecteurs_simultanes", texte: "En même temps, au total", aide: "Comptes relecteurs qui relèvent en même temps.", groupe: "parallele" },
  { cle: "par_proxy_simultanes", texte: "En même temps, sur un même proxy", aide: "Par exemple 2 comptes sur le même modem 4G.", groupe: "parallele" },
  { cle: "sans_proxy_simultanes", texte: "En même temps, sans proxy", aide: "Par la connexion de ce PC. Garde-le bas.", groupe: "parallele" },
  { cle: "decalage_depart", texte: "Décalage entre deux départs (s)", aide: "Pour ne pas démarrer tous en même temps.", groupe: "parallele" },
  { cle: "publications_par_releve", texte: "Publications relues par relevé", aide: "Les plus récentes de chaque compte.", groupe: "releve" },
  { cle: "premier_releve_max", texte: "Publications au 1er relevé", aide: "Trop haut = risque de blocage.", groupe: "releve" },
  { cle: "essais_max", texte: "Essais par compte", aide: "Avant de le noter en erreur.", groupe: "releve" },
  { cle: "repos_si_bloque", texte: "Repos si bloqué (min)", aide: "Pour un compte freiné, sans rotation d'IP possible.", groupe: "releve" },
  { cle: "relire_jours", texte: "Relire les publications pendant (jours)", aide: "Plus vieilles : chiffres figés, moins de requêtes. Pas les pubs suivies.", groupe: "releve" },
  { cle: "releves_max_jour", texte: "Relevés par jour et par relecteur, au plus", aide: "Comptes + pubs suivies. Au-delà, il attend le lendemain. 0 = sans limite.", groupe: "releve" },
]

export function SectionCollecte() {
  const [d, setD] = useState<Donnees | null>(null)
  const [r, setR] = useState<ReglagesCollecte | null>(null)
  const [modifie, setModifie] = useState(false)
  const [reinit, setReinit] = useState(false)

  const charger = useCallback((garderSaisie: boolean) => {
    api<Donnees>("/administration/collecte")
      .then((x) => {
        setD(x)
        if (!garderSaisie) setR(x.reglages)
      })
      .catch((e) => toast.error(e.message))
  }, [])
  useEffect(() => {
    charger(false)
  }, [charger])
  useEffect(() => {
    const id = setInterval(() => charger(true), 60000) // secours si le temps réel est coupé
    return () => clearInterval(id)
  }, [charger])
  useTempsReel(["releve", "relecteurs", "controle"], () => charger(true), 5000)

  if (!d || !r) return <Skeleton className="h-96" />

  const changer = (valeur: Partial<ReglagesCollecte>) => {
    setR({ ...r, ...valeur })
    setModifie(true)
  }
  const est = estimer(d.stats, r)
  const actuelle = estimer(d.stats, d.reglages)
  const s = d.stats
  const maxBarre = Math.max(1, ...s.par_heure.map((h) => h.ok + h.ko))

  async function enregistrer() {
    try {
      await api("/administration/reglages", { methode: "PUT", corps: r })
      toast.success("Réglages de la collecte enregistrés")
      setModifie(false)
      charger(false)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
      <EnteteSection titre="Collecte" description="Comment les relevés tournent. L'estimation suit tes réglages en direct." />

      {/* Estimation */}
      <div className="grid gap-3 md:grid-cols-4">
        <div className={cn("panneau p-4 md:col-span-2", modifie && "border-sky-500/50")}>
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Gauge className="size-3.5" /> {modifie ? "Avec ces réglages (pas encore enregistrés)" : "Avec cette configuration"}
          </div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="text-3xl font-semibold tabular-nums">≈ {nombre(Math.round(est.parHeure))}</span>
            <span className="text-sm text-muted-foreground">comptes / heure</span>
            {modifie && Math.round(est.parHeure) !== Math.round(actuelle.parHeure) && (
              <span className={cn("text-xs", est.parHeure > actuelle.parHeure ? "text-emerald-400" : "text-amber-400")}>
                au lieu de {nombre(Math.round(actuelle.parHeure))}
              </span>
            )}
          </div>
          <div className="mt-2 text-sm text-muted-foreground">
            {est.simultanes} relecteur{est.simultanes > 1 ? "s" : ""} en même temps (limité par {est.limite}) · un compte toutes les{" "}
            {Math.round(est.cycle)} s chacun
          </div>
        </div>
        <Tuile titre="Une tournée complète" valeur={duree(est.minutesTournee)} detail={`${nombre(s.nb_comptes)} comptes suivis`} />
        <Tuile
          titre="Relevé d'un compte"
          valeur={`${s.duree_moyenne.toFixed(1)} s`}
          detail={s.duree_mesuree ? "mesuré sur les derniers relevés" : "estimé (pas encore de mesure)"}
        />
      </div>

      {/* Mesures réelles */}
      <div className="grid gap-3 md:grid-cols-4">
        <div className="panneau p-4 md:col-span-2">
          <div className="text-xs text-muted-foreground">
            File : {d.releve.restants ? `${nombre(d.releve.restants)} compte(s) à relever · ${d.releve.en_service} relecteur(s) au travail` : "vide"}
            {d.releve.total > 0 && ` · dernière tournée ${d.releve.faits}/${d.releve.total}`}
          </div>
          <div className="mt-3 flex h-16 items-end gap-1" title="Comptes relevés par heure (24 h)">
            {s.par_heure.length === 0 && <span className="self-center text-xs text-muted-foreground">Pas encore de relevé mesuré.</span>}
            {s.par_heure.map((h) => (
              <div key={h.heure} className="flex flex-1 flex-col items-center gap-1" title={`${h.heure} : ${h.ok} relevé(s)${h.ko ? `, ${h.ko} erreur(s)` : ""}`}>
                <div className="flex w-full flex-col justify-end" style={{ height: 48 }}>
                  {h.ko > 0 && <div className="w-full rounded-t bg-red-400/70" style={{ height: `${(h.ko / maxBarre) * 48}px` }} />}
                  <div className={cn("w-full bg-emerald-400/80", !h.ko && "rounded-t")} style={{ height: `${(h.ok / maxBarre) * 48}px` }} />
                </div>
                <span className="text-[10px] text-muted-foreground">{h.heure.slice(0, 2)}</span>
              </div>
            ))}
          </div>
        </div>
        <Tuile
          titre="Dernière heure"
          valeur={nombre(s.derniere_heure.ok)}
          detail={s.derniere_heure.ko ? `${s.derniere_heure.ko} en erreur` : "comptes relevés"}
          alerte={s.derniere_heure.ko > 0}
        />
        <Tuile
          titre="24 dernières heures"
          valeur={nombre(s.dernieres_24h.ok)}
          detail={s.dernieres_24h.ko ? `${s.dernieres_24h.ko} en erreur` : "comptes relevés"}
          alerte={s.dernieres_24h.ko > 0}
        />
      </div>

      {/* Réglages */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Bloc titre="En parallèle">
          {CHAMPS.filter((c) => c.groupe === "parallele").map((c) => (
            <Champ key={c.cle} texte={c.texte} aide={c.aide} defaut={d.defauts[c.cle]}>
              <ChampNombre valeur={r[c.cle]} min={0} onChange={(v) => changer({ [c.cle]: v })} aria-label={c.texte} />
            </Champ>
          ))}
          <Champ texte="Pause entre deux comptes (s)" aide="Pour chaque relecteur. C'est ce qui ménage le plus les comptes." defaut={d.defauts.pause_entre_comptes.join(" à ")}>
            <div className="flex items-center gap-2 text-sm">
              <ChampNombre
                valeur={r.pause_entre_comptes[0]}
                onChange={(v) => changer({ pause_entre_comptes: [v, r.pause_entre_comptes[1]] })}
                aria-label="Pause minimum"
              />
              à
              <ChampNombre
                valeur={r.pause_entre_comptes[1]}
                onChange={(v) => changer({ pause_entre_comptes: [r.pause_entre_comptes[0], v] })}
                aria-label="Pause maximum"
              />
            </div>
          </Champ>
        </Bloc>
        <Bloc titre="Relevé et blocages">
          {CHAMPS.filter((c) => c.groupe === "releve").map((c) => (
            <Champ key={c.cle} texte={c.texte} aide={c.aide} defaut={d.defauts[c.cle]}>
              <ChampNombre valeur={r[c.cle]} min={c.cle === "releves_max_jour" ? 0 : 1} onChange={(v) => changer({ [c.cle]: v })} aria-label={c.texte} />
            </Champ>
          ))}
          <Champ
            texte="Changer l'IP toutes les (min)"
            aide="Rotation programmée des proxys qui ont un lien de rotation. 0 = jamais."
            defaut={d.defauts.rotation_minutes}
          >
            <ChampNombre valeur={r.rotation_minutes} min={0} onChange={(v) => changer({ rotation_minutes: v })} aria-label="Changer l'IP toutes les N minutes" />
          </Champ>
          <Champ texte="Changer l'IP si un proxy est bloqué" aide="Seulement pour les proxys qui ont un lien de rotation." defaut={d.defauts.rotation_auto ? "oui" : "non"}>
            <div className="flex gap-1">
              <Button size="sm" variant={r.rotation_auto ? "default" : "outline"} onClick={() => changer({ rotation_auto: true })}>Oui</Button>
              <Button size="sm" variant={!r.rotation_auto ? "default" : "outline"} onClick={() => changer({ rotation_auto: false })}>Non</Button>
            </div>
          </Champ>
        </Bloc>
      </div>

      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t bg-background/95 py-3 backdrop-blur">
        <Button onClick={enregistrer} disabled={!modifie}>Enregistrer</Button>
        {modifie && (
          <Button
            variant="ghost"
            onClick={() => {
              setR(d.reglages)
              setModifie(false)
            }}
          >
            Annuler les changements
          </Button>
        )}
        <span className="flex-1" />
        <Button variant="outline" onClick={() => setReinit(true)}>
          <RotateCcw /> Réinitialiser les paramètres
        </Button>
      </div>

      <Dialog open={reinit} onOpenChange={setReinit}>
        <DialogContent overlayClassName="bg-black/50 backdrop-blur-sm">
          <DialogHeader>
            <DialogTitle>Réinitialiser la collecte ?</DialogTitle>
            <DialogDescription>
              Tous les réglages de cette page reviennent aux valeurs par défaut (celles en gris). Les comptes et les proxys ne changent pas.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setReinit(false)}>Annuler</Button>
            <Button
              onClick={async () => {
                try {
                  await api("/administration/reglages/reinitialiser", { methode: "POST" })
                  toast.success("Réglages de la collecte réinitialisés")
                  setModifie(false)
                  charger(false)
                } catch (e) {
                  toast.error((e as Error).message)
                }
                setReinit(false)
              }}
            >
              Réinitialiser
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function Tuile({ titre, valeur, detail, alerte }: { titre: string; valeur: string; detail: string; alerte?: boolean }) {
  return (
    <div className="case-chiffre">
      <div className="case-chiffre-titre">{titre}</div>
      <div className="case-chiffre-valeur">{valeur}</div>
      <div className={cn("case-chiffre-detail", alerte && "text-red-400")}>{detail}</div>
    </div>
  )
}

function Bloc({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <div className="panneau h-full">
      <div className="panneau-tete">
        <h3>{titre}</h3>
      </div>
      <div className="flex flex-col">{children}</div>
    </div>
  )
}

function Champ({ texte, aide, defaut, children }: { texte: string; aide: string; defaut: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="panneau-ligne">
      <div className="min-w-0">
        <Label className="text-sm font-medium">{texte}</Label>
        <div className="mt-0.5 text-xs text-muted-foreground">
          {aide} <span className="rounded bg-muted px-1.5 py-0.5 text-[11px]">défaut {String(defaut)}</span>
        </div>
      </div>
      <div className="flex items-center justify-end gap-2">{children}</div>
    </div>
  )
}
