import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Activity, Clock, Eye, Loader2 } from "lucide-react"
import { toast } from "sonner"

import { Cloche } from "@/components/Cloche"
import { SelecteurServeurs } from "@/components/SelecteurServeurs"
import { EcranChargement, EcranConnexion, EcranEchec, EcranRefus } from "@/components/EcransAcces"
import { MenuCompte } from "@/components/MenuCompte"
import { Button } from "@/components/ui/button"
import { PanneauImport } from "@/components/PanneauImport"
import { Toaster } from "@/components/ui/sonner"
import { CHEMINS, type Vue, cheminCompte, lireChemin, naviguer, useChemin } from "@/lib/adresse"
import { ErreurApi, api, definirJeton, definirServeurs, definirVoirComme, voirComme } from "@/lib/api"
import { connexion, oublierJeton } from "@/lib/auth"
import { decalage, definirFuseau, fuseau, heure, ilYa } from "@/lib/format"
import { appliquerApparence, theme } from "@/lib/preferences"
import { demarrerTempsReel, useTempsReel } from "@/lib/tempsReel"
import { cn } from "@/lib/utils"

appliquerApparence()
import { nomUtilisateur } from "@/lib/noms"
import type { EtatReleve, Moi } from "@/lib/types"
import { VueComptes } from "@/pages/VueComptes"
import { VueGlobale } from "@/pages/VueGlobale"

// Pages ouvertes moins souvent : chargées seulement quand on les ouvre (le 1er chargement du site est plus léger)
const Administration = lazy(() => import("@/pages/Administration").then((m) => ({ default: m.Administration })))
const Corbeille = lazy(() => import("@/pages/Corbeille").then((m) => ({ default: m.Corbeille })))
const Controle = lazy(() => import("@/pages/Controle").then((m) => ({ default: m.Controle })))
const Equipe = lazy(() => import("@/pages/Equipe").then((m) => ({ default: m.Equipe })))
const Utilisateurs = lazy(() => import("@/pages/Utilisateurs").then((m) => ({ default: m.Utilisateurs })))
const Parametres = lazy(() => import("@/pages/Parametres").then((m) => ({ default: m.Parametres })))
const Serveurs = lazy(() => import("@/pages/Serveurs").then((m) => ({ default: m.Serveurs })))
const Moniteur = lazy(() => import("@/pages/Moniteur").then((m) => ({ default: m.Moniteur })))
const Performances = lazy(() => import("@/pages/Performances").then((m) => ({ default: m.Performances })))

type Etat =
  | { type: "chargement" }
  | { type: "connexion" }
  | { type: "echec"; raison: string }
  | { type: "refus"; message: string }
  | { type: "pret"; moi: Moi }

const CLE_SELECTION = voirComme() ? "dinos-tracking-serveurs-voir-comme" : "dinos-tracking-serveurs"

export default function App() {
  const [etat, setEtat] = useState<Etat>({ type: "chargement" })

  useEffect(() => {
    ;(async () => {
      try {
        const jeton = await connexion()
        if (!jeton) return setEtat({ type: "connexion" })
        definirJeton(jeton)
        setEtat({ type: "pret", moi: await api<Moi>("/moi") })
      } catch (e) {
        // Jeton expiré ou autorisation incomplète : on repropose la connexion
        if (e instanceof ErreurApi && e.statut === 401) {
          oublierJeton()
          return setEtat({ type: "connexion" })
        }
        // Compte connu de Discord mais sans accès (aucun serveur Dinos, ou banni)
        if (e instanceof ErreurApi && e.statut === 403) return setEtat({ type: "refus", message: (e as Error).message })
        // Le reste : la connexion n'a pas abouti (lien expiré ou annulé, Discord ou le site injoignable)
        oublierJeton()
        setEtat({ type: "echec", raison: (e as Error).message })
      }
    })()
  }, [])

  // Bot Discord : quelqu'un vient d'être banni -> chaque page revérifie son accès (le serveur refuse les bannis)
  const estPret = useRef(false)
  estPret.current = etat.type === "pret"
  // (le signal « acces » est traité par le tableau : il relit /moi, et un refus fait sortir via « acces-retire »)

  // Accès retiré pendant qu'on est sur le site : on sort tout de suite (revérifié aussi toutes les 30 s par la page)
  useEffect(() => {
    const retirer = (e: Event) => setEtat({ type: "refus", message: (e as CustomEvent<string>).detail })
    window.addEventListener("acces-retire", retirer)
    const id = setInterval(() => {
      if (estPret.current && document.visibilityState === "visible") api<Moi>("/moi").catch(() => {})
    }, 30000)
    return () => {
      window.removeEventListener("acces-retire", retirer)
      clearInterval(id)
    }
  }, [])

  return (
    <>
      <Toaster theme={theme() === "sombre" ? "dark" : "light"} position="top-center" richColors />
      {etat.type === "chargement" && <EcranChargement />}
      {etat.type === "connexion" && <EcranConnexion />}
      {etat.type === "echec" && <EcranEchec raison={raisonLisible(etat.raison)} />}
      {etat.type === "refus" && <EcranRefus message={etat.message} voirComme={!!voirComme()} revenir={revenirAMonCompte} />}
      {etat.type === "pret" && <Tableau moiInitial={etat.moi} />}
    </>
  )
}

