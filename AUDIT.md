# Audit de performance et 2e audit indépendant — 1er décembre 2026 (version 1.3.2)

Rapports : `audits/Audit-performance-Dinos-Tracking-1.3.1.pdf` et `audits/Audit-independant-2-Dinos-Tracking-1.3.1.pdf`.

## Performances (mesuré sur une base de test de 500 comptes, ~1,2 million de relevés)

| Page / calcul | Avant | Après | Comment |
|---|---|---|---|
| Performances › Top (1 à 90 j) | 3,8 à 4,6 s | 0,6 à 1,1 s, puis instantané 3 min | Un relevé par publication lu dans l'index (`LATERAL … LIMIT 1`) au lieu de trier toute la table ; résultat gardé 3 min. Chiffres identiques. |
| Performances › Analyse (90 j) | 12,9 s | 4,4 s, puis instantané 2 min | Répartition « heure par heure » par tableau de différences (2 à 3 opérations par écart au lieu d'une par heure). Résultat identique à l'arrondi près. |
| Vue globale 7 / 30 / 90 j | 278 / 365 / 686 ms | 90 / 141 / 222 ms | Index de date utilisés, courbe des abonnés calculée une fois, « urgents » sans recalculer la liste ; gardée 30 s. Chiffres identiques. |
| Liste des comptes | 97 ms | 30 ms | Dernier relevé lu dans l'index. Identique. |
| 1er chargement du site | 352 Ko (gzip) | 222 Ko | Pages d'administration, Moniteur, Performances, Contrôle… chargées à l'ouverture. |
| Fichiers du site | revalidés | gardés 1 an | `/assets` : `Cache-Control: immutable` (noms à empreinte). |
| Temps réel pendant une collecte | Moniteur jusqu'à 2/s, Top toutes les 15 s | Moniteur 1 / 2 s, Top 1 / min, Analyse 1 / 2 min | Rechargements espacés ; images chargées à l'affichage (`loading="lazy"`). |

## 2e audit indépendant

| # | Problème | Correction |
|---|---|---|
| C1 ✅ | La CI restait verte quand un test affichait ECHEC. | La CI échoue si un test plante ou affiche ECHEC. |
| C2 ✅ | Les imports contournaient la limite d'ajouts ; les lectures ratées ne comptaient pas dans le plafond. | 600 comptes importés par 24 h et par personne ; toute lecture (réussie ou ratée) compte. |
| C3 ✅ | La limite d'alertes pouvait être contournée en modifiant une alerte. | Revérifiée à chaque changement de type ou de serveur. |
| C4 ✅ | Une seule adresse IP pouvait épuiser le plafond global d'appels à Discord. | 10 jetons inconnus par minute et par IP, avant le plafond global. |
| C5 ✅ | Impossible de confier les comptes d'un VA banni à un autre VA. | Corbeille : bouton « Donner à un autre VA » (membre actif du serveur). |
| C6 ✅ | Suivre une pub par identifiant révélait si elle existait ailleurs. | Même message dans tous les cas. |
| C7 ✅ | La Corbeille indiquait si un compte était suivi sur un autre serveur. | Seulement parmi les serveurs de l'admin. |
| C8 ✅ | Un nom Instagram repris par un autre compte mélangeait deux historiques. | Le compte est retrouvé par son identifiant Instagram ; l'ancien porteur du nom garde ses données sous un nom libre. |
| C9 ✅ | Relais des photos de recherche sans taille maximale. | 5 Mo au plus, types d'image connus. |
| C10 ✅ | Un seul calcul d'Analyse à la fois pour tout le site. | Un verrou par demande, 2 analyses lourdes en même temps au plus. |
| C11 ✅ | Vue globale sans cache. | Gardée 30 s, vidée quand des comptes changent. |
| C12 ✅ | Connexions à la base imbriquées au chargement d'une personne. | Lectures faites hors de la transaction. |
| C13 ✅ (+ S14 partiel) | Connexions temps réel sans limite. | 20 onglets au plus par personne. ⏳ Fermeture immédiate au bannissement : à faire. |
| C14 ✅ | Tournée prévue entre 2 h et 3 h perdue au passage à l'heure d'été. | Elle part à 3 h. |
| C15 ✅ | `chown` ignoré dans la mise à jour ; CI sans droits limités. | Échec clair si `chown` rate ; CI en lecture seule (`permissions: contents: read`). |

---

# Suite de l'audit indépendant — 1er décembre 2026 (version 1.3.1)

L'audit indépendant (PDF : `audits/Audit-independant-Dinos-Tracking-1.3.0.pdf`) a confirmé 42 des 47 correctifs,
trouvé 5 correctifs partiels et 19 nouveaux points (A1 à A19). Tous traités dans la 1.3.1 :

| # | Problème | Correction |
|---|---|---|
| A1 ✅ (+ S2) | Le temps réel et `/api/token` échappaient à la limite par IP : risque de bannissement du site par Discord. | Même limite par IP dans le WebSocket ; `/api/token` : 10 par minute et par IP ; plafond global de 120 appels à Discord par minute pour des jetons inconnus. |
| A2 ✅ (+ B5) | Ajouts de comptes sans limite ; les lectures hors tournée ne comptaient dans le plafond du jour que 60 s. | 60 ajouts par heure et par personne ; chaque lecture hors tournée notée en base (`lectures_relecteurs`) et comptée dans le plafond. |
| A3 ✅ | Alertes sans limite (les « créneau » forcent des relevés prioritaires). | 25 alertes par serveur, dont 6 « créneau » au plus. |
| A4 ✅ (+ F1) | Rafales de requêtes pendant une collecte. | État de la collecte gardé 2 s côté serveur ; lecture au plus toutes les 3 s par onglet ; une seule attente par onglet quel que soit le nombre de clics. |
| A5 ✅ | Analyse : tout chargé en mémoire, sans limite d'appels. | Un seul calcul à la fois, résultat gardé 2 min. ⏳ Calcul en SQL : à faire si la base devient très grande. |
| A6 ✅ | Bannir effaçait les comptes de la personne et leur historique. | Ses comptes partent dans la Corbeille (motif « Propriétaire banni du serveur »). |
| A7 ✅ (+ B1) | Téléchargements d'images avec la base ouverte (ajout, pub suivie, Vue globale) ; pas de taille maximale. | Toujours téléchargées avant d'ouvrir la base ; 5 Mo au plus ; types d'image connus seulement ; attente d'un relecteur réduite à 20 s. |
| A8 ✅ | Un compte en pause d'un autre VA pouvait être repris en le réajoutant. | Refusé : seul un admin le remet ou le donne. |
| A9 ✅ | Pas d'en-têtes de sécurité. | CSP, `nosniff`, refus d'affichage dans un cadre, Referrer-Policy, HSTS (Caddy) ; images servies seulement avec un type d'image connu. ⏳ Session propre au site (cookie) au lieu du jeton Discord : à faire. |
| A10 ✅ | Docker : tout en root, proxy cru sur tout un réseau. | Site lancé avec un utilisateur sans droits (uid 10001) ; réseau Docker fixe, seul Caddy (172.29.0.10) est cru ; scripts VPS adaptés. ⏳ Sauvegardes hors du serveur : à organiser (voir DEPLOIEMENT.md). |
| A11 ✅ | Un VA désactivé sur un serveur recevait encore les notifications de ses anciens comptes. | Seulement sur les serveurs où il a encore accès. |
| A12 ✅ (+ S5) | Deux messages différents révélaient si un compte était suivi ailleurs. | Le même message partout. |
| A13 ✅ | Deux ajouts du même compte au même moment : le dernier prenait le compte. | La base refuse de changer de propriétaire ; le 2e reçoit « déjà suivi ». |
| A14 ✅ | « Relever @Nom » pouvait lancer une tournée vide. | Nom nettoyé avant la file. |
| A15 ✅ | Index manquants. | `suivis(compte_id)`, `notifications(alerte_id)`, `notifications(compte_id)`, `relances_releves(compte_id)`, `pubs_suivies(compte_id)`, `historique_legendes(pk)`. |
| A16 ✅ | Les alertes relisaient toute la table des publications toutes les 2 min. | 60 derniers jours seulement ; dernier post lu dans l'index. |
| A17 ✅ | API publique : comptage des 24 h à chaque appel ; réserve gardée 5 min après une erreur. | Comptage relu au plus toutes les 30 s ; réserve libérée même en cas d'erreur. |
| A18 ✅ | Changement d'heure : une minute du planificateur pouvait être sautée. | Minutes calculées en UTC. |
| A19 ✅ | Aucun test automatique. | GitHub Actions : tests backend (PostgreSQL de test) et interface (types + build) à chaque envoi. ⏳ Migrations numérotées et découpage des gros fichiers : à faire. |

---

# Audit du 1er décembre 2026 (version 1.3.0)

Trois relectures indépendantes en parallèle (sécurité et droits, bugs et performances du serveur, interface),
puis chaque point vérifié dans le code avant correction. ✅ = corrigé, ⏳ = connu, pas encore corrigé.

## Sécurité

| # | Problème | Correction |
|---|---|---|
| S1 ✅ | Un jeton Discord donné à **une autre application** (un autre site, un bot) ouvrait une session ici. | Le site demande à Discord (`/oauth2/@me`) quelle application a donné le jeton : refus si ce n'est pas la sienne, ou sans l'accès « serveurs ». |
| S2 ✅ | Des jetons inventés en boucle faisaient appeler Discord à chaque fois (risque de bannissement de l'IP du serveur par Discord). | Forme du jeton vérifiée avant tout appel, refus gardés 60 s, 20 échecs au plus par IP et par 10 min (puis 429). |
| S3 ✅ | « Tester les sessions » montrait les noms des relecteurs aux admins et pouvait être lancé en boucle. | Réservé aux développeurs. |
| S4 ✅ | Un membre pouvait lancer des imports en parallèle et des lectures de liens sans limite (comptes relecteurs épuisés pour tous). | Un import à la fois par personne ; 20 liens de pub lus par heure et par personne. |
| S5 ✅ | Suivre une pub par lien révélait si un compte était suivi sur un autre serveur, et enregistrait la pub avant de vérifier les droits. | Lecture Instagram hors transaction, droits vérifiés avant d'enregistrer, même message dans tous les cas. |
| S6 ✅ | Le bannissement d'un admin par un développeur pouvait être levé par un autre admin. | Niveau du bannissement gardé (`membres.banni_niveau`) : seul quelqu'un au-dessus peut le lever. |
| S7 ✅ | API publique : des appels envoyés en même temps dépassaient les quotas (comptes ajoutés, relevés). | Quantités réservées pendant l'appel (verrou) : la limite tient même en parallèle. |
| S8 ✅ | Chaque appel anonyme à l'API publique écrivait une ligne en base. | Seuls les appels avec une clé valide sont notés. |
| S9 ✅ | Un membre pouvait reprendre un compte mis à la corbeille par un autre en le réajoutant. | Refus : seul un admin le remet (Corbeille › Remettre). |
| S10 ✅ | Un VA pouvait arrêter le suivi d'une pub lancé sur un autre serveur (même compte suivi aux deux endroits). | On n'arrête que les suivis de son serveur (ou les siens). |
| S11 ✅ | Moniteur : un admin pouvait annuler les relevés programmés ou les relances d'un autre serveur. | Serveur du relevé / de l'alerte vérifié. |
| S12 ✅ | `/api/releve` donnait le nom de qui a lancé la tournée à tout le monde. | Nom et identifiant masqués pour les autres. |
| S13 ✅ | Docker : l'IP notée dans les appels API pouvait être falsifiée (`--forwarded-allow-ips *`). | Seul le réseau Docker (Caddy) est cru. |
| S14 ⏳ | Une page ouverte d'une personne bannie reçoit encore les noms des signaux temps réel (pas de données) jusqu'à sa fermeture. | À faire : fermer la connexion temps réel au bannissement. |

## Bugs et performances du serveur

| # | Problème | Correction |
|---|---|---|
| B1 ✅ | Un relevé gardait une connexion à la base (et le verrou du compte) pendant le téléchargement de jusqu'à 150 miniatures. | Images téléchargées avant la transaction ; la transaction ne fait plus qu'écrire. |
| B2 ✅ | `journal_releves` sans index sur la tournée ni le relecteur (≈ 40 lectures complètes par affichage du Moniteur). | Index `(tournee_id)` et `(relecteur_id, fin)`. |
| B3 ✅ | Un relecteur pouvait faire deux connexions Instagram en même temps (risque de blocage). | Seul le superviseur connecte ; le relecteur rend sa tâche et attend. |
| B4 ✅ | Analyse de Performances : le fuseau était relu des millions de fois sur 90 jours. | Lu une seule fois. ⏳ Les relevés détaillés restent chargés en mémoire (à agréger en SQL si la base grossit beaucoup). |
| B5 ✅ | Recherche, ajout, import, pubs suivies utilisaient aussi des relecteurs au repos, en rotation d'IP ou à leur plafond, sans compter dans le plafond. | Seulement les relecteurs connectés et disponibles ; ces lectures comptent dans le plafond du jour. |
| B6 ✅ | Un changement d'IP raté laissait le relecteur repartir aussitôt sur l'IP freinée. | Repos, comme sans rotation. |
| B7 ✅ | Un relevé programmé par l'API pouvait être perdu si son lancement échouait. | Il repasse « programmé » et est repris au tour suivant. |
| B8 ✅ | La liste des comptes triait toute la table des relevés et des publications à chaque affichage. | Calculs limités aux comptes visibles. |
| B9 ✅ | Les alertes rechargeaient toutes les pages ouvertes toutes les 2 minutes, même sans changement. | Pages prévenues seulement si les notifications changent. |
| B10 ✅ | Résumé du soir envoyé après minuit : il résumait la nouvelle journée (≈ 0). | Il résume la journée prévue. |
| B11 ✅ | Alertes « créneau » finissant tard le soir : vérification perdue à minuit. | Le créneau d'hier est encore vérifié après minuit. |
| B12 ✅ | Plafond par relecteur et compteur « aujourd'hui » : jour du serveur PostgreSQL, pas du site. | Jour du fuseau du site. |
| B13 ✅ | Requêtes des alertes et de Discord sans index sur la date des publications. | Index `publie_le` et `premier_vu_le`. |
| B14 ✅ | « Hors norme » : deux requêtes par publication récente, toutes les 2 minutes. | Deux requêtes en tout. |
| B15 ✅ | Pub suivie arrêtée à la main pendant un relevé : repassée « terminée » avec un 2e message Discord. | Elle reste « arrêtée ». |
| B16 ✅ | Discord : une réponse 429 sans JSON faisait réessayer à l'infini. | Attente de 2 s par défaut. |
| B17 ✅ | Durée moyenne d'un relevé faussée par les relevés de pubs suivies (estimations trop optimistes). | Seuls les relevés de comptes comptent. |
| B19 ✅ | Le temps réel pouvait s'arrêter sans bruit ; une page lente retardait toutes les autres. | Tâche relancée et notée dans les logs ; 2 s au plus par page. |
| B20 ✅ | Une erreur dans l'attribution des proxys bloquait tout le tour du superviseur. | Isolée, le reste du tour continue. |
| B21 ✅ | Pubs suivies terminées et stories gardées pour toujours. | Ménage à 180 jours. |
| B18 ⏳ | Un compte remis en file pendant qu'il est relevé peut sortir de la nouvelle tournée. | À faire (cas rare, sans perte de données). |

## Interface

| # | Problème | Correction |
|---|---|---|
| F1 ✅ | Pendant une collecte, les boucles de suivi se multipliaient (jusqu'à des centaines de requêtes par seconde). | Une seule boucle à la fois. |
| F2 ✅ | Changer vite de compte pouvait afficher les données de l'ancien, et le favori agissait sur le mauvais. | Réponses arrivées en retard ignorées (`lib/reponses.ts`) ; le favori agit sur la fiche affichée. |
| F3 ✅ | Intégrations : changer vite de serveur pouvait écrire les réglages Discord d'un serveur sur un autre. | Réponses en retard ignorées ; une modification n'affiche que le serveur concerné. |
| F4 ✅ | Vue globale, Performances, Logs, Équipe, Utilisateurs : une réponse lente pouvait écraser la plus récente. | Même garde partout. |
| F5 ✅ | Les pages lourdes se rechargeaient après chaque compte relevé. | Au plus une fois toutes les 5 à 30 s (`useTempsReel(..., délai)`). |
| F6 ✅ | Un compte ouvert par lien était remplacé par le premier de la liste. | Il reste ouvert. |
| F7 ✅ | Un lien mal formé (`/comptes/@50%off`) ou une valeur abîmée dans le navigateur donnait une page blanche. | Lecture protégée + filet de sécurité qui affiche un message. |
| F8 ✅ | Changer de fuseau était annulé à l'affichage suivant ; erreur de fuseau effacée par un rechargement. | Corrigés. |
| F9 ✅ | Page interdite après un changement de rôle : « retour » y ramenait sans fin. | Redirection sans historique. |
| F10 ✅ | `/moi` demandé deux fois à chaque signal. | Une fois. |
| F11 ✅ | « Lancer une collecte » proposé en mode « Voir comme » (lecture seule). | Bouton désactivé. |
| F12 ✅ | Ajout d'un compte : le propriétaire choisi restait celui de l'ancien serveur. | Remis à soi au changement de serveur. |
| F13 ✅ | Paramètres et liste des comptes n'avaient pas les mêmes tris. | Une seule liste. |
| F14 ✅ | Message « import terminé » en double (effet dans un calcul d'état). | Corrigé. |
| F15 ⏳ | Petits calculs répétés sur de longues listes à chaque frappe (bulles « nouveaux », panneau d'import). | Sans effet visible aujourd'hui ; à optimiser si les listes dépassent quelques milliers de comptes. |

---

# Incohérences et manques — 24 novembre 2026

Relecture complète du projet (backend + interface). Points classés du plus important au moins important.
✅ = corrigé le 24/11/2026. **Les 27 points sont corrigés.** Tests : `backend/tests/test_audit.py` (1 à 14), `test_audit2.py` (15 à 27).

## Prioritaires : tous corrigés

| # | Problème | Correction faite |
|---|---|---|
| 1 ✅ | Le Moniteur montrait à tout admin les comptes de tous les serveurs, les relecteurs, l'IP et le pays des proxys. | Pour un admin : seuls les comptes de ses serveurs gardent leur nom (« autre serveur » sinon), relecteurs anonymes (« Relecteur 1 »), ni proxys ni IP, nom des autres lanceurs masqué (`Api/masquage.py`). Les devs voient tout. |
| 2 ✅ | Contrôle montrait l'historique des tournées, les relecteurs et les comptes en erreur des autres serveurs. | Même masquage que le Moniteur. |
| 3 ✅ | « Freiné par Instagram » mettait le compte en « Relevé raté » (alertes et Discord pour rien). | FeedbackRequired traité comme un blocage du relecteur, pas du compte. |
| 4 ✅ | Un compte ajouté, pas encore relevé, était aussitôt « Pas de pub ». | Ignoré tant qu'il n'a jamais été relevé. |
| 5 ✅ | Un serveur désactivé était encore relevé et recevait toujours les messages Discord. | Serveur désactivé : plus de relevé, d'alerte ni de message Discord. |
| 6 ✅ | Un VA voyait les noms des alertes des autres serveurs dans ses Paramètres. | Seulement celles de ses serveurs (et celles de tous les serveurs). |
| 7 ✅ | Photos accessibles sans connexion avec des adresses devinables. | Adresses signées (impossible à deviner) ; les 534 images existantes ont été converties au démarrage. |
| 8 ✅ | Sessions Instagram des relecteurs en clair, jamais effacées. | Chiffrées avec la clé du site (les anciennes le sont à la 1re lecture) ; session et profil Chrome effacés avec le relecteur ; nom du relecteur vérifié. |
| 9 ✅ | Clé de chiffrement perdue = nouvelle clé créée en silence, secrets illisibles. | Le site refuse de démarrer avec un message clair si la base a des secrets et que la clé manque. |
| 10 ✅ | Une connexion PostgreSQL ouverte à chaque requête. | Pool de connexions (25 au plus, réutilisées) — `psycopg-pool` ajouté à `requirements.txt`. |
| 11 ✅ | Tables qui grossissaient sans fin. | Ménage quotidien (`Services/menage.py`) : détail des relevés 180 j, journal des relevés 90 j, tournées 180 j, relances 7 j, relevés programmés 90 j, appels API 30 j, images inutilisées. |
| 12 ✅ | « Nouvelle pub » ratait les posts trouvés plus de 12 h après leur publication. | Se base sur « première fois vu » (posts de moins de 3 jours, pas ceux du tout 1er relevé d'un compte). |
| 13 ✅ | Le planificateur pouvait sauter une minute (relevé automatique ou créneau manqué). | Chaque minute écoulée depuis le passage précédent est vérifiée. |
| 14 ✅ | « Vues » de la Vue globale ≠ « vues gagnées » de Performances et du résumé Discord. | Le chiffre de la Vue globale s'appelle maintenant « Vues des posts publiés ». |

Corrigés en même temps : un compte remis en suivi après une pause est revérifié par « texte requis » ; une alerte « tous les serveurs » ne vise plus les comptes en pause partout.

## Moins urgents : tous corrigés (vérifiés par `backend/tests/test_audit2.py`)

| # | Problème | Correction faite |
|---|---|---|
| 15 ✅ | Pas de limite sur « Relever » : un VA pouvait relancer des tournées en boucle. | Par personne : 4 tournées complètes et 60 relevés de compte par heure (devs sans limite), message clair avec le temps d'attente. |
| 16 ✅ | L'état d'un import était lisible par n'importe qui ; caches jamais vidés. | Seul celui qui a lancé l'import (ou un dev) le voit ; imports finis oubliés après 1 h ; jetons Discord expirés oubliés. |
| 17 ✅ | `/docs` et `/openapi.json` du site interne étaient publics. | Coupés. La doc publique reste celle de l'API : `/dinos-tracking-v1/docs`. |
| 18 ✅ | Relais local vers les proxys SOCKS jamais fermé ni protégé. | Protégé par un mot de passe tiré au hasard (donné à Chrome par le site, vérifié avec un vrai Chrome) ; l'ancien relais est fermé quand le mot de passe du proxy change. |
| 19 ✅ | Un compte déjà en file changeait de tournée : l'ancienne se fermait trop tôt, avec des chiffres faux. | Il garde sa tournée. |
| 20 ✅ | Un compte renommé vers un nom déjà en base échouait à chaque relevé. | L'autre compte prend « nom~id » jusqu'à son prochain relevé ; si c'est le même compte Instagram en double, l'ancien nom est gardé et un avertissement va dans les Logs. |
| 21 ✅ | Décalage d'un jour vers minuit (fuseau de PostgreSQL au lieu de celui du site). | API V1, alertes et Data utilisent le fuseau du site. |
| 22 ✅ | Réglages `perte_urgente` et `jours_inactif` sans usage. | Retirés. |
| 23 ✅ | Code mort. | 9 routes jamais appelées retirées (les fonctions restent pour l'outil `tracking.py`), division par zéro corrigée, types et imports inutilisés retirés, colonne jamais remplie supprimée. |
| 24 ✅ | Listes incomplètes (Data, Logs). | Data liste toutes les tables de la base (rôle de chacune) ; Logs connaît les sources Imports, Discord, API REST, clés API, ménage. |
| 25 ✅ | Une alerte qui vise des VA affichait « N compte(s) ». | Affiche « N VA ». |
| 26 ✅ | Liens des reels différents selon les pages. | Une seule fonction (`Services/liens.py`) : reels en `/reel/`, le reste en `/p/`, partout. |
| 27 ✅ | Commentaires « heure de Paris », `TYPES_ETAT` en double avec deux sens. | Commentaires à jour ; celui de Discord s'appelle `TYPES_UNE_FOIS`. |

## Corrigé avant (24/11/2026)

- ✅ API : limites réglées par un admin plafonnées par le site ; appels refusés (429) hors quota ; `/notifications` (défaut 7 > max 3) ; commentaires `/api/v1`.
- ✅ Tests rangés dans `backend/tests` ; doc de déploiement complétée (un seul worker, tests).
- ✅ Activité Discord supprimée (SDK, code, réglages du tunnel).

## Vérifié conforme

- Webhooks Discord et mots de passe / 2FA / proxys chiffrés, jamais renvoyés au navigateur.
- Clés API : seulement l'empreinte en base, isolées par serveur.
- Jeton WebSocket jamais dans l'adresse. E-mail et téléphone publics jamais stockés.
- « Voir comme » : lecture seule. Intégrations : isolation par serveur correcte.
