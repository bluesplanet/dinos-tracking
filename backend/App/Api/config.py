"""Réglages de l'API, lus dans backend/App/.env."""

import os
from pathlib import Path

from dotenv import load_dotenv

DIR_APP = Path(__file__).resolve().parent.parent
load_dotenv(DIR_APP / ".env")

DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")

# Développeurs (IDs Discord séparés par des virgules) : gèrent les serveurs acceptés, sont
# admin partout, et ne peuvent pas être rétrogradés depuis l'interface.
DISCORD_DEVELOPPEURS = {
    i.strip() for i in (os.getenv("DISCORD_DEVELOPPEURS") or os.getenv("DISCORD_ADMINS", "")).split(",") if i.strip()
}


# Interface construite (npm run build dans frontend/) servie par l'API elle-même
DIR_FRONTEND = DIR_APP.parent.parent / "frontend" / "dist"