function revenirAMonCompte() {
  definirVoirComme(null)
  location.reload()
}


/** Une phrase claire pour l'écran « connexion échouée ». */
function raisonLisible(message: string) {
  if (/expir|recommence/i.test(message)) return "Le lien Discord a expiré."
  if (/annul|access_denied/i.test(message)) return "La connexion a été annulée sur Discord."
  if (/failed to fetch|network|réseau/i.test(message)) return "Le site ou Discord ne répond pas pour le moment."
  return message.endsWith(".") ? message : `${message}.`
}


function lireSelection(): number[] {
  try {
    const v = JSON.parse(localStorage.getItem(CLE_SELECTION) || "[]")
    return Array.isArray(v) ? v.filter((x) => typeof x === "number") : []
  } catch {
    return []
  }
}

/** L'heure du site, dans son fuseau (réglé dans Contrôle). */
function Horloge() {
  const [, setTic] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setTic((t) => t + 1), 20000)
    return () => clearInterval(id)
  }, [])
  const ville = fuseau().split("/").pop()?.replace(/_/g, " ")
  return (
    <span className="mr-1 hidden items-center gap-1.5 text-xs text-muted-foreground md:inline-flex" title={`Fuseau du site : ${fuseau()}`}>
      <Clock className="size-3.5" /> {heure(new Date())} · {ville} ({decalage()})
    </span>
  )
}

