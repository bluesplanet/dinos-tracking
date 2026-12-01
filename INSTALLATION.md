# Installer Dinos Tracking sur un serveur — tout, de zéro

Ce guide installe **tout à la main** sur un serveur Linux (Ubuntu 24.04 / Debian 12) : dépendances, base PostgreSQL, site,
service qui redémarre seul, nom de domaine et HTTPS, sauvegardes, mises à jour.

- **Le plus simple reste Docker** : `DEPLOIEMENT.md` section 3 (ou `DEPLOIEMENT-AGENT.md` pas à pas). Docker installe et relie
  tout ce qui suit d'un coup.
- **Ce guide-ci** : sans Docker, pour savoir exactement ce qui est installé et où, ou pour un serveur où Docker n'est pas voulu.

Dans tout le guide : remplace `tracking.mon-domaine.fr` par ton adresse, et lance les commandes en `root` (ou avec `sudo`).

---

## 0. Vue d'ensemble : ce qui tourne et comment c'est relié

```
Internet ──HTTPS 443──> Caddy (certificat Let's Encrypt automatique)
                          │  reverse_proxy 127.0.0.1:8020 (pages, /api, /api/ws temps réel, /dinos-tracking-v1)
                          ▼
                     Site Dinos Tracking (Python 3.12, FastAPI + uvicorn, 1 seul processus)
                          │  sert aussi l'interface construite : frontend/dist
                          │  Chromium (Playwright) : connexion des comptes relecteurs Instagram
                          ▼
                     PostgreSQL (base « tracking », sur le serveur lui-même)
```

| Pièce | Version | Sert à | Relié par |
|---|---|---|---|
| Python | 3.12 | le site (backend) | `.venv` + `backend/requirements.txt` |
| Node.js + npm | 22 ou plus | **construire** l'interface (une fois par version) | `npm ci` + `npm run build` → `frontend/dist` |
| PostgreSQL | 16 à 18 (18 conseillé) | toutes les données | `DATABASE_URL` dans `backend/App/.env` |
| Chromium (Playwright) | celui de Playwright | connecter les relecteurs Instagram (code 2FA, vérifications) | `playwright install --with-deps chromium` |
| Caddy | 2 | HTTPS + adresse publique | `/etc/caddy/Caddyfile` |
| systemd | (du système) | lancer le site au démarrage, le relancer s'il tombe | `/etc/systemd/system/dinos-tracking.service` |
| Discord (application) | — | connexion des personnes, bot facultatif | `DISCORD_CLIENT_ID` / `DISCORD_CLIENT_SECRET` + OAuth2 Redirects |
| Nom de domaine | — | l'adresse du site | enregistrement DNS **A** vers l'IP du serveur |

Tout le reste (Python : FastAPI, psycopg, instagrapi, playwright, cryptography... ; interface : React, Vite, Tailwind, shadcn)
s'installe tout seul avec `pip` et `npm` aux étapes 4 et 5. Liste et licences : `LICENCES-TIERCES.md`.

---

## 1. Avant de commencer (à préparer)

| Élément | Où |
|---|---|
| Un serveur Linux | 2 vCPU, 2 Go de RAM minimum (4 Go conseillé), 25 Go de disque ; accès SSH root |
| Un nom de domaine | chez n'importe quel registrar (OVH, Gandi, Cloudflare, Namecheap...) |
| Une application Discord | <https://discord.com/developers/applications> › New Application |
| — Application ID | General Information (public) |
| — Client Secret | OAuth2 › Reset Secret (**secret**) |
| Ton ID Discord | Discord › Paramètres › Avancés › Mode développeur, puis clic droit sur ton nom › Copier l'identifiant |
| Accès au dépôt git privé | une **clé de déploiement** (étape 3) |
| Des proxys résidentiels / 4G | pour les relecteurs Instagram (sur un serveur, sans proxy, Instagram bloque vite) |

---

## 2. Le nom de domaine (à faire en premier : le DNS peut mettre jusqu'à 1 h)

Chez ton registrar, zone DNS du domaine :

| Type | Nom | Valeur |
|---|---|---|
| A | `tracking` (ou `@` pour le domaine nu) | l'adresse IPv4 du serveur |
| AAAA (si le serveur a une IPv6) | `tracking` | l'adresse IPv6 du serveur |

Vérifier depuis le serveur (les deux adresses doivent être identiques) :

```bash
getent ahostsv4 tracking.mon-domaine.fr | head -1     # IP annoncée par le DNS
curl -4 -s https://api.ipify.org; echo                # IP de ce serveur
```

