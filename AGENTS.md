# AGENTS.md — à lire par tout agent (IA ou humain) qui travaille sur ce dépôt

**Dinos Tracking** : site de suivi de comptes Instagram publics pour des serveurs Discord partenaires.
Backend FastAPI + PostgreSQL (`backend/App`), interface React 19 + shadcn + Tailwind v4 (`frontend`), relevés Instagram par des
comptes « relecteurs » (instagrapi + Playwright), API REST publique « Dinos Tracking V1 » sous `/dinos-tracking-v1/`.
Version **1.3.2** (1er décembre 2026 ; 1.0.0 = première version, 24 novembre 2026). Logiciel privé : `LICENSE` ; dépendances : `LICENCES-TIERCES.md`.

## Déployer

- **Agent de déploiement : suivre `DEPLOIEMENT-AGENT.md`, étape par étape.** Rien d'autre n'est nécessaire.
- Guide détaillé pour les humains : `DEPLOIEMENT.md`. Scripts du VPS : `scripts/vps/` (préparer, configurer, vérifier,
  sauvegarder, mettre à jour, importer une base).

## Règles

- Secrets : jamais affichés, jamais committés (`backend/App/.env`, `.env`, `Core/sessions`, `Core/navigateur_profils`).
  `TRACKING_CLE_CHIFFREMENT` ne doit jamais être perdue ni changée.
- Isolation entre serveurs : un admin ne voit et ne modifie que ses serveurs ; une clé d'API, un webhook Discord, une alerte
  appartiennent à un serveur. Toute nouvelle route doit le respecter (voir `Api/masquage.py`, `filtre_suivis`, `_admin_du_serveur`).
- Interface en français, textes courts, pas d'emoji. Un seul worker uvicorn (état en mémoire).
- Les tests (`backend/tests/test_*.py`) **effacent la base** visée par `TEST_DATABASE_URL` : jamais sur une vraie base.

## Commandes

```powershell
# Backend (depuis backend/App)
..\..\.venv\Scripts\python.exe -X utf8 -m uvicorn main:app --port 8020
# Tests (depuis backend/App, TEST_DATABASE_URL = base de test vide)
..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_api.py
# Interface (depuis frontend)
$env:VITE_CONFIG_NATIVE_IGNORE_WARNING="true"; npm run build      # tsc -b && vite build
```

## Repères

- Schéma de la base : `backend/App/database.py` (créé / migré au démarrage). Réglages : `Services/reglages.py`.
- Alertes : `Services/alertes.py` ; Discord : `Services/discord.py` ; API V1 : `Api/routes_v1.py` + `Services/api_publique.py`.
- Pubs suivies : `Services/pubs_suivies.py` (table `pubs_suivies`, relevé d'UNE pub = `collecte.relever_publication`,
  passé par les relecteurs dans `Api/releves.py` avant les comptes ; doublons refusés par un index unique ; places).
  Métriques d'un compte et nuage : `Services/metriques.py` (route `/comptes/{u}/metriques`). Moniteur › File : `/moniteur/file`.
  Plafond de relevés par relecteur et par jour : réglage `releves_max_jour` (comptes + pubs). Test : `test_pubs_suivies.py`.
- Un développeur n'est admin que des serveurs dont il est membre sur Discord (pour gérer un serveur, y être).
- Accès : `Api/auth.py` (serveurs Discord revérifiés toutes les 10 min par défaut, réglable ; il faut être membre non banni d'un serveur partenaire,
  développeurs compris). Bot facultatif `Services/bot_discord.py` (jeton chiffré dans la table `secrets`, réglé dans
  Administration › Intégrations › Bot Discord) : coupe l'accès à l'instant d'un bannissement.
- Points d'audit traités : `AUDIT.md`.
- Version : `frontend/src/lib/apropos.ts` (site, affichée dans Paramètres › À propos) et `VERSION` de `Services/api_publique.py` (API).
