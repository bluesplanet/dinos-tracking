#!/usr/bin/env bash
# Sauvegarde de la base (VPS, Docker). Depuis le dossier du projet :
#   bash scripts/vps/sauvegarder.sh
# Tous les jours à 4 h (crontab -e, en root) :
#   0 4 * * * cd /srv/dinos-tracking && bash scripts/vps/sauvegarder.sh >> /var/log/sauvegarde-tracking.log 2>&1
# Garde les 14 dernières. IMPORTANT : sans backend/App/.env (TRACKING_CLE_CHIFFREMENT), les secrets de la
# sauvegarde sont illisibles : garde une copie du .env ailleurs que sur le VPS (en lieu sûr, pas avec la sauvegarde).
set -euo pipefail
cd "$(dirname "$0")/../.."
DOSSIER="${DOSSIER_SAUVEGARDES:-/srv/sauvegardes-tracking}"
mkdir -p "$DOSSIER"
FICHIER="$DOSSIER/tracking-$(date +%Y-%m-%d_%H%M).dump"
docker compose exec -T db pg_dump -U tracking -Fc tracking > "$FICHIER.part"
mv "$FICHIER.part" "$FICHIER"
chmod 600 "$FICHIER"
ls -1t "$DOSSIER"/tracking-*.dump | tail -n +15 | xargs -r rm --
echo "$(date '+%F %T') sauvegarde : $FICHIER ($(du -h "$FICHIER" | cut -f1))"
# Restaurer : docker compose exec -T db pg_restore --clean --if-exists -U tracking -d tracking < fichier.dump
