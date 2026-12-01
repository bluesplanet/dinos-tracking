# Réglages de la collecte : quoi régler, et ce que ça change

Ce qui est réglable dans le site par les développeurs et les admins, et les conséquences selon le nombre de comptes suivis
et de **relecteurs** (les comptes Instagram qui « regardent » les comptes suivis). Les chiffres sont des ordres de grandeur :
la page **Administration › Collecte** recalcule l'estimation en direct avec tes vrais relecteurs et tes vrais réglages.

---

## 1. Ce qu'on peut régler

### Administration › Collecte (développeurs)

| Réglage | Par défaut | Si on augmente | Si on baisse | Risque de blocage Instagram |
|---|---|---|---|---|
| En même temps, au total | 3 | tournées plus courtes | tournées plus longues | ↑ si les relecteurs partagent la même IP |
| En même temps, sur un même proxy | 2 | plus de débit par proxy | moins de débit | **↑↑** : plusieurs comptes sur une même IP = signal fort |
| En même temps, sans proxy | 1 | plus de débit sur l'IP du serveur | — | **↑↑↑** sur un VPS (IP de centre de données) : garder 0 ou 1 |
| Décalage entre deux départs (s) | 20 | départs plus étalés, plus « humains » | démarrage plus rapide | ↓ quand on augmente |
| Pause entre deux comptes (s, min–max) | 4–10 | moins de requêtes par minute, tournées plus longues | tournées plus courtes | **le réglage le plus efficace** : ↓ quand on augmente |
| Publications relues par relevé | 30 | vues à jour sur plus de posts | moins de requêtes par compte | ↑ un peu (plus de pages lues) |
| Publications au 1er relevé | 200 | historique plus complet à l'ajout | ajout plus léger | ↑ à l'import de nombreux comptes |
| Essais par compte | 2 | moins de comptes « en erreur » | erreurs signalées plus vite | ↑ un peu |
| Repos si bloqué (min) | 30 | relecteur mieux protégé | il revient plus vite au travail | ↓ quand on augmente (60 à 120 conseillé) |
| Changer l'IP si un proxy est bloqué | oui | — | — | ↓ (nouvelle IP après un blocage) |
| Relire les publications pendant (jours) | 14 | les vues des pubs plus vieilles restent à jour plus longtemps | moins de pages lues par relevé | ↓ quand on baisse |
| Relevés par jour et par relecteur, au plus | 300 | plus de débit possible | un relecteur s'arrête plus tôt dans la journée | **garde-fou** : comptes + pubs suivies, jamais au-delà (0 = sans limite) |
| Changer l'IP toutes les (min) | 0 (jamais) | IP qui change régulièrement | — | ↓ avec des proxys 4G (30 à 60 min conseillé) |

### Contrôle (développeurs, admins pour leurs serveurs)

| Réglage | Effet |
|---|---|
| Heures des relevés automatiques | nombre de tournées par jour : **le premier facteur du volume** (2 à 3 par jour suffisent en général) |
| Heures calmes | aucune collecte la nuit : moins de requêtes, comportement plus humain |
| Alertes « pubs qui décollent » (relances) | relevés en plus sur quelques comptes : à réserver aux comptes importants |

### Contrôle › Pubs suivies (développeurs)

| Réglage | Par défaut | Effet |
|---|---|---|
| Places par VA / par serveur | 3 / 20 | combien de pubs suivies en même temps |
| Suivre si publiée il y a moins de | 6 h | au-delà, le point « 1 h » n'a plus de sens |
| Durée du suivi | 48 h | la place se libère toute seule à la fin |
| Elle décolle si elle fait N vues en X h | 5 000 en 3 h | déclenche le message Discord et les relances |
| Puis relevée toutes les / relances au plus | 3 h / 4 | budget connu à l'avance |

Coût : un relevé de pub = **1 requête** (au lieu de 3 à 5 pour un compte). Une pub suivie ≈ 4 à 8 relevés en tout.
Les relevés de pubs passent par les mêmes relecteurs que les comptes (mêmes pauses, limites par proxy, pause, heures
calmes) et comptent dans le **plafond par jour et par relecteur** : les deux collectes ne s'additionnent jamais au-delà.

### Moniteur (développeurs)

