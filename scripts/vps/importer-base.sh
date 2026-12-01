#!/usr/bin/env bash
# Importe sur le VPS la base d'un autre ordinateur (ex. le PC Windows actuel). Depuis le dossier du projet :
#   bash scripts/vps/importer-base.sh /chemin/tracking.dump
# Le fichier vient de scripts\sauvegarder.ps1 sur le PC (format pg_dump -Fc).
# AVANT : copier le backend/App/.env du PC (même TRACKING_CLE_CHIFFREMENT), sinon les mots de passe des
# relecteurs, proxys et webhooks de la base sont illisibles (le site refusera de démarrer).
set -euo pipefail
cd "$(dirname "$0")/../.."
FICHIER="${1:?donne le fichier .dump à importer}"
[ -f "$FICHIER" ] || { echo "Fichier introuvable : $FICHIER" >&2; exit 1; }
# Un .env copié depuis Windows a des fins de ligne « \r\n » : Docker garderait le « \r » dans les valeurs
sed -i 's/\r$//' backend/App/.env
chmod 600 backend/App/.env
chown 10001:10001 backend/App/.env   # le site tourne avec l'utilisateur 10001 (pas root)
grep -q '^TRACKING_CLE_CHIFFREMENT=.\{20,\}' backend/App/.env || {
  echo "backend/App/.env n'a pas de TRACKING_CLE_CHIFFREMENT : copie d'abord le .env du PC d'origine" >&2; exit 1; }

echo "1/3 Arrêt du site (la base reste allumée)"
docker compose up -d db
docker compose stop site

echo "2/3 Import de la base"
docker compose exec -T db pg_restore --clean --if-exists --no-owner -U tracking -d tracking < "$FICHIER" || \
  echo "   (des avertissements de pg_restore sur des objets absents sont normaux sur une base neuve)"

echo "3/3 Relance du site"
docker compose up -d site
echo "Fait. Vérifie : docker compose logs --tail 50 site"
