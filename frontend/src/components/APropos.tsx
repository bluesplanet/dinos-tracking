// Bloc « À propos » de Paramètres : version du site, nouveautés, conditions d'utilisation,
// politique de confidentialité et licences. Chaque texte s'ouvre dans une fenêtre.
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { DATE_VERSION, LICENCES_HEBERGEMENT, LICENCES_INTERFACE, LICENCES_SERVEUR, type Licence, VERSION_SITE } from "@/lib/apropos"

type Doc = "nouveautes" | "conditions" | "confidentialite" | "licences"

const DOCS: { v: Doc; titre: string; aide: string }[] = [
  { v: "nouveautes", titre: "Nouveautés", aide: "Ce que contient cette version." },
  { v: "conditions", titre: "Conditions d'utilisation", aide: "Les règles du site." },
  { v: "confidentialite", titre: "Confidentialité", aide: "Ce que le site garde, et combien de temps." },
  { v: "licences", titre: "Licences", aide: "Le site et les logiciels qu'il utilise." },
]

function Texte({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h4 className="text-sm font-medium">{titre}</h4>
      <div className="flex flex-col gap-1.5 text-sm leading-relaxed text-muted-foreground [&_b]:font-medium [&_b]:text-foreground [&_li]:ml-4 [&_li]:list-disc">
        {children}
      </div>
    </section>
  )
}

function Brouillon() {
  return (
    <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
      Texte rédigé pour le site, pas un texte juridique vérifié (RGPD notamment). À faire relire.
    </p>
  )
}

