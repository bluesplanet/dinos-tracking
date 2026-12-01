#!/usr/bin/env bash
# Vérifie que le site tourne bien sur le VPS. Depuis le dossier du projet :
#   bash scripts/vps/verifier.sh
# Une ligne « OK » ou « ECHEC » par point, puis un résumé. Code de sortie : 0 si tout est OK, 1 sinon.
# N'affiche aucun secret.
set -uo pipefail
cd "$(dirname "$0")/../.."
ECHECS=0
ok() { echo "OK     $*"; }
ko() { echo "ECHEC  $*"; ECHECS=$((ECHECS + 1)); }
info() { echo "INFO   $*"; }

DOMAINE=$( [ -f .env ] && grep -E '^DOMAINE=' .env | cut -d= -f2- | tr -d '\r' || true )
[ -n "$DOMAINE" ] && ok "DOMAINE réglé : $DOMAINE" || ko "DOMAINE absent du .env (lancer scripts/vps/configurer.sh)"
[ -f backend/App/.env ] && ok "backend/App/.env présent" || ko "backend/App/.env absent"
[ "$(stat -c %a backend/App/.env 2>/dev/null)" = "600" ] && ok "backend/App/.env protégé (600)" || ko "backend/App/.env doit être en 600 (chmod 600 backend/App/.env)"
grep -qE '^TRACKING_CLE_CHIFFREMENT=.{20,}' backend/App/.env 2>/dev/null \
  && ok "clé de chiffrement présente (en garder une copie à part)" \
  || info "clé de chiffrement pas encore créée (normal avant le 1er démarrage)"

for s in db site caddy; do
  etat=$(docker compose ps --format '{{.Service}} {{.State}}' 2>/dev/null | awk -v s="$s" '$1 == s {print $2}')
  [ "$etat" = "running" ] && ok "service $s en marche" || ko "service $s : ${etat:-absent} (docker compose ps ; docker compose logs $s)"
done

docker compose exec -T db pg_isready -U tracking -d tracking >/dev/null 2>&1 && ok "base PostgreSQL prête" || ko "base PostgreSQL ne répond pas"

local_api=$(curl -fsS --max-time 10 http://127.0.0.1:8020/dinos-tracking-v1/ 2>/dev/null || true)
echo "$local_api" | grep -q '"api":"Dinos Tracking"' && ok "site en marche sur le VPS (port 8020)" || ko "le site ne répond pas sur 127.0.0.1:8020 (docker compose logs --tail 100 site)"

if [ -n "$DOMAINE" ]; then
  public=$(curl -fsS --max-time 15 "https://$DOMAINE/dinos-tracking-v1/" 2>/dev/null || true)
  echo "$public" | grep -q '"api":"Dinos Tracking"' && ok "site en ligne en HTTPS : https://$DOMAINE" \
    || ko "https://$DOMAINE ne répond pas (DNS vers ce VPS ? ports 80/443 ? docker compose logs caddy)"
  page=$(curl -fsS --max-time 15 "https://$DOMAINE/" 2>/dev/null || true)
  echo "$page" | grep -qi '<div id="root"' && ok "interface servie sur https://$DOMAINE/" || ko "l'interface ne s'affiche pas sur https://$DOMAINE/"
  ip_dns=$(getent ahostsv4 "$DOMAINE" 2>/dev/null | awk 'NR==1 {print $1}')
  ip_vps=$(curl -fsS --max-time 10 https://api.ipify.org 2>/dev/null || true)
  if [ -n "$ip_dns" ] && [ -n "$ip_vps" ]; then
    [ "$ip_dns" = "$ip_vps" ] && ok "le DNS de $DOMAINE pointe vers ce VPS ($ip_vps)" || ko "le DNS de $DOMAINE pointe vers $ip_dns, mais ce VPS est $ip_vps"
  fi
fi

docker compose logs --since 30m site 2>/dev/null | grep -q "Traceback" && ko "erreurs Python dans les logs du site (30 dernières minutes)" || ok "pas d'erreur Python dans les logs du site (30 min)"

libre=$(df -P / | awk 'NR==2 {print int($4/1024/1024)}')
[ "${libre:-0}" -ge 3 ] && ok "disque : ${libre} Go libres" || ko "disque presque plein (${libre} Go libres)"
mem=$(free -m | awk '/Mem:/ {print $7}')
[ "${mem:-0}" -ge 200 ] && ok "mémoire disponible : ${mem} Mo" || ko "mémoire disponible faible : ${mem} Mo"
ufw status 2>/dev/null | grep -q "Status: active" && ok "pare-feu actif" || ko "pare-feu inactif (scripts/vps/preparer-vps.sh)"
crontab -l 2>/dev/null | grep -q "scripts/vps/sauvegarder.sh" && ok "sauvegarde automatique programmée" || ko "pas de sauvegarde automatique (crontab, DEPLOIEMENT.md 3.5)"

echo
if [ "$ECHECS" -eq 0 ]; then echo "RÉSUMÉ : tout est OK"; exit 0; fi
echo "RÉSUMÉ : $ECHECS point(s) en échec"; exit 1
