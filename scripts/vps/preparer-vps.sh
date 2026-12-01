#!/usr/bin/env bash
# Prépare un VPS Ubuntu 22.04 / 24.04 (ou Debian 12) pour Dinos Tracking. À lancer UNE fois, en root :
#   sudo bash scripts/vps/preparer-vps.sh
# Ce que ça fait : mises à jour, pare-feu (SSH, HTTP, HTTPS seulement), mémoire d'échange (swap) si la RAM est
# petite, Docker + Docker Compose, mises à jour de sécurité automatiques, fuseau horaire, dossier des sauvegardes.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then echo "À lancer en root : sudo bash $0" >&2; exit 1; fi
FUSEAU="${FUSEAU:-Europe/Paris}"

echo "1/6 Mises à jour du système"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -y -q
apt-get install -y -q ca-certificates curl git ufw unattended-upgrades

echo "2/6 Pare-feu : seulement SSH (22), HTTP (80) et HTTPS (443)"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "3/6 Mémoire d'échange (Chromium + PostgreSQL ont besoin de marge)"
RAM_MO=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ ! -f /swapfile ] && [ "$RAM_MO" -lt 8000 ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo "   swap de 2 Go ajouté (RAM : ${RAM_MO} Mo)"
fi

echo "4/6 Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker
docker compose version

echo "5/6 Mises à jour de sécurité automatiques"
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "6/6 Fuseau horaire ($FUSEAU) et dossier des sauvegardes"
timedatectl set-timezone "$FUSEAU" || true
mkdir -p /srv/sauvegardes-tracking
chmod 700 /srv/sauvegardes-tracking

echo
echo "VPS prêt. Suite : DEPLOIEMENT.md, section « VPS » (récupérer le projet, .env, docker compose up)."