function Tableau({ moiInitial }: { moiInitial: Moi }) {
  const [moi, setMoi] = useState(moiInitial)
  definirFuseau(moi.fuseau)
  // La page vient de l'adresse (/comptes, /moniteur...) ; à la racine, la page de démarrage choisie
  const chemin = useChemin()
  const adresse = lireChemin(chemin)
  const vueDemarrage = (
    moiInitial.serveurs.length ? localStorage.getItem("dinos-tracking-vue-demarrage") || localStorage.getItem("dinos-tracking-vue") || "comptes" : "serveurs"
  ) as Vue
  const vue: Vue = adresse.vue ?? (CHEMINS[vueDemarrage] ? vueDemarrage : "comptes")
  useEffect(() => {
    if (!adresse.vue) naviguer(CHEMINS[vue], true)
  }, [adresse.vue, vue])
  const compteOuvert = adresse.compte
  const setCompteOuvert = (u: string) => naviguer(cheminCompte(u))
  function aller(v: Vue) {
    if (v === "comptes" || v === "globale") localStorage.setItem("dinos-tracking-vue", v)
    if (lireChemin(location.pathname).vue === v) return // déjà sur cette page (ex. un compte vient d'être ouvert)
    naviguer(CHEMINS[v])
  }
  const [releve, setReleve] = useState<EtatReleve | null>(null)
  // Augmente après chaque relevé terminé : les écrans rechargent leurs données
  const [version, setVersion] = useState(0)

  // Serveurs sélectionnés (vide = tous), gardés d'une visite à l'autre
  // Simple utilisateur : pas de choix du serveur (caché), donc toujours tous ses serveurs
  const choixServeur = moi.developpeur || moi.serveurs.some((s) => s.role !== "utilisateur")
  const [selection, setSelection] = useState<number[]>(() =>
    choixServeur ? lireSelection().filter((id) => moiInitial.serveurs.some((s) => s.id === id)) : [],
  )
  definirServeurs(selection)
  const serveursChoisis = useMemo(
    () => moi.serveurs.filter((s) => selection.length === 0 || selection.includes(s.id)),
    [moi.serveurs, selection],
  )

  function choisirServeurs(ids: number[]) {
    localStorage.setItem(CLE_SELECTION, JSON.stringify(ids))
    definirServeurs(ids)
    setSelection(ids)
  }

  // Temps réel : l'état des relevés ; à la fin d'une tournée, les pages rechargent leurs chiffres
  const etaitEnCours = useRef(false)
  useTempsReel(["releve"], () => {
    api<EtatReleve>("/releve")
      .then((e) => {
        setReleve(e)
        if (etaitEnCours.current && !e.en_cours) setVersion((v) => v + 1)
        etaitEnCours.current = e.en_cours
      })
      .catch(() => {})
  }, 3000) // une tournée envoie un signal par compte : au plus une lecture toutes les 3 s

  const rechargerMoi = useCallback(() => {
    api<Moi>("/moi")
      .then((m) => {
        definirFuseau(m.fuseau)
        setMoi(m)
        setSelection((sel) => sel.filter((id) => m.serveurs.some((s) => s.id === id)))
      })
      .catch(() => {})
  }, [])

  // Rôle, équipe ou bannissement changé par un admin : les droits s'appliquent tout de suite
  useTempsReel(["acces"], () => setTimeout(rechargerMoi, Math.random() * 1500))
  // Devenu simple utilisateur : plus de choix du serveur (tous ses serveurs)
  useEffect(() => {
    if (!choixServeur && selection.length) choisirServeurs([])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choixServeur])
  // Page qui n'est plus permise avec le nouveau rôle : retour aux comptes
  const estAdmin = moi.developpeur || moi.serveurs.some((s) => s.role === "admin")
  const estTl = estAdmin || moi.serveurs.some((s) => s.role === "tl")
  const devActif = moi.developpeur && !moi.vu_par
  const permise =
    vue === "comptes" || vue === "globale" || vue === "parametres" ||
    (vue === "equipe" && estTl) ||
    (["utilisateurs", "moniteur", "performances"].includes(vue) && estAdmin) ||
    (["controle", "corbeille", "administration"].includes(vue) && estAdmin && !moi.vu_par) ||
    (vue === "serveurs" && (devActif || !moi.serveurs.length))
  useEffect(() => {
    if (!permise) naviguer(CHEMINS.comptes, true) // sans historique : « retour » ne ramène pas sur la page interdite
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [permise])

  const releveEnPause = useRef(false)
  const lireReleve = useCallback(async () => {
    const e = await api<EtatReleve>("/releve")
    setReleve(e)
    releveEnPause.current = !!e.pause
    return e
  }, [])
  // Une seule boucle de suivi à la fois (toutes les 3 s pendant une collecte ; en pause, le temps réel prévient)
  const boucle = useRef(false)
  const attente = useRef(false)
  const suivre = useCallback(async () => {
    if (boucle.current) return
    boucle.current = true
    try {
      for (;;) {
        const e = await lireReleve()
        if (!e.en_cours || e.pause) break
        await new Promise((r) => setTimeout(r, 3000))
      }
    } catch {
      // réseau coupé : le secours (toutes les 60 s) et le temps réel prennent le relais
    } finally {
      boucle.current = false
    }
  }, [lireReleve])

  useEffect(() => {
    suivre().catch(() => {})
    demarrerTempsReel()
    // Secours si le temps réel est coupé
    const id = setInterval(() => {
      api<EtatReleve>("/releve").then(setReleve).catch(() => {})
    }, 60000)
    return () => clearInterval(id)
  }, [suivre])

  async function relever(username: string | null = null) {
    try {
      await api("/releve", { methode: "POST", corps: { username } })
      toast.info(username ? `@${username} mis en tête de la file de relevé` : "Comptes affichés mis dans la file de relevé")
      if (attente.current) return // une seule attente de fin par onglet, même après plusieurs clics
      attente.current = true
      const attendre = async () => {
        const e = await lireReleve().catch(() => null)
        if (!e) return setTimeout(attendre, 10000)
        if (e.en_cours) return setTimeout(attendre, e.pause ? 15000 : 3000)
        attente.current = false
        if (e.lance_par_id !== moi.id) return setVersion((v) => v + 1)
        if (e.erreur) toast.error(e.erreur)
        else {
          const erreurs = e.resultats.filter((x) => x.erreur)
          if (erreurs.length) toast.warning(`${erreurs.length} compte(s) en erreur`, { description: erreurs.map((x) => `@${x.username} : ${x.erreur}`).join("\n") })
          else if (e.faits < e.total) toast.info(`Collecte arrêtée : ${e.faits} / ${e.total} compte(s) relevé(s)`)
          else toast.success(`Relevé terminé : ${e.faits} compte(s)`)
        }
        setVersion((v) => v + 1)
      }
      setTimeout(attendre, 2000)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const onglet = (cible: Vue, texte: string, icone?: React.ReactNode) => (
    <Button variant={vue === cible ? "secondary" : "ghost"} size="sm" onClick={() => aller(cible)}>
      {icone} {texte}
    </Button>
  )
  const sansServeur = moi.serveurs.length === 0

  return (
    <div className="flex h-svh flex-col">
      <header className="flex flex-wrap items-center gap-1 border-b px-4 py-2">
        <span className="mr-3 flex items-center gap-2 font-semibold">
          <Activity className="size-5" /> Dinos Tracking
        </span>
        {onglet("comptes", "Comptes")}
        {onglet("globale", "Vue globale")}
        {(moi.developpeur || moi.serveurs.some((s) => s.role === "admin")) && (
          <>
            {onglet("moniteur", "Moniteur", releve?.en_cours ? <span className="size-1.5 animate-pulse rounded-full bg-emerald-400" /> : undefined)}
            {onglet("performances", "Performances")}
          </>
        )}
        <span className="flex-1" />
        <Horloge />
        {releve?.en_cours ? (
          <span
            className={cn(
              "hidden items-center gap-1.5 rounded-md px-2 py-1 text-xs lg:inline-flex",
              releve.erreur || releve.heures_calmes ? "bg-amber-500/15 text-amber-300" : "bg-sky-500/15 text-sky-300",
            )}
            title={releve.erreur ?? undefined}
          >
            <Loader2 className={cn("size-3", !releve.heures_calmes && !releve.erreur && "animate-spin")} />
            {releve.erreur
              ? "Tournée en attente : aucun compte relecteur"
              : releve.heures_calmes
                ? `Tournée en pause (heures calmes) · ${releve.faits}/${releve.total}`
                : `Tournée ${releve.faits}/${releve.total}${releve.fin_estimee ? ` · fin vers ${heure(releve.fin_estimee)}` : ""}`}
          </span>
        ) : (
          releve?.fin && <span className="hidden text-xs text-muted-foreground lg:inline">Dernier relevé {ilYa(releve.fin)}</span>
        )}
        <Cloche
          moiId={moi.id}
          ouvrirCompte={(u) => {
            setCompteOuvert(u)
            aller("comptes")
          }}
        />
        {/* Le choix du serveur ne sert pas aux simples utilisateurs : caché pour eux */}
        {(moi.developpeur || moi.serveurs.some((s) => s.role !== "utilisateur")) && (
          <SelecteurServeurs serveurs={moi.serveurs} selection={selection} onChange={choisirServeurs} />
        )}
        <MenuCompte moi={moi} ouvrir={aller} />
      </header>

      {moi.vu_par && (
        <div className="flex flex-wrap items-center gap-3 border-b border-amber-500/40 bg-amber-500/10 px-4 py-2 text-sm">
          <Eye className="size-4 text-amber-400" />
          <span className="mr-auto">
            Tu vois le site comme <b>{nomUtilisateur(moi)}</b>, en <b>lecture seule</b>.
          </span>
          <Button size="sm" variant="outline" onClick={revenirAMonCompte}>
            Revenir à mon compte
          </Button>
        </div>
      )}

      <PanneauImport />
      <main key={selection.join(",")} className="flex min-h-0 flex-1 flex-col overflow-y-auto transition-[padding] md:pr-[var(--panneau-import,0px)]">
        <Suspense fallback={<div className="p-6 text-sm text-muted-foreground">Chargement…</div>}>
        {vue === "serveurs" && <Serveurs apresChangement={rechargerMoi} />}
        {vue === "controle" && (
          <Controle
            version={version}
            ouvrirCompte={(u) => {
              setCompteOuvert(u)
              aller("comptes")
            }}
          />
        )}
        {vue === "administration" && <Administration dev={moi.developpeur && !moi.vu_par} />}
        {vue === "corbeille" && <Corbeille moi={moi} version={version} relever={relever} />}
        {vue === "parametres" && <Parametres moi={moi} />}
        {vue === "equipe" && <Equipe moi={moi} serveurs={serveursChoisis} />}
        {vue === "utilisateurs" && <Utilisateurs moi={moi} serveurs={serveursChoisis} />}
        {(vue === "comptes" || vue === "globale") && sansServeur && (
          <p className="p-6 text-sm text-muted-foreground">Aucun serveur pour l'instant. Ajoute-en un dans « Serveurs ».</p>
        )}
        {vue === "comptes" && !sansServeur && (
          <VueComptes moi={moi} serveurs={serveursChoisis} version={version} relever={relever} compteInitial={compteOuvert} />
        )}
        {vue === "moniteur" && (
          <Moniteur
            dev={moi.developpeur && !moi.vu_par}
            lectureSeule={!!moi.vu_par}
            relever={() => relever()}
            ouvrirCompte={(u) => {
              setCompteOuvert(u)
              aller("comptes")
            }}
          />
        )}
        {vue === "performances" && <Performances />}
        {vue === "globale" && !sansServeur && (
          <VueGlobale
            version={version}
            voitLesAutres={moi.developpeur || serveursChoisis.some((s) => s.role !== "utilisateur")}
            ouvrirCompte={(u) => {
              setCompteOuvert(u)
              aller("comptes")
            }}
          />
        )}
        </Suspense>
      </main>
    </div>
  )
}