Puis, dans le **Discord Developer Portal** › ton application › **OAuth2 › Redirects** › Add Redirect :
`https://tracking.mon-domaine.fr/` (avec `https://` et la barre finale, exactement) › **Save Changes**.

---

## 3. Préparer le serveur

```bash
apt update && apt -y upgrade
apt -y install git curl ca-certificates gnupg ufw unattended-upgrades

# Pare-feu : SSH, HTTP, HTTPS seulement (le port 8020 du site reste fermé à Internet)
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable

# Mises à jour de sécurité automatiques
dpkg-reconfigure -f noninteractive unattended-upgrades

# Fuseau horaire (le site a aussi son propre réglage dans Contrôle)
timedatectl set-timezone Europe/Paris

# Swap de 2 Go si le serveur a peu de mémoire (Chromium + construction de l'interface)
[ -f /swapfile ] || { fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile \
  && echo '/swapfile none swap sw 0 0' >> /etc/fstab; }

# Un utilisateur système pour le site (il ne fait que ça)
useradd --system --create-home --home-dir /srv/dinos-tracking --shell /usr/sbin/nologin tracking || true
```

### Récupérer le code (dépôt privé) avec une clé de déploiement

Une clé de déploiement donne au serveur un accès **en lecture seule** à ce seul dépôt, sans mot de passe ni jeton :
les mises à jour (`git pull`) marchent ensuite toutes seules.

```bash
sudo -u tracking install -d -m 700 /srv/dinos-tracking/.ssh
sudo -u tracking ssh-keygen -t ed25519 -N "" -f /srv/dinos-tracking/.ssh/id_ed25519 -C "deploiement dinos-tracking"
cat /srv/dinos-tracking/.ssh/id_ed25519.pub      # à copier
```

Sur GitHub : le dépôt › **Settings › Deploy keys › Add deploy key** › coller la clé, **sans** cocher « Allow write access ».

```bash
cd /srv/dinos-tracking
sudo -u tracking git -c core.sshCommand="ssh -o StrictHostKeyChecking=accept-new" \
  clone git@github.com:<compte>/dinos-tracking.git app
cd app && sudo -u tracking git log --oneline | head -1
```

Le code est dans `/srv/dinos-tracking/app` (`<compte>` = le propriétaire du dépôt sur GitHub).
Attention : ce n'est **pas** le même dossier que dans le guide Docker (`/srv/dinos-tracking`) ; les scripts
`scripts/vps/*.sh` sont faits pour Docker et ne servent pas ici (sauvegardes et mises à jour : sections 10 et 11).

---

## 4. La base de données PostgreSQL

### Installer PostgreSQL 18 (dépôt officiel PostgreSQL)

```bash
install -d /usr/share/postgresql-common/pgdg
curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
. /etc/os-release
echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
  > /etc/apt/sources.list.d/pgdg.list
apt update && apt -y install postgresql-18
systemctl enable --now postgresql
```

(La version 16 ou 17 de la distribution marche aussi : `apt -y install postgresql`.)

### Créer l'utilisateur et la base

```bash
MDP_BASE=$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)
sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
CREATE USER tracking WITH PASSWORD '${MDP_BASE}';
CREATE DATABASE tracking OWNER tracking;
SQL
echo "DATABASE_URL=postgresql://tracking:${MDP_BASE}@127.0.0.1:5432/tracking"   # à mettre dans le .env (étape 6)
```

- La base n'écoute que sur le serveur lui-même (réglage par défaut de PostgreSQL) : **ne pas** l'ouvrir sur Internet.
- **Les tables se créent toutes seules** au premier démarrage du site (et se mettent à jour à chaque nouvelle version :
  `backend/App/database.py`). Rien d'autre à faire dans la base.
- Base de test : seulement pour lancer les tests (ils **effacent** tout dedans). Inutile en production.

---

## 5. Python, Node.js, Chromium : installer le site

```bash
# Python 3.12 (Ubuntu 24.04 l'a déjà ; Debian 12 / Ubuntu 22.04 : paquet python3.12 du dépôt deadsnakes ou pyenv)
apt -y install python3.12 python3.12-venv python3-pip

# Node.js 22 (seulement pour construire l'interface)
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt -y install nodejs

cd /srv/dinos-tracking/app
sudo -u tracking python3.12 -m venv /srv/dinos-tracking/venv
sudo -u tracking /srv/dinos-tracking/venv/bin/pip install --upgrade pip
sudo -u tracking /srv/dinos-tracking/venv/bin/pip install -r backend/requirements.txt

# Chromium pour les relecteurs Instagram, avec ses bibliothèques système (--with-deps = apt, donc en root)
PLAYWRIGHT_BROWSERS_PATH=/srv/dinos-tracking/ms-playwright /srv/dinos-tracking/venv/bin/python -m playwright install --with-deps chromium
chown -R tracking:tracking /srv/dinos-tracking/ms-playwright
```

