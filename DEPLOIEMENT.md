# Déployer Dinos Tracking

Guide pour mettre le site en ligne sur un serveur, avec **sa propre adresse** (ex. `https://tracking.mon-domaine.fr`), sans aide.
Dans tout ce guide, remplace `tracking.mon-domaine.fr` par ton adresse.

> **Agent ou personne qui déploie sans aide : suivre `DEPLOIEMENT-AGENT.md`**, étape par étape (commandes, résultat attendu,
> quoi faire en cas d'échec, points où il faut un humain). Ce guide-ci donne le détail.

Le site = une seule application Python (FastAPI) qui sert à la fois :

- l'interface (React, construite dans `frontend/dist`) : `https://tracking.mon-domaine.fr/` ;
- les routes internes du site : `https://tracking.mon-domaine.fr/api/...` ;
- l'API REST publique **Dinos Tracking V1** : `https://tracking.mon-domaine.fr/dinos-tracking-v1/` (doc : `.../dinos-tracking-v1/docs`) ;
- les tâches de fond : relevés Instagram (publications et stories), alertes, messages Discord, relevés programmés.

Il lui faut une base **PostgreSQL** et, pour connecter les comptes « relecteurs » Instagram, **Chrome, Edge ou Chromium**.

> Un seul processus à la fois, avec **un seul worker uvicorn** (ne pas mettre `--workers 2` ou plus) : les tâches de fond,
> les limites par minute de l'API et les connexions des relecteurs sont gardées en mémoire. Ne lance pas non plus deux copies
> du site sur la même base.

---

## 1. L'adresse du site

Le site a une adresse publique en HTTPS (obligatoire : la connexion Discord et l'API passent par là). Elle doit être la **même** à 4 endroits :

| Où | Quoi mettre |
|---|---|
| Ton hébergeur de nom de domaine (DNS) | un enregistrement **A** `tracking` → l'adresse IP du serveur (et **AAAA** si IPv6) |
| Discord Developer Portal → ton application → **OAuth2 → Redirects** | `https://tracking.mon-domaine.fr/` (avec la barre finale, exactement) |
| `backend/App/.env` | `TRACKING_URL_PUBLIQUE=https://tracking.mon-domaine.fr` (sans barre finale) |
| Le proxy HTTPS (Caddy) | `tracking.mon-domaine.fr` (avec Docker : `DOMAINE=tracking.mon-domaine.fr`, voir section 3) |

`TRACKING_URL_PUBLIQUE` sert à la documentation et aux exemples de l'API (sans elle, ils montreraient l'adresse de la page ouverte,
par exemple `http://localhost:8020` si on ouvre le site sur le serveur lui-même). Un développeur peut aussi la changer depuis le site :
Administration › Intégrations › API REST › Présentation.

Changer d'adresse plus tard : changer les 4 endroits, puis redémarrer le site.

---

## 2. Ce qu'il faut avant de commencer

| Élément | Où le trouver |
|---|---|
| Un VPS | Linux (Ubuntu conseillé), voir la section 3.1 ; ports **80** et **443** ouverts sur Internet |
| Un nom de domaine | chez n'importe quel registrar ; l'enregistrement DNS de la section 1 |
| Une application Discord | <https://discord.com/developers/applications> → New Application |
| Application ID | General Information |
| Client Secret | OAuth2 → Reset Secret (à garder secret) |
| Ton ID Discord (développeur) | Discord → Paramètres → Avancés → Mode développeur, puis clic droit sur ton nom → Copier l'identifiant |
| Des comptes Instagram « relecteurs » | des comptes dédiés (pas des comptes perso), ajoutés ensuite dans Administration › Comptes |

---

## 3. Sur un VPS (recommandé)

Le site tourne avec Docker : PostgreSQL, le site, et **Caddy** qui le sert sur ton adresse avec un certificat HTTPS automatique
(Let's Encrypt). Tout se fait en SSH sur le VPS.

### 3.1 Choisir le VPS

| | Minimum | Conseillé |
|---|---|---|
| Système | Ubuntu 22.04 / 24.04 ou Debian 12 | Ubuntu 24.04 LTS |
| Processeur | 2 vCPU | 2 à 4 vCPU |
| Mémoire | 2 Go (+ 2 Go de swap, mis par le script) | 4 Go |
| Disque | 25 Go SSD | 40 Go SSD (la base grossit avec les relevés, les images et l'historique) |

> **Instagram et l'adresse IP du VPS.** Un VPS a une adresse IP de centre de données : Instagram s'en méfie bien plus que d'une
> connexion de maison, et bloque plus vite les comptes relecteurs qui passent par elle. Sur un VPS, fais passer **chaque relecteur
> par un proxy** résidentiel ou 4G (Administration › Proxys, ils se règlent comme sur le PC). Sans proxy, attends-toi à des
> « Bloqué par Instagram (vérification demandée) ».

### 3.2 Préparer le VPS (une fois)

Connecte-toi en SSH (`ssh root@IP-du-VPS`), puis :

```bash
# Le dépôt est privé : le VPS y accède avec une CLÉ DE DÉPLOIEMENT (lecture seule, ce dépôt seulement).
# Les mises à jour (git pull) marchent ensuite toutes seules, sans jeton ni mot de passe.
ssh-keygen -t ed25519 -N "" -f ~/.ssh/dinos_tracking -C "deploiement dinos-tracking"
cat >> ~/.ssh/config <<'FIN'
Host github.com
  IdentityFile ~/.ssh/dinos_tracking
  IdentitiesOnly yes
FIN
cat ~/.ssh/dinos_tracking.pub
# -> GitHub : le dépôt > Settings > Deploy keys > Add deploy key > coller, SANS « Allow write access »

ssh -o StrictHostKeyChecking=accept-new -T git@github.com    # « successfully authenticated » (le code de sortie 1 est normal)
git clone git@github.com:<compte>/dinos-tracking.git /srv/dinos-tracking
cd /srv/dinos-tracking

# Pare-feu (SSH, HTTP, HTTPS seulement), swap, Docker, mises à jour de sécurité automatiques, fuseau horaire
bash scripts/vps/preparer-vps.sh
```

Conseillé : se connecter en SSH avec une clé (et plus avec un mot de passe).

### 3.3 Régler et lancer

```bash
cd /srv/dinos-tracking

# Écrire les deux fichiers de réglages (backend/App/.env et .env, en 600, aucun secret affiché)
DOMAINE=tracking.mon-domaine.fr DISCORD_CLIENT_ID=ton-application-id DISCORD_CLIENT_SECRET=ton-client-secret DISCORD_DEVELOPPEURS=ton-id-discord   bash scripts/vps/configurer.sh
# (refuse de remplacer un .env qui a déjà une clé de chiffrement ; FORCER=1 change le reste et garde la clé)
# À la main si besoin : backend/App/.env.example (DISCORD_*) et un .env avec DOMAINE, POSTGRES_PASSWORD, VITE_DISCORD_CLIENT_ID.

# Construire et lancer (le DNS de la section 1 doit déjà pointer vers ce VPS)
docker compose up -d --build
docker compose logs -f site     # « Application startup complete » = prêt (Ctrl+C pour quitter les logs)
docker compose logs caddy       # « certificate obtained successfully » = HTTPS prêt
```

Le site est alors sur `https://tracking.mon-domaine.fr`. Le port 8020 n'est ouvert que sur le VPS lui-même (pour dépanner) :
tout passe par Caddy. Les trois services redémarrent seuls si le VPS redémarre.

Pour tout vérifier d'un coup (services, base, HTTPS, DNS, disque, pare-feu, sauvegarde) : `bash scripts/vps/verifier.sh`
(une ligne OK / ECHEC par point ; code de sortie 0 si tout est bon).

### 3.4 Reprendre les données du PC actuel (si le site tournait déjà ailleurs)

1. Sur le PC : `powershell -ExecutionPolicy Bypass -File scripts\sauvegarder.ps1` → un fichier `sauvegardes\tracking-....dump`.
2. Copier sur le VPS **ce fichier** et **le `backend\App\.env` du PC** (il contient `TRACKING_CLE_CHIFFREMENT` : sans lui, les mots de
   passe des relecteurs, proxys et webhooks de la base sont illisibles) :
   ```powershell
   scp sauvegardes\tracking-AAAA-MM-JJ_HHMM.dump root@IP-du-VPS:/root/
   scp backend\App\.env root@IP-du-VPS:/srv/dinos-tracking/backend/App/.env
   ```
   Sur le VPS, dans ce `.env`, garder `TRACKING_CLE_CHIFFREMENT`, `DISCORD_*` ; `DATABASE_URL` est remplacé par Docker.
3. Sur le VPS :
   ```bash
   cd /srv/dinos-tracking && bash scripts/vps/importer-base.sh /root/tracking-AAAA-MM-JJ_HHMM.dump
   ```
4. Les relecteurs se reconnectent tout seuls (nouvelle adresse IP : Instagram peut demander une vérification, voir 3.1).
   Arrêter ensuite le site sur le PC : **jamais deux sites sur les mêmes comptes relecteurs en même temps**.

### 3.5 Sauvegardes automatiques

```bash
crontab -e      # puis ajouter la ligne :
0 4 * * * cd /srv/dinos-tracking && bash scripts/vps/sauvegarder.sh >> /var/log/sauvegarde-tracking.log 2>&1
```

Une sauvegarde par nuit dans `/srv/sauvegardes-tracking`, les 14 dernières gardées. Elles restent sur le VPS : copie-les de temps
en temps ailleurs (ou active les sauvegardes / snapshots de ton hébergeur), avec une copie du `.env` rangée à part.

### 3.6 Mettre à jour le site

```bash
cd /srv/dinos-tracking && bash scripts/vps/mettre-a-jour.sh
```

Il sauvegarde la base, récupère la nouvelle version (`git pull`), reconstruit, relance et vérifie que le site répond.

### 3.7 Au quotidien

| Pour | Commande (dans `/srv/dinos-tracking`) |
|---|---|
| Voir si tout tourne | `docker compose ps` |
| Les logs du site | `docker compose logs --tail 100 -f site` |
| Redémarrer le site | `docker compose restart site` |
| Place sur le disque | `df -h` et `docker system df` |
| Mémoire | `free -h` |

Les données sont dans des volumes Docker : `base` (PostgreSQL), `sessions` et `profils` (connexions des relecteurs),
`caddy_data` (certificats). Le fichier `backend/App/.env` est monté dans le conteneur : la clé de chiffrement y est écrite au
1er démarrage. Ne jamais faire `docker compose down -v` (le `-v` efface les volumes, donc la base).

---

## 4. Option B : Windows (comme la machine actuelle)

Prérequis : Python 3.12, Node.js 22 ou plus, PostgreSQL, Google Chrome (ou Edge), et [Caddy](https://caddyserver.com/download) pour l'HTTPS.

1. Créer la base (psql ou pgAdmin) :
   ```sql
   CREATE USER tracking WITH PASSWORD 'un-long-mot-de-passe';
   CREATE DATABASE tracking OWNER tracking;
   ```
2. Installer :
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\installer.ps1
   ```
   Au 1er passage, le script crée `backend\App\.env` et `frontend\.env` : remplis-les (dont `TRACKING_URL_PUBLIQUE`), puis relance-le.
3. Lancer le site (il écoute seulement sur le PC, port 8020) :
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\lancer.ps1
   ```
4. Mettre l'adresse publique devant avec Caddy (section 5), et ouvrir les ports 80 et 443 du routeur / pare-feu vers ce PC.

Pour qu'il tourne sans fenêtre ouverte : une tâche planifiée Windows « au démarrage » pour `scripts\lancer.ps1`, et Caddy installé comme service.

Installation à la main (sans le script) :
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.venv\Scripts\python.exe -m playwright install chromium
cd frontend; npm ci; $env:VITE_CONFIG_NATIVE_IGNORE_WARNING="true"; npm run build; cd ..
cd backend\App; ..\..\.venv\Scripts\python.exe -X utf8 -m uvicorn main:app --host 127.0.0.1 --port 8020 --proxy-headers
```

---

## 5. HTTPS : l'adresse publique devant le site

Avec Docker, c'est déjà fait (service `caddy`, fichier `Caddyfile` du projet). Sans Docker, un `Caddyfile` à côté de `caddy.exe` :

```
tracking.mon-domaine.fr {
    encode gzip
    reverse_proxy 127.0.0.1:8020
}
```

puis `caddy run` (ou `caddy start`). Caddy obtient et renouvelle le certificat HTTPS tout seul ; le WebSocket du temps réel passe aussi.

Avec Nginx à la place : `proxy_pass http://127.0.0.1:8020;`, les en-têtes `Upgrade` / `Connection` pour le WebSocket (`/api/ws`),
`X-Forwarded-For` / `X-Forwarded-Proto`, et un certificat (Certbot).

Ne jamais exposer le port 8020 directement sur Internet.

---

## 6. Premier démarrage

1. Ouvre `https://tracking.mon-domaine.fr` et connecte-toi avec Discord (avec un compte dont l'ID est dans `DISCORD_DEVELOPPEURS`).
2. Menu (en haut à droite) → **Serveurs** : ajoute les serveurs Discord partenaires.
3. **Administration › Comptes** : ajoute les comptes relecteurs Instagram (`nom:motdepasse[:clé2FA]`), et des proxys si besoin (Administration › Proxys).
4. **Contrôle** : règle le fuseau horaire, les heures des relevés automatiques, les alertes (pas de pub, pas de story...).
5. **Administration › Intégrations › API REST › Présentation** : vérifie que l'adresse publique affichée est la bonne.
6. Chaque admin de serveur peut ensuite brancher Discord et créer des clés d'API dans **Administration › Intégrations**.
7. (Facultatif) **Administration › Intégrations › Bot Discord** : voir ci-dessous.

### Bot Discord (facultatif) : couper l'accès d'un banni tout de suite

Qui a accès au site : les membres (non bannis) des serveurs Discord partenaires, **développeurs compris**.
Le site revérifie les serveurs Discord de chaque personne connectée **toutes les 10 min** par défaut (réglable de 10 s à 1 h,
même page, avec une répartition au hasard pour ne pas revérifier tout le monde en même temps) : sans bot, un bannissement Discord coupe l'accès en 10 min au plus. Un bannissement fait dans le site
(Utilisateurs) coupe tout de suite.

Avec un bot, la coupure est **immédiate** (Discord prévient le site à l'instant du bannissement). Rien à mettre dans
un fichier : tout se règle dans le site.

1. [Discord Developer Portal](https://discord.com/developers/applications) › ton application (la même que pour la
   connexion) › **Bot** › **Reset Token** › copier le jeton. Ne jamais le partager.
2. Sur le site : **Administration › Intégrations › Bot Discord** (développeurs) › coller le jeton › **Enregistrer**.
   Le site le vérifie auprès de Discord, le garde **chiffré** en base et ne le réaffiche jamais.
3. Bouton **Inviter le bot sur un serveur** : l'ajouter à **chaque** serveur partenaire (aucune permission demandée).
   Si les bannissements n'arrivent pas, lui donner « Bannir des membres » (il ne s'en sert jamais).
4. Facultatif : **Couper aussi l'accès à ceux qui partent ou sont expulsés** : activer d'abord
   **Server Members Intent** dans le portail (onglet Bot), sinon le bot s'arrête avec un message clair.

L'état (Connecté / Erreur) s'affiche sur la même page. **Retirer le bot** efface le jeton : on revient à la vérification régulière.
Le bot ne lit aucun message et n'écrit rien sur Discord. Secours : `DISCORD_BOT_TOKEN` dans `backend/App/.env`
(utilisé seulement si aucun jeton n'est réglé dans le site).

---

## 7. Ce qu'il faut sauvegarder

| Quoi | Pourquoi | Comment |
|---|---|---|
| La base PostgreSQL | toutes les données | VPS : `scripts/vps/sauvegarder.sh` (automatique, section 3.5) ; Windows : `scripts\sauvegarder.ps1` |
| `backend/App/.env` | **la clé de chiffrement** : sans elle, les mots de passe des relecteurs, proxys, webhooks et sessions sont perdus | copie à part, en lieu sûr |
| `backend/App/Core/sessions` et `navigateur_profils` | connexions des relecteurs (sinon il faut les reconnecter) | facultatif ; secret (donne accès aux comptes) |

Restaurer la base : `pg_restore --clean --if-exists --dbname="<DATABASE_URL>" fichier.dump`.

Déménager le site sur un autre serveur : base + **le même** `.env` (même `TRACKING_CLE_CHIFFREMENT`), puis faire pointer le DNS vers le
nouveau serveur. Si l'adresse change aussi : les 4 endroits de la section 1.

---

## 8. Vérifier que tout marche

- `https://tracking.mon-domaine.fr/` : page « Se connecter avec Discord », cadenas HTTPS dans le navigateur.
- `https://tracking.mon-domaine.fr/dinos-tracking-v1/` : `{"api": "Dinos Tracking", "version": "...", ...}`.
- Administration › Intégrations › API REST : les exemples montrent `https://tracking.mon-domaine.fr/dinos-tracking-v1/...` (pas `localhost`).
- Administration › Logs : « Site démarré », puis les connexions des relecteurs.
- Moniteur › Lancer une collecte : les comptes se relèvent (frise « Ce qui s'est passé »).

## 9. Problèmes fréquents

| Symptôme | Cause probable |
|---|---|
| La doc de l'API montre `http://localhost:8020` | `TRACKING_URL_PUBLIQUE` vide : la remplir (section 1) ou la régler dans API REST › Présentation |
| Pas de certificat HTTPS (Caddy) | le DNS ne pointe pas (encore) vers le serveur, ou les ports 80/443 sont fermés |
| « Discord a refusé la connexion : invalid_client » | mauvais `DISCORD_CLIENT_SECRET` (il faut celui d'OAuth2, pas le token du bot) |
| « invalid_grant » / retour en boucle sur la connexion | l'adresse du site n'est pas (exactement, avec `https://` et la barre finale) dans OAuth2 → Redirects |
| « Pas d'accès : ce site est réservé aux membres... » | le serveur Discord n'est pas ajouté dans Serveurs, la personne n'en est pas membre ou y est bannie (développeurs compris) |
| `mettre-a-jour.sh` : « ECHEC git pull » | pas de clé de déploiement sur le VPS : section 3.2 |
| Le site refuse de démarrer : « TRACKING_CLE_CHIFFREMENT absente... » | le `.env` a été perdu ou remplacé : remettre l'ancien (la base contient des secrets chiffrés avec cette clé) |
| « Secret illisible : la clé de chiffrement du .env a changé » | `TRACKING_CLE_CHIFFREMENT` modifiée : remettre l'ancienne valeur |
| Relecteur « Bloqué par Instagram (vérification demandée) » | ouvrir Instagram avec ce compte, valider, puis Reconnecter dans Administration › Comptes |
| « Impossible d'ouvrir Chrome, Edge ou Chromium » | `python -m playwright install chromium` (Linux : `--with-deps`) |
| Le site ne démarre pas : « DATABASE_URL manquant » | `backend/App/.env` absent ou mal placé |

## 10. Sécurité, à ne jamais faire

- Partager ou publier `backend/App/.env`, le `.env` de Docker, `Core/sessions`, `Core/navigateur_profils`.
- Exposer le port 8020 sans HTTPS devant.
- Lancer les scripts de test sur la vraie base : ils effacent tout. Ils utilisent `TEST_DATABASE_URL`, qui doit viser une base **à part**.

## 11. Tests

Dans `backend/tests` : isolation des serveurs, API Dinos Tracking V1, Discord (faux Discord), mentions, stories, corbeille,
pubs qui décollent, collecte (faux Instagram), calculs vérifiés sur des comptes réels. Rien n'est envoyé à Instagram ni à Discord.
Depuis `backend/App`, avec `TEST_DATABASE_URL` réglé sur une base de test vide :

```powershell
..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_api.py
```

Chaque script affiche `OK` ou `ECHEC` ligne par ligne.
