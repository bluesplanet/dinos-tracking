# Runbook de déploiement — pour un agent (ou une personne) qui n'a que ce dossier

Objectif : mettre **Dinos Tracking** en ligne sur un VPS Linux, à l'adresse `https://<DOMAINE>`, en suivant ces étapes **dans l'ordre**.
Chaque étape donne : la commande, ce qui est attendu, comment vérifier, et quoi faire si ça échoue.
Le guide détaillé pour les humains est `DEPLOIEMENT.md` ; ce fichier-ci suffit pour déployer.

---

## 0. Règles absolues (à respecter à chaque étape)

1. **Ne jamais afficher, copier dans un message, ni committer** le contenu de `backend/App/.env`, du `.env` racine, de
   `backend/App/Core/sessions/` ou `navigateur_profils/`. Pour vérifier un réglage : `grep -c '^NOM=' fichier` (compte), jamais `cat`.
2. **Ne jamais perdre ni remplacer `TRACKING_CLE_CHIFFREMENT`** (dans `backend/App/.env`). Sans elle, les mots de passe chiffrés de la
   base sont perdus. `scripts/vps/configurer.sh` la protège : ne pas contourner ce refus.
3. **Ne jamais lancer** `docker compose down -v` (efface la base), ni les scripts de `backend/tests/` sur le VPS (ils effacent la base visée).
4. **Un seul site à la fois** sur les mêmes comptes relecteurs Instagram : si l'ancien site (PC) tourne, il doit être arrêté (étape 6).
5. Aux points marqués **STOP — HUMAIN**, s'arrêter et demander : l'agent ne peut pas (et ne doit pas) le faire seul.
6. Après chaque étape, faire la vérification indiquée avant de passer à la suite.

---

## 1. Ce qu'il faut demander à l'humain AVANT de commencer — STOP — HUMAIN

