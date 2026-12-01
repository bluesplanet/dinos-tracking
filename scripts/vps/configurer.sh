#!/usr/bin/env bash
# Écrit les deux fichiers de réglages SANS éditeur, à partir de variables (pour un agent ou un script).
# Depuis le dossier du projet :
#   DOMAINE=tracking.mon-domaine.fr \
#   DISCORD_CLIENT_ID=123456789012345678 DISCORD_CLIENT_SECRET=xxxx DISCORD_DEVELOPPEURS=111111111111111111 \
#   bash scripts/vps/configurer.sh
# Facultatif : POSTGRES_PASSWORD (sinon tiré au hasard), FUSEAU (non utilisé ici), FORCER=1 (voir plus bas).
#
# Écrit : backend/App/.env (réglages du site) et .env (réglages de Docker), en 600, et n'affiche AUCUN secret.
# Sécurité : refuse de remplacer un backend/App/.env qui contient déjà TRACKING_CLE_CHIFFREMENT (la clé qui
# chiffre les secrets de la base : la perdre rend ces secrets illisibles). FORCER=1 ne remplace que les autres
# valeurs et GARDE cette clé.
set -euo pipefail
cd "$(dirname "$0")/../.."

erreur() { echo "ECHEC configurer : $*" >&2; exit 1; }
[[ "${DOMAINE:-}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]] || erreur "DOMAINE attendu, ex. tracking.mon-domaine.fr (sans https://)"
[[ "${DISCORD_CLIENT_ID:-}" =~ ^[0-9]{15,25}$ ]] || erreur "DISCORD_CLIENT_ID : l'Application ID Discord (que des chiffres)"
[[ -n "${DISCORD_CLIENT_SECRET:-}" && ${#DISCORD_CLIENT_SECRET} -ge 16 ]] || erreur "DISCORD_CLIENT_SECRET : le Client Secret OAuth2 (pas le token du bot)"
[[ "${DISCORD_DEVELOPPEURS:-}" =~ ^[0-9]{15,25}(,[0-9]{15,25})*$ ]] || erreur "DISCORD_DEVELOPPEURS : IDs Discord séparés par des virgules"

SITE_ENV=backend/App/.env
CLE=""
if [ -f "$SITE_ENV" ]; then
  CLE=$(grep -E '^TRACKING_CLE_CHIFFREMENT=.{20,}' "$SITE_ENV" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)
  if [ -n "$CLE" ] && [ "${FORCER:-0}" != "1" ]; then
    erreur "$SITE_ENV existe déjà avec une clé de chiffrement : rien n'est remplacé (FORCER=1 pour changer les autres valeurs en gardant la clé)"
  fi
fi

# Mot de passe de la base : gardé s'il existe déjà (la base a été créée avec), sinon fourni, sinon tiré au hasard
PG_ACTUEL=$( [ -f .env ] && grep -E '^POSTGRES_PASSWORD=' .env | cut -d= -f2- | tr -d '\r' || true )
PG="${PG_ACTUEL:-${POSTGRES_PASSWORD:-$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)}}"

umask 077
cat > "$SITE_ENV" <<FIN
# Écrit par scripts/vps/configurer.sh — secrets : ne jamais partager ni committer
DATABASE_URL=postgresql://tracking:${PG}@db:5432/tracking
DISCORD_CLIENT_ID=${DISCORD_CLIENT_ID}
DISCORD_CLIENT_SECRET=${DISCORD_CLIENT_SECRET}
DISCORD_DEVELOPPEURS=${DISCORD_DEVELOPPEURS}
TRACKING_URL_PUBLIQUE=https://${DOMAINE}
FIN
if [ -n "$CLE" ]; then
  echo "TRACKING_CLE_CHIFFREMENT=${CLE}" >> "$SITE_ENV"
fi
cat > .env <<FIN
# Réglages de Docker (docker-compose.yml) — écrit par scripts/vps/configurer.sh
DOMAINE=${DOMAINE}
POSTGRES_PASSWORD=${PG}
VITE_DISCORD_CLIENT_ID=${DISCORD_CLIENT_ID}
FIN
chmod 600 "$SITE_ENV" .env
chown 10001:10001 "$SITE_ENV"   # lu (et la clé écrite au 1er démarrage) par le site, qui ne tourne pas en root

echo "OK configurer : $SITE_ENV et .env écrits (secrets non affichés)"
echo "   adresse : https://${DOMAINE}"
if [ -n "$CLE" ]; then echo "   clé de chiffrement existante gardée"; else echo "   clé de chiffrement : créée au 1er démarrage du site (dans $SITE_ENV)"; fi
