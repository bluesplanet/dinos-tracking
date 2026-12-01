#!/usr/bin/env bash
# Met le site à jour sur le VPS (nouvelle version du dépôt git). Depuis le dossier du projet :
#   bash scripts/vps/mettre-a-jour.sh
# Sauvegarde d'abord la base, récupère le code, reconstruit, relance, puis vérifie que le site répond.
set -euo pipefail
cd "$(dirname "$0")/../.."

echo "1/4 Sauvegarde de la base avant la mise à jour"
bash scripts/vps/sauvegarder.sh

echo "2/4 Nouvelle version du code"
if ! git pull --ff-only; then
  echo "ECHEC git pull : le serveur n'a pas accès au dépôt privé. Il faut une clé de déploiement (lecture seule) :" >&2
  echo "  DEPLOIEMENT.md section 3.2 (ssh-keygen, GitHub > Settings > Deploy keys, remote en git@github.com:...)." >&2
  exit 1
fi

echo "3/4 Reconstruction et relance (quelques minutes)"
# Depuis la 1.3.1 le site ne tourne plus en root : son .env doit appartenir à l'utilisateur 10001
chown 10001:10001 backend/App/.env || { echo "ECHEC : chown du .env impossible (lancer en root)" >&2; exit 1; }
docker compose up -d --build
# Volumes créés par une ancienne version (en root) : rendus à l'utilisateur du site, puis relance
docker compose exec -T -u root site chown -R 10001:10001 /app/backend/App/Core/sessions /app/backend/App/Core/navigateur_profils   && docker compose restart site >/dev/null
docker image prune -f >/dev/null

echo "4/4 Vérification"
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8020/dinos-tracking-v1/ >/dev/null 2>&1; then
    echo "Site à jour et en ligne : $(curl -fsS http://127.0.0.1:8020/dinos-tracking-v1/)"
    exit 0
  fi
  sleep 5
done
echo "Le site ne répond pas : regarde « docker compose logs --tail 100 site »" >&2
exit 1