---

## 6. Les réglages : `backend/App/.env` et `frontend/.env`

```bash
cd /srv/dinos-tracking/app
sudo -u tracking cp backend/App/.env.example backend/App/.env
chmod 600 backend/App/.env
nano backend/App/.env
```

| Variable | Obligatoire | Valeur |
|---|---|---|
| `DATABASE_URL` | oui | celle de l'étape 4 : `postgresql://tracking:MOT-DE-PASSE@127.0.0.1:5432/tracking` |
| `DISCORD_CLIENT_ID` | oui | Application ID |
| `DISCORD_CLIENT_SECRET` | oui | OAuth2 › Client Secret (**pas** le token du bot) |
| `DISCORD_DEVELOPPEURS` | oui | ton ID Discord (plusieurs : séparés par des virgules) |
| `TRACKING_URL_PUBLIQUE` | conseillé | `https://tracking.mon-domaine.fr` (sans barre finale) |
| `TRACKING_CLE_CHIFFREMENT` | **laisser vide** | créée et écrite ici toute seule au 1er démarrage. Ensuite : **ne jamais la perdre ni la changer** |
| `TEST_DATABASE_URL` | non | seulement pour les tests, sur une base **à part** |
| `DISCORD_BOT_TOKEN` | non | inutile : le bot se règle dans le site (Administration › Intégrations › Bot Discord) |

Et l'interface (public, il finit dans les pages) :

```bash
echo "VITE_DISCORD_CLIENT_ID=TON-APPLICATION-ID" | sudo -u tracking tee frontend/.env
cd frontend
sudo -u tracking npm ci
sudo -u tracking env VITE_CONFIG_NATIVE_IGNORE_WARNING=true npm run build     # -> frontend/dist
cd ..
```

---

## 7. Lancer le site comme un service (redémarre tout seul)

`/etc/systemd/system/dinos-tracking.service` :

```ini
[Unit]
Description=Dinos Tracking
After=network-online.target postgresql.service
Wants=network-online.target
Requires=postgresql.service

[Service]
User=tracking
Group=tracking
WorkingDirectory=/srv/dinos-tracking/app/backend/App
Environment=PYTHONUNBUFFERED=1 PYTHONUTF8=1 PLAYWRIGHT_BROWSERS_PATH=/srv/dinos-tracking/ms-playwright
# UN SEUL processus (pas de --workers) : les tâches de fond et les connexions des relecteurs sont en mémoire
ExecStart=/srv/dinos-tracking/venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8020 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now dinos-tracking
journalctl -u dinos-tracking -f        # « Application startup complete » = prêt (Ctrl+C pour sortir)
curl -s http://127.0.0.1:8020/dinos-tracking-v1/ ; echo
```

Au 1er démarrage : les tables sont créées, et `TRACKING_CLE_CHIFFREMENT` est ajoutée à `backend/App/.env`.
**Copie ce fichier tout de suite ailleurs** (gestionnaire de mots de passe) : sans lui, les secrets de la base sont perdus.

---

## 8. HTTPS et adresse publique : Caddy

```bash
apt -y install debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
apt update && apt -y install caddy
```

`/etc/caddy/Caddyfile` :

```
tracking.mon-domaine.fr {
	encode gzip
	reverse_proxy 127.0.0.1:8020
}
```

```bash
systemctl reload caddy
journalctl -u caddy --since "5 min ago" | grep -i certificate     # « certificate obtained successfully »
```

Caddy obtient et renouvelle le certificat HTTPS tout seul, et laisse passer le WebSocket du temps réel (`/api/ws`).
Si le certificat ne vient pas : le DNS (étape 2) ne pointe pas encore vers le serveur, ou les ports 80/443 sont fermés.

---

## 9. Premier démarrage dans le site

