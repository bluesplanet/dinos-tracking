"""Connexion à Instagram avec instagrapi, automatique, pour un ou plusieurs comptes.

Utilisation :
    cl = connexion()                                   # compte du .env
    cl = connexion("autre_compte", "son_mot_de_passe")  # un autre compte

Fonctionnement de connexion() :
1. Session sauvegardée (sessions/<compte>.json.chiffre, chiffrée avec la clé du site) encore valide -> réutilisée.
2. Sinon, nouvelle session prise dans un vrai Chrome (navigateur.py) :
   connexion automatique avec nom + mot de passe (+ code 2FA si IG_TOTP_SEED).
   Si Instagram demande une vérification, une fenêtre s'ouvre pour la finir à la main.
3. La nouvelle session est sauvegardée.

Le login par mot de passe direct d'instagrapi n'est pas utilisé : Instagram le
refuse (ClientNeedsUpgradeError). Seul un vrai navigateur passe.

sessions/ et navigateur_profils/ donnent accès aux comptes : ne les partage pas.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from instagrapi import Client
from instagrapi.exceptions import ChallengeRequired, LoginRequired

try:
    from .navigateur import IdentifiantsRefuses, recuperer_sessionid
except ImportError:  # lancé directement : python instagram.py
    from navigateur import IdentifiantsRefuses, recuperer_sessionid

DIR_CORE = Path(__file__).resolve().parent
DOSSIER_SESSIONS = DIR_CORE / "sessions"
load_dotenv(DIR_CORE / ".env")


def url_proxy(proxy: dict) -> str:
    """{"server": "http://hote:port", "username": u, "password": p} -> http://u:p@hote:port (ou socks5h://...)"""
    from urllib.parse import quote

    schema, _, hote = proxy["server"].partition("://")
    if schema == "socks5":
        schema = "socks5h"  # le nom des sites est résolu par le proxy (comme le ferait un vrai téléphone)
    if proxy.get("username"):
        auth = quote(proxy["username"], safe="") + ":" + quote(proxy.get("password") or "", safe="")
        return f"{schema}://{auth}@{hote}"
    return proxy["server"]


def fichiers_session(identifiant: str) -> tuple[Path, Path]:
    """(fichier chiffré, ancien fichier en clair) de la session d'un compte."""
    return DOSSIER_SESSIONS / f"{identifiant}.json.chiffre", DOSSIER_SESSIONS / f"{identifiant}.json"


def _lire_session(identifiant: str) -> dict | None:
    """La session sauvegardée (déchiffrée). Un ancien fichier en clair est chiffré puis effacé au passage."""
    import json

    from Services.chiffrement import chiffrer_octets, dechiffrer_octets

    chiffre, clair = fichiers_session(identifiant)
    if chiffre.exists():
        return json.loads(dechiffrer_octets(chiffre.read_bytes()))
    if clair.exists():
        reglages = json.loads(clair.read_text(encoding="utf-8"))
        chiffre.write_bytes(chiffrer_octets(json.dumps(reglages).encode()))
        clair.unlink()
        return reglages
    return None


def _ecrire_session(identifiant: str, cl: Client) -> None:
    import json

    from Services.chiffrement import chiffrer_octets

    DOSSIER_SESSIONS.mkdir(exist_ok=True)
    chiffre, clair = fichiers_session(identifiant)
    chiffre.write_bytes(chiffrer_octets(json.dumps(cl.get_settings(), default=str).encode()))
    clair.unlink(missing_ok=True)


def _session_valide(cl: Client) -> bool:
    try:
        cl.account_info()
        return True
    except (LoginRequired, ChallengeRequired):
        return False


def connexion(
    identifiant: str | None = None,
    mot_de_passe: str | None = None,
    totp_seed: str | None = None,
    proxy: dict | None = None,
    fournir_code=None,
    attente_max: int = 300,
) -> Client:
    """Renvoie un Client instagrapi connecté. Sans argument : le compte du .env.

    proxy : {"server": "http://hote:port", "username": ..., "password": ...} : le navigateur
    et toutes les requêtes passent par lui. fournir_code : voir navigateur.recuperer_sessionid.
    """
    if identifiant is None:
        identifiant = os.getenv("IG_USERNAME")
        mot_de_passe = os.getenv("IG_PASSWORD")
        totp_seed = os.getenv("IG_TOTP_SEED") or None
    if not identifiant:
        raise RuntimeError("Renseigne IG_USERNAME et IG_PASSWORD dans Core/.env")

    cl = Client()
    cl.delay_range = [1, 3]  # petite pause entre les requêtes, comme un humain
    if proxy:
        cl.set_proxy(url_proxy(proxy))
    ancien_sessionid = None

    # 1. Session déjà sauvegardée -> on la réutilise
    reglages = _lire_session(identifiant)
    if reglages:
        cl.set_settings(reglages)
        if proxy:
            cl.set_proxy(url_proxy(proxy))
        ancien_sessionid = cl.sessionid
        if _session_valide(cl):
            print(f"Session existante réutilisée pour @{identifiant}")
            return cl
        print(f"Session expirée pour @{identifiant}, renouvellement...")
        uuids = cl.get_settings()["uuids"]
        cl.set_settings({})
        cl.set_uuids(uuids)  # garde le même "appareil" pour Instagram

    # 2. Nouvelle session via le vrai navigateur
    sessionid = recuperer_sessionid(identifiant, mot_de_passe, totp_seed, exclure=ancien_sessionid,
                                    attente_max=attente_max, proxy=proxy, fournir_code=fournir_code)
    cl.login_by_sessionid(sessionid)

    # 3. Sauvegarde (chiffrée)
    _ecrire_session(identifiant, cl)
    print(f"Connecté, session sauvegardée (chiffrée) pour @{identifiant}")
    return cl


if __name__ == "__main__":
    try:
        cl = connexion()
        print(f"OK : connecté en tant que @{cl.account_info().username}")
    except IdentifiantsRefuses as e:
        print(e, "-> corrige le .env (on ne réessaie pas, pour ne pas bloquer le compte).")
    except ChallengeRequired:
        print("Instagram demande une vérification : ouvre l'appli Instagram, "
              "confirme que c'est bien toi, puis relance.")