function Nouveautes() {
  return (
    <>
      <Texte titre={`Version ${VERSION_SITE} · ${DATE_VERSION}`}>
        <ul>
          <li>1.3.2 : Performances 4 à 6 fois plus rapides (Top, Analyse, Vue globale), site plus léger au chargement, style Aurore et thème clair adouci, nouvel écran de connexion, Corbeille : donner un compte à un autre VA.</li>
          <li>1.3.1 : suite de l'audit indépendant (PDF dans audits/) : connexion et temps réel protégés, ajouts de comptes limités, bannissement vers la corbeille, en-têtes de sécurité, Docker sans root, tests automatiques sur GitHub.</li>
          <li>Nouveau nom : Dinos Tracking ; l'API s'appelle Dinos Tracking V1 (/dinos-tracking-v1/, l'ancienne adresse marche encore).</li>
          <li>Une adresse pour chaque page (/comptes/@nom, /moniteur, /administration/proxys…) : liens partageables, retour du navigateur, F5.</li>
          <li>Un changement de rôle s'applique tout de suite ; Administration rangée ; Performances › Top en ronds et barres alignés ; Moniteur : réussite sur 30 jours.</li>
          <li>Sécurité : un jeton Discord donné à une autre application n'ouvre plus de session ; tentatives répétées freinées ; limites par personne (imports, liens) ; bannissements protégés.</li>
          <li>Performances : index ajoutés, images téléchargées hors de la base, pages lourdes rechargées moins souvent, réponses en retard ignorées.</li>
        </ul>
      </Texte>
      <Texte titre="Version 1.2.0 · 30 novembre 2026">
        <ul>
          <li>Pubs suivies : une pub relevée seule à 1 h, 3 h et 24 h après sa sortie, puis toutes les N heures si elle décolle ; places par VA et par serveur ; messages Discord (décolle, bilan avec @everyone, arrêt).</li>
          <li>Fenêtre « Métriques » d'un compte (icône à côté du nom) : tendance, qualité des pubs, stories, 4 meilleures pubs de la semaine, à faire aujourd'hui, analyse du compte dès son ajout.</li>
          <li>Nuage de points des reels suivis : heure de publication et vues après 1 h, 3 h ou 24 h, une couleur par jour, clic = la pub.</li>
          <li>Heure de publication sur chaque pub ; Moniteur › File avec les relevés programmés ; @everyone sur les résumés Discord.</li>
          <li>Collecte : relire les publications pendant N jours seulement ; plafond de relevés par jour et par relecteur (comptes + pubs suivies).</li>
        </ul>
      </Texte>
      <Texte titre="Version 1.1.0 · 30 novembre 2026">
        <ul>
          <li>Moniteur : lancer une collecte, la mettre en pause ou l'annuler ; rotations d'IP des proxys des dernières 24 h.</li>
          <li>Collecte : rotation d'IP programmée (toutes les N minutes), en plus de la rotation en cas de blocage.</li>
          <li>Import de comptes : panneau repliable avec cercle de progression et état de chaque compte (ajouté, déjà suivi, privé, introuvable).</li>
          <li>Fiche d'un compte : date de création du compte Instagram quand Instagram la donne.</li>
          <li>Accès : réservé aux membres non bannis des serveurs partenaires, développeurs compris ; revérifié régulièrement (réglable), immédiat avec le bot Discord facultatif.</li>
          <li>Bouton du profil avec la photo Discord ; choix du serveur caché aux simples utilisateurs ; site sur toute la largeur de l'écran.</li>
          <li>Relecteurs : connexion par code e-mail ou SMS quand Instagram demande une validation.</li>
        </ul>
      </Texte>
      <Texte titre="Version 1.0.0 · 24 novembre 2026 · première version">
        <ul>
          <li>Connexion avec Discord, plusieurs serveurs, rôles dev, admin, TL et VA.</li>
          <li>Comptes Instagram publics suivis : abonnés, publications, vues, likes, stories, historique.</li>
          <li>Vue globale, Moniteur, Performances (Top et Analyse), Contrôle (planning des relevés, alertes).</li>
          <li>Alertes : pas de pub, pas de story, vues en baisse, comptes minimum par VA, texte requis, pubs qui décollent.</li>
          <li>Intégrations : deux salons Discord par serveur, mentions, et l'API REST Dinos Tracking V1.</li>
          <li>Corbeille : un compte retiré garde ses données, avec le motif.</li>
        </ul>
      </Texte>
      <Texte titre="Numéro de version">
        <p>Trois chiffres : <b>1</b>.0.0 change pour une refonte, 1.<b>0</b>.0 pour des nouveautés, 1.0.<b>0</b> pour des corrections.</p>
      </Texte>
    </>
  )
}

function Conditions() {
  return (
    <>
      <Brouillon />
      <Texte titre="1. Accès">
        <ul>
          <li>Le site est réservé aux membres des serveurs Discord partenaires. On s'y connecte avec son compte Discord.</li>
          <li>Ce que chacun voit dépend de son rôle sur le serveur. Un admin peut changer les rôles ou retirer l'accès.</li>
        </ul>
      </Texte>
      <Texte titre="2. Usage permis">
        <ul>
          <li>Suivre et analyser les comptes Instagram <b>publics</b> liés à l'activité du serveur.</li>
          <li>Partager les chiffres au sein de son serveur.</li>
        </ul>
      </Texte>
      <Texte titre="3. Interdit">
        <ul>
          <li>Suivre une personne privée, harceler, faire du spam ou revendre les données.</li>
          <li>Chercher à voir les données d'un autre serveur, ou à contourner les limites du site et de l'API.</li>
          <li>Partager son accès ou une clé d'API.</li>
        </ul>
      </Texte>
      <Texte titre="4. Données Instagram">
        <p>Les chiffres viennent de relevés de comptes publics. Ils peuvent être en retard ou incomplets (Instagram ne donne pas les vues des photos et peut bloquer un relevé). Le site est fourni tel quel, sans garantie de disponibilité. Chacun reste responsable de son usage, y compris vis-à-vis des règles d'Instagram et de Discord.</p>
      </Texte>
      <Texte titre="5. Changements">
        <p>Ces conditions peuvent évoluer avec le site. La version en cours est indiquée dans Paramètres.</p>
      </Texte>
    </>
  )
}

function Confidentialite() {
  return (
    <>
      <Brouillon />
      <Texte titre="Ce que le site garde sur toi">
        <ul>
          <li>Ton identifiant, ton nom, ton pseudo et ta photo de profil Discord, tes serveurs et ton rôle, ta dernière connexion.</li>
          <li>Ce que tu fais d'important (compte ajouté ou retiré, motif, réglages changés), dans les Logs du site.</li>
          <li>Jamais ton e-mail ni ton mot de passe Discord. La connexion passe par Discord.</li>
        </ul>
      </Texte>
      <Texte titre="Ce qui reste dans ton navigateur">
        <ul>
          <li>Tes préférences (thème, tri, filtres) sur cet ordinateur. « Tout remettre par défaut » les efface.</li>
          <li>Pas de cookie de pub ni de mesure d'audience. La connexion n'est gardée que le temps de l'onglet.</li>
        </ul>
      </Texte>
      <Texte titre="Comptes Instagram suivis">
        <ul>
          <li>Seulement des comptes publics : nom, bio, lien, catégorie, abonnés, publications, stories en ligne.</li>
          <li>Pas l'e-mail ni le téléphone professionnels affichés par certains comptes.</li>
        </ul>
      </Texte>
      <Texte titre="Combien de temps">
        <ul>
          <li>Notifications : 3 jours. Logs du site et appels de l'API : 30 jours. Journal des relevés : 90 jours.</li>
          <li>Relevés détaillés : 180 jours. Le chiffre du jour reste tant que le compte est suivi ou dans la Corbeille.</li>
          <li>Un compte retiré va dans la Corbeille avec ses données ; seuls les développeurs l'effacent pour de bon.</li>
        </ul>
      </Texte>
      <Texte titre="Sécurité et demandes">
        <ul>
          <li>Les mots de passe des relecteurs, les proxys et les webhooks sont chiffrés. Les clés d'API ne sont gardées que sous forme d'empreinte.</li>
          <li>Pour voir ou faire effacer tes données, demande à un admin de ton serveur.</li>
        </ul>
      </Texte>
    </>
  )
}

function Tableau({ titre, lignes }: { titre: string; lignes: Licence[] }) {
  return (
    <Texte titre={titre}>
      <div className="overflow-hidden rounded-lg border">
        <table className="w-full text-xs">
          <tbody className="divide-y">
            {lignes.map(([nom, version, licence, role]) => (
              <tr key={nom}>
                <td className="px-2.5 py-1.5 text-foreground">{nom}{version && <span className="ml-1.5 text-muted-foreground">{version}</span>}</td>
                <td className="px-2.5 py-1.5">{role}</td>
                <td className="px-2.5 py-1.5 text-right font-mono">{licence}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Texte>
  )
}

function Licences() {
  return (
    <>
      <Texte titre="Dinos Tracking">
        <p>Logiciel privé, tous droits réservés. Le code n'est ni libre ni public : pas de copie, de diffusion ou de revente sans accord écrit. Voir le fichier LICENSE.</p>
      </Texte>
      <Tableau titre="Interface" lignes={LICENCES_INTERFACE} />
      <Tableau titre="Serveur" lignes={LICENCES_SERVEUR} />
      <Tableau titre="Hébergement" lignes={LICENCES_HEBERGEMENT} />
      <Texte titre="Marques">
        <p>Instagram est une marque de Meta, Discord une marque de Discord Inc. Le site n'est ni lié ni approuvé par eux.</p>
      </Texte>
    </>
  )
}

export function APropos() {
  const [doc, setDoc] = useState<Doc | null>(null)
  const ouvert = DOCS.find((d) => d.v === doc)
  return (
    <section className="panneau">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
        <div>
          <h3 className="font-medium">À propos</h3>
          <p className="text-sm text-muted-foreground">Dinos Tracking · version {VERSION_SITE} · {DATE_VERSION}</p>
        </div>
        <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-300">Première version</span>
      </div>
      <div className="grid gap-px bg-border sm:grid-cols-2 xl:grid-cols-4">
        {DOCS.map((d) => (
          <button key={d.v} onClick={() => setDoc(d.v)} className="flex flex-col items-start gap-0.5 bg-card px-4 py-3 text-left hover:bg-muted/50">
            <span className="text-sm">{d.titre}</span>
            <span className="text-xs text-muted-foreground">{d.aide}</span>
          </button>
        ))}
      </div>
      <Dialog open={doc != null} onOpenChange={(o) => !o && setDoc(null)}>
        <DialogContent className="max-h-[85vh] gap-4 overflow-y-auto sm:max-w-2xl" overlayClassName="bg-black/50 backdrop-blur-sm">
          <div>
            <DialogTitle>{ouvert?.titre}</DialogTitle>
            <DialogDescription>Dinos Tracking · version {VERSION_SITE}</DialogDescription>
          </div>
          {doc === "nouveautes" && <Nouveautes />}
          {doc === "conditions" && <Conditions />}
          {doc === "confidentialite" && <Confidentialite />}
          {doc === "licences" && <Licences />}
          <div className="flex justify-end">
            <Button variant="outline" size="sm" onClick={() => setDoc(null)}>Fermer</Button>
          </div>
        </DialogContent>
      </Dialog>
    </section>
  )
}