Lancer une collecte · Pause (les relecteurs finissent leur compte puis attendent) · Annuler (vide la file).
**File et relevés programmés (24 h)** : comptes en file, et heure par heure les relevés de pubs suivies, les relances
« décolle », les relevés programmés par l'API et les tournées automatiques.

### Administration › Intégrations › Bot Discord (développeurs)

| Réglage | Par défaut | Effet |
|---|---|---|
| Répartition des vérifications (s) | 120 | chaque personne est revérifiée à un moment tiré au hasard dans cette fenêtre (sans dépasser le délai) : pas tout le monde en même temps |
| Vérification des accès (s) | 600 (10 min) | délai maximal pour qu'un banni Discord perde l'accès (sans bot) ; plus court = plus de requêtes à Discord, sans lien avec Instagram |
| Jeton du bot | aucun | coupure immédiate de l'accès d'un banni |

---

## 2. Le calcul

- Un relevé de compte prend environ **8 s** (mesuré ensuite sur tes vrais relevés), plus la pause entre deux comptes.
  Avec la pause par défaut (4–10 s, soit 7 s en moyenne) : **~15 s par compte et par relecteur → ~240 comptes / heure / relecteur**.
- Avec une pause plus prudente (10–20 s) : ~23 s par compte → **~155 comptes / heure / relecteur**.
- Un relevé = **3 à 5 requêtes Instagram** (profil, publications, stories).
- Repère prudent : **250 à 300 relevés par jour et par relecteur** au maximum, chacun sur son propre proxy.

**Relecteurs nécessaires ≈ comptes suivis × tournées par jour ÷ 250.**

---

## 3. Exemples selon le nombre de comptes suivis

Hypothèse : un proxy résidentiel ou 4G **par relecteur**, pause 4–10 s.

| Comptes suivis | Tournées / jour | Relecteurs (et proxys) | « En même temps, au total » | Durée d'une tournée | Relevés / jour / relecteur | Risque |
|---|---|---|---|---|---|---|
| 50 | 3 | 1 | 1 | ~13 min | 150 | faible |
| 100 | 3 | 2 | 2 | ~13 min | 150 | faible |
| 200 | 3 | 3 | 3 | ~17 min | 200 | faible |
| 300 | 3 | 4 | 4 | ~19 min | 225 | moyen |
| 500 | 2 | 4 | 4 | ~31 min | 250 | moyen |
| 500 | 3 | 6 | 6 | ~21 min | 250 | moyen |
| 1 000 | 2 | 8 | 8 | ~31 min | 250 | moyen |
| 1 000 | 3 | 12 | 12 | ~21 min | 250 | moyen à élevé (beaucoup de comptes à entretenir) |

Ce qui fait monter le risque, à volume égal :

| Situation | Conséquence |
|---|---|
| 1 seul relecteur pour 300 comptes × 3 tournées (900 relevés / jour) | blocages en quelques jours, tournées de plus d'1 h |
| 4 relecteurs sur **un seul** proxy | même IP pour tous : Instagram les relie, blocages en chaîne |
| Relecteurs sans proxy sur un VPS | « vérification demandée » très vite |
| Pause 1–2 s | débit énorme mais rythme de robot : blocage rapide |
| Import de 300 comptes d'un coup (« Publications au 1er relevé » = 200) | pic de requêtes : importer par lots de 20 à 50 |
| Relances « décolle » sur beaucoup de comptes | relevés en plus toute la journée |

---

## 4. Réglages conseillés

| Profil | Pause | En même temps (total / par proxy / sans proxy) | Décalage | Repos si bloqué | Rotation d'IP |
|---|---|---|---|---|---|
| **Prudent** (conseillé au début, sur un VPS) | 10–20 s | = nombre de relecteurs / 1 / 0 | 30 s | 120 min | si bloqué + toutes les 60 min (4G) |
| **Équilibré** | 6–12 s | = nombre de relecteurs / 1 / 0 | 20 s | 60 min | si bloqué + toutes les 30–60 min (4G) |
| **Rapide** (beaucoup de relecteurs bien « vieillis ») | 4–10 s | = nombre de relecteurs / 2 / 0 | 20 s | 30 min | si bloqué |

Toujours : une **clé 2FA** sur chaque relecteur, des **heures calmes** la nuit, des comptes relecteurs **anciens** et utilisés
normalement de temps en temps, et augmenter le volume petit à petit (une semaine à chaque palier).