1. Ouvrir `https://tracking.mon-domaine.fr` › **Se connecter avec Discord** (compte dont l'ID est dans `DISCORD_DEVELOPPEURS`).
2. Menu › **Serveurs** : ajouter les serveurs Discord partenaires. Ensuite, seuls leurs membres (non bannis) ont accès,
   **développeurs compris**.
3. **Administration › Proxys** puis **Comptes** : proxys résidentiels / 4G, puis comptes relecteurs Instagram
   (`nom:motdepasse[:clé2FA]` ; la clé 2FA évite la plupart des vérifications).
4. **Administration › Collecte** : limites, pauses, rotation d'IP (« si bloqué » et « toutes les N minutes »).
5. **Contrôle** : fuseau horaire, heures des relevés automatiques, heures calmes, alertes.
6. **Administration › Intégrations** : salons Discord, clés d'API ; **API REST › Présentation** doit montrer
   `https://tracking.mon-domaine.fr/dinos-tracking-v1/...`.
7. (Facultatif) **Administration › Intégrations › Bot Discord** : délai de vérification des accès (10 min par défaut) et
   jeton du bot pour couper l'accès d'un banni à l'instant (voir `DEPLOIEMENT.md`, « Bot Discord »).
8. **Moniteur** : **Lancer une collecte**, puis suivre les relecteurs en direct (Pause / Annuler pour les développeurs).

---

## 10. Sauvegardes (chaque nuit)

```bash
install -d -o postgres -m 700 /srv/sauvegardes-tracking
cat > /etc/cron.d/sauvegarde-tracking <<'FIN'
# Base Dinos Tracking : une sauvegarde par nuit à 4 h, les 14 dernières gardées
0 4 * * * postgres pg_dump -Fc tracking > /srv/sauvegardes-tracking/tracking-$(date +\%F_\%H\%M).dump && ls -1t /srv/sauvegardes-tracking/*.dump | tail -n +15 | xargs -r rm -f
FIN
```

À garder **hors du serveur** aussi : les sauvegardes de temps en temps, et `backend/App/.env` (la clé de chiffrement).
Restaurer : `sudo -u postgres pg_restore --clean --if-exists -d tracking /srv/sauvegardes-tracking/<fichier>.dump`.

---

## 11. Mettre à jour le site

```bash
cd /srv/dinos-tracking/app
sudo -u postgres pg_dump -Fc tracking > /srv/sauvegardes-tracking/avant-maj-$(date +%F_%H%M).dump
sudo -u tracking git pull --ff-only
sudo -u tracking /srv/dinos-tracking/venv/bin/pip install -r backend/requirements.txt
PLAYWRIGHT_BROWSERS_PATH=/srv/dinos-tracking/ms-playwright /srv/dinos-tracking/venv/bin/python -m playwright install --with-deps chromium
chown -R tracking:tracking /srv/dinos-tracking/ms-playwright
cd frontend && sudo -u tracking npm ci && sudo -u tracking env VITE_CONFIG_NATIVE_IGNORE_WARNING=true npm run build && cd ..
systemctl restart dinos-tracking
journalctl -u dinos-tracking -n 30 --no-pager      # « Application startup complete »
```

La base se met à jour toute seule au redémarrage (nouvelles colonnes / tables), sans perte de données.

---

## 12. Vérifier que tout marche

| Vérification | Attendu |
|---|---|
| `systemctl is-active dinos-tracking postgresql caddy` | trois fois `active` |
| `https://tracking.mon-domaine.fr/` | page « Se connecter avec Discord », cadenas HTTPS |
| `https://tracking.mon-domaine.fr/dinos-tracking-v1/` | `{"api": "Dinos Tracking", "version": ...}` |
| `ufw status` | 22, 80, 443 seulement |
| `curl -s -o /dev/null -w "%{http_code}" http://IP-DU-SERVEUR:8020/` depuis **un autre** ordinateur | échec (le port 8020 est fermé) |
| Administration › Logs | « Site démarré », puis les connexions des relecteurs |
| Moniteur › Lancer une collecte | les comptes se relèvent |
| `ls /srv/sauvegardes-tracking` le lendemain | un `.dump` de la nuit |

Problèmes fréquents : `DEPLOIEMENT.md`, section 9.

---

## 13. À ne jamais faire

- Publier ou partager `backend/App/.env`, `backend/App/Core/sessions`, `backend/App/Core/navigateur_profils`.
- Perdre ou changer `TRACKING_CLE_CHIFFREMENT`.
- Lancer le site avec plusieurs workers, ou deux copies du site sur la même base / les mêmes relecteurs.
- Ouvrir le port 8020 ou PostgreSQL (5432) sur Internet.
- Lancer les scripts de `backend/tests` sur la vraie base (ils effacent la base visée).