| Variable / élément | Exemple | À quoi ça sert |
|---|---|---|
| Accès SSH au VPS (IP, utilisateur root ou sudo, clé) | `root@203.0.113.10` | se connecter |
| `DOMAINE` | `tracking.mon-domaine.fr` | l'adresse du site (sans `https://`) |
| DNS déjà réglé : enregistrement A `DOMAINE` → IP du VPS | — | sinon pas de HTTPS (vérifié à l'étape 3) |
| `DISCORD_CLIENT_ID` | `1574430486682533999` | Application ID Discord (public) |
| `DISCORD_CLIENT_SECRET` | (secret) | OAuth2 › Client Secret, transmis de façon sûre |
| `DISCORD_DEVELOPPEURS` | `111111111111111111` | ID(s) Discord des développeurs, séparés par des virgules |
| Dans Discord › OAuth2 › Redirects : `https://DOMAINE/` ajouté | — | sinon la connexion Discord échoue |
| Ajouter une **clé de déploiement** (lecture seule) dans GitHub › le dépôt › Settings › Deploy keys (étape 4) | — | cloner et mettre à jour le code |
| Reprendre un site existant ? **Décidé : non, on repart de zéro** (base vide). Ne pas le redemander. | — | étape 6 sautée |

Si un élément manque : s'arrêter et le demander. Ne rien inventer.

---

## 2. Connexion et état du VPS

```bash
ssh root@<IP>
cat /etc/os-release | head -3 ; nproc ; free -h ; df -h /
```

- Attendu : Ubuntu 22.04/24.04 ou Debian 12 ; au moins 2 vCPU, 2 Go de RAM, 15 Go libres.
- Si le système est autre (CentOS, Alma…) : **STOP — HUMAIN** (les scripts sont faits pour Debian/Ubuntu).

## 3. Vérifier le DNS

```bash
DOMAINE=<DOMAINE>
getent ahostsv4 "$DOMAINE" | awk 'NR==1 {print $1}'   # IP annoncée par le DNS
curl -fsS https://api.ipify.org ; echo                 # IP de ce VPS
```

- Attendu : les deux adresses sont **identiques**.
- Sinon : **STOP — HUMAIN** (« l'enregistrement A de DOMAINE doit pointer vers <IP du VPS> »). Le DNS peut mettre jusqu'à 1 h à changer : revérifier ensuite.

## 4. Récupérer le code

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
```

**STOP — HUMAIN** : lui donner la ligne `ssh-ed25519 ...` affichée et lui demander de l'ajouter dans GitHub › le dépôt ›
Settings › Deploy keys › Add deploy key (sans « Allow write access »). Attendre sa confirmation.

```bash
ssh -o StrictHostKeyChecking=accept-new -T git@github.com    # « successfully authenticated » (code de sortie 1 normal)
git clone git@github.com:<compte>/dinos-tracking.git /srv/dinos-tracking
cd /srv/dinos-tracking && git log --oneline | head -1
```

- Attendu : le dossier `/srv/dinos-tracking` avec `docker-compose.yml`, `scripts/vps/`, `DEPLOIEMENT.md`.
- Si « Permission denied (publickey) » : la clé n'est pas (encore) ajoutée dans Deploy keys → **STOP — HUMAIN**.
- Ne jamais mettre un jeton GitHub dans l'adresse du dépôt : les mises à jour (`git pull`) passent par cette clé.

## 5. Préparer le VPS et écrire les réglages

```bash
cd /srv/dinos-tracking
bash scripts/vps/preparer-vps.sh
```

- Attendu : se termine par « VPS prêt ». `docker compose version` répond. `ufw status` = active (22, 80, 443).
- Si erreur apt (verrou) : attendre 1 min et relancer (le script peut être relancé sans risque).

```bash
DOMAINE=<DOMAINE> DISCORD_CLIENT_ID=<id> DISCORD_CLIENT_SECRET=<secret> DISCORD_DEVELOPPEURS=<ids> \
  bash scripts/vps/configurer.sh
```

- Attendu : `OK configurer : backend/App/.env et .env écrits (secrets non affichés)`.
- Ne PAS mettre le secret dans un fichier d'historique partagé ; après la commande : `history -c` si le shell garde l'historique.
- `ECHEC configurer : ...` : lire le message (valeur mal formée) et corriger la variable.
- `... existe déjà avec une clé de chiffrement` : c'est voulu (étape refaite). Si seuls d'autres réglages doivent changer :
  relancer avec `FORCER=1` (la clé est gardée). Sinon passer à la suite.

## 6. (Facultatif) Reprendre les données d'un site existant

**Décision du 24 novembre 2026 : on repart de zéro, cette étape est SAUTÉE.** Passer directement à l'étape 7.
La garder seulement si l'humain change d'avis et fournit un `.dump` et l'ancien `.env`.

1. Copier l'ancien `.env` **à la place** de `backend/App/.env` (il contient la clé de chiffrement), puis relancer `configurer.sh`
   avec `FORCER=1` (il met l'adresse et la base de Docker, et garde la clé). Copier le `.dump` dans `/root/`.
2. ```bash
   bash scripts/vps/importer-base.sh /root/tracking-AAAA-MM-JJ_HHMM.dump
   ```
   Attendu : « Fait ». Des avertissements de `pg_restore` sur des objets absents sont normaux.
3. **STOP — HUMAIN** : demander d'arrêter l'ancien site (sur le PC) avant de continuer (règle 4).

## 7. Construire et lancer

```bash
cd /srv/dinos-tracking
docker compose up -d --build          # 5 à 15 min la 1re fois
docker compose ps                      # db, site, caddy : « running »
docker compose logs --tail 50 site     # contient « Application startup complete »
docker compose logs --tail 50 caddy    # contient « certificate obtained successfully » (peut prendre 1-2 min)
```

- Si `site` redémarre en boucle : `docker compose logs --tail 100 site`.
  - « TRACKING_CLE_CHIFFREMENT absente … » : la base vient d'un ancien site mais la clé manque → **STOP — HUMAIN** (retrouver l'ancien `.env`).
  - « DATABASE_URL manquant » : relancer l'étape 5.
- Si caddy n'obtient pas de certificat : revoir l'étape 3 (DNS) et `ufw status` (80 et 443 ouverts).

## 8. Sauvegardes automatiques

```bash
( crontab -l 2>/dev/null | grep -v 'scripts/vps/sauvegarder.sh' ; \
  echo '0 4 * * * cd /srv/dinos-tracking && bash scripts/vps/sauvegarder.sh >> /var/log/sauvegarde-tracking.log 2>&1' ) | crontab -
bash scripts/vps/sauvegarder.sh        # une 1re sauvegarde tout de suite
```

- Attendu : `sauvegarde : /srv/sauvegardes-tracking/tracking-....dump`.

## 9. Vérification finale

```bash
bash scripts/vps/verifier.sh
```

- Attendu : chaque ligne `OK`, puis `RÉSUMÉ : tout est OK` (code de sortie 0).
- Chaque ligne `ECHEC` dit quoi faire ; corriger puis relancer `verifier.sh`. Tant qu'il reste un ECHEC, le déploiement n'est pas fini.
- Une fois la clé de chiffrement créée (1er démarrage) : **STOP — HUMAIN**, lui demander de **garder une copie de `backend/App/.env`
  ailleurs que sur le VPS** (ex. gestionnaire de mots de passe). L'agent ne transmet pas ce fichier lui-même par un canal non sûr.

## 10. Ce que l'humain fait ensuite dans le site — STOP — HUMAIN

À lui transmettre tel quel :

1. Ouvrir `https://<DOMAINE>` et se connecter avec Discord (compte développeur).
2. Menu › **Serveurs** : ajouter les serveurs Discord partenaires.
3. **Administration › Proxys** puis **Comptes** : ajouter des proxys résidentiels/4G et les comptes relecteurs Instagram
   (sur un VPS, sans proxy, Instagram bloque vite les relecteurs).
4. **Contrôle** : fuseau horaire, heures des relevés automatiques, alertes (pas de pub, pas de story…).
5. **Administration › Intégrations** : salons Discord, clés d'API ; vérifier que l'API montre `https://<DOMAINE>/dinos-tracking-v1/...`.
6. (Facultatif, plus tard) **Administration › Intégrations › Bot Discord** : coller le jeton du bot pour qu'un bannissement
   Discord coupe l'accès tout de suite (sinon : en 10 min au plus, réglable). Détail : `DEPLOIEMENT.md`, « Bot Discord ».
   L'agent ne demande ni ne manipule ce jeton : c'est l'humain qui le colle dans le site.

## 11. Compte rendu à donner à l'humain

```
Déploiement Dinos Tracking : TERMINÉ / BLOQUÉ à l'étape N
- Adresse : https://<DOMAINE>  (HTTPS : OK/ECHEC)
- Version : <git log --oneline | head -1>
- verifier.sh : <nombre d'OK> OK, <nombre> ECHEC (détail des ECHEC)
- Données reprises d'un ancien site : non (départ à zéro, prévu)
- Sauvegarde automatique : 4 h chaque nuit, dans /srv/sauvegardes-tracking (dernière : <fichier>)
- À faire par toi : garder une copie de backend/App/.env hors du VPS ; étapes de la section 10.
```

---

## Mettre à jour plus tard

```bash
cd /srv/dinos-tracking && bash scripts/vps/mettre-a-jour.sh && bash scripts/vps/verifier.sh
```

`mettre-a-jour.sh` sauvegarde la base, fait `git pull`, reconstruit, relance et vérifie.

## Revenir en arrière si une mise à jour casse le site

```bash
cd /srv/dinos-tracking
git log --oneline | head -5                 # repérer la version d'avant
git checkout <commit-d-avant> && docker compose up -d --build
bash scripts/vps/verifier.sh
# Seulement si la base a été abîmée : restaurer la sauvegarde faite juste avant la mise à jour
docker compose exec -T db pg_restore --clean --if-exists -U tracking -d tracking < /srv/sauvegardes-tracking/<fichier>.dump
```

Puis revenir sur la branche : `git checkout main` (quand la correction est publiée).
