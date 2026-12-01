"""Connexion via Discord : chaque personne a son propre compte sur le site.

1. Le site demande un "code" à Discord (bouton « Se connecter avec Discord »).
2. Il l'envoie à POST /api/token : on l'échange contre un access_token Discord.
3. À chaque requête, le site envoie ce token. On demande à Discord à qui il
   appartient et la liste de ses serveurs (résultat gardé 10 min par défaut, réglable), puis on charge
   son compte (créé automatiquement à la 1re connexion) et ses serveurs acceptés.
4. L'en-tête X-Serveurs (ex. "1,3") dit quels serveurs la personne a sélectionnés.
5. L'en-tête X-Voir-Comme (id d'une personne) : un développeur voit le site comme elle,
   en lecture seule (aucune modification possible dans ce mode).
"""

import hashlib
import random
import re
import threading
import time

import requests
from fastapi import Depends, Header, HTTPException, Request

from Api import serveurs
from Api.config import DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET
from Services.suivi import Contexte

DISCORD_API = "https://discord.com/api/v10"
_DUREE_CACHE = 600  # secondes (10 min), par défaut ; réglable : Administration > Intégrations > Bot Discord


def _duree_cache() -> float:
    """Secondes avant la prochaine vérification auprès de Discord pour une personne.

    Réglage verif_acces_secondes (délai maximal), moins un décalage tiré au hasard dans verif_acces_etalement :
    les personnes ne sont pas toutes revérifiées en même temps (par exemple après un redémarrage du site),
    et le délai maximal n'est jamais dépassé.
    """
    try:
        from Services import reglages

        r = reglages.tout()
        duree = float(r["verif_acces_secondes"])
        etalement = min(float(r["verif_acces_etalement"]), duree - 5)
    except Exception:
        duree, etalement = float(_DUREE_CACHE), 0.0
    return duree - random.uniform(0, max(0.0, etalement))
_cache_tokens: dict[str, tuple[dict, float]] = {}
# Jetons refusés (gardés 60 s, par empreinte) et échecs par adresse IP : des jetons inventés en boucle
# ne doivent pas faire appeler Discord à chaque fois (Discord bannit les IP qui font trop de requêtes refusées).
_refuses: dict[str, float] = {}
_echecs_ip: dict[str, list[float]] = {}
_verrou_echecs = threading.Lock()
ECHECS_MAX = 20  # par IP et par 10 minutes
_FORME_JETON = re.compile(r"^[A-Za-z0-9._\-]{20,128}$")


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def noter_echec(ip: str | None) -> None:
    if not ip:
        return
    instant = time.monotonic()
    with _verrou_echecs:
        liste = [t for t in _echecs_ip.get(ip, []) if t > instant - 600]
        liste.append(instant)
        _echecs_ip[ip] = liste
        if len(_echecs_ip) > 5000:
            for k in [k for k, v in _echecs_ip.items() if not v or v[-1] < instant - 600]:
                _echecs_ip.pop(k, None)


# Plafond global : appels à Discord pour des jetons pas encore connus (le cache sert tous les autres).
# Même avec des milliers d'adresses IP différentes, le site ne fait jamais assez de requêtes refusées
# pour se faire bannir par Discord (≈ 10 000 refus / 10 min).
APPELS_INCONNUS_MINUTE = 120
_appels_inconnus: list[float] = []
_limites: dict[tuple[str, str], list[float]] = {}


def limiter(cle: str, ip: str | None, maximum: int, fenetre: float, message: str) -> None:
    """Limite simple par adresse IP (ex. /api/token : 10 par minute)."""
    if not ip:
        return
    instant = time.monotonic()
    with _verrou_echecs:
        liste = [t for t in _limites.get((cle, ip), []) if t > instant - fenetre]
        if len(liste) >= maximum:
            raise HTTPException(429, message)
        liste.append(instant)
        _limites[(cle, ip)] = liste
        if len(_limites) > 5000:
            for k in [k for k, v in _limites.items() if not v or v[-1] < instant - fenetre]:
                _limites.pop(k, None)


INCONNUS_PAR_IP = 10  # par minute


def _compter_appel_inconnu(ip: str | None = None) -> None:
    if ip:
        limiter("inconnu", ip, INCONNUS_PAR_IP, 60, "Trop de tentatives de connexion : réessaie dans une minute")
    instant = time.monotonic()
    with _verrou_echecs:
        while _appels_inconnus and _appels_inconnus[0] < instant - 60:
            _appels_inconnus.pop(0)
        if len(_appels_inconnus) >= APPELS_INCONNUS_MINUTE:
            raise HTTPException(503, "Trop de connexions en même temps : réessaie dans une minute")
        _appels_inconnus.append(instant)


def verifier_ip(ip: str | None) -> None:
    """Trop de jetons refusés depuis cette adresse : on ne demande plus à Discord pendant un moment."""
    if not ip:
        return
    instant = time.monotonic()
    with _verrou_echecs:
        recents = [t for t in _echecs_ip.get(ip, []) if t > instant - 600]
    if len(recents) >= ECHECS_MAX:
        raise HTTPException(429, "Trop de tentatives de connexion refusées : réessaie dans quelques minutes")


def echanger_code(code: str, redirect_uri: str) -> str:
    """Code d'autorisation Discord -> access_token.

    redirect_uri : l'adresse du site ; Discord vérifie qu'elle est enregistrée dans OAuth2 > Redirects.
    """
    if not DISCORD_CLIENT_SECRET:
        raise HTTPException(500, "DISCORD_CLIENT_SECRET manquant dans backend/App/.env")
    donnees = {
        "client_id": DISCORD_CLIENT_ID,
        "client_secret": DISCORD_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
    }
    r = requests.post(f"{DISCORD_API}/oauth2/token", data=donnees, timeout=15)
    if not r.ok:
        erreur = r.json().get("error", "") if r.headers.get("content-type", "").startswith("application/json") else ""
        explications = {
            "invalid_client": "DISCORD_CLIENT_SECRET incorrect dans backend/App/.env "
                              "(il faut le Client Secret de OAuth2, pas le Token du bot)",
            "invalid_grant": "code expiré ou adresse de redirection non enregistrée dans OAuth2 > Redirects",
        }
        raise HTTPException(401, f"Discord a refusé la connexion : {explications.get(erreur, erreur or r.status_code)}")
    return r.json()["access_token"]


def _infos_discord(access_token: str, ip: str | None = None) -> tuple[dict, bool]:
    """(infos, fraiches) : la personne Discord du token et la liste de ses serveurs.

    `fraiches` vaut True quand on vient de demander à Discord (pas depuis le cache).
    """
    instant = time.monotonic()
    en_cache = _cache_tokens.get(access_token)
    if en_cache and en_cache[1] > instant:
        return en_cache[0], False
    if not _FORME_JETON.match(access_token or ""):
        raise HTTPException(401, "Session Discord invalide, reconnecte-toi")
    empreinte = _empreinte(access_token)
    if _refuses.get(empreinte, 0) > instant:
        raise HTTPException(401, "Session Discord expirée, reconnecte-toi")

    def refuser(message: str):
        if len(_refuses) > 5000:
            for k in [k for k, v in _refuses.items() if v < instant]:
                _refuses.pop(k, None)
        _refuses[empreinte] = instant + 60
        raise HTTPException(401, message)

    _compter_appel_inconnu(ip)
    entetes = {"Authorization": f"Bearer {access_token}"}
    # /oauth2/@me : la personne ET l'application qui a donné le jeton. Un jeton donné à une autre
    # application Discord (un autre site, un bot) ne doit jamais ouvrir une session ici.
    r = requests.get(f"{DISCORD_API}/oauth2/@me", headers=entetes, timeout=15)
    if r.status_code == 429:
        raise HTTPException(503, "Discord est surchargé, réessaie dans quelques secondes")
    if not r.ok:
        refuser("Session Discord expirée, reconnecte-toi")
    autorisation = r.json()
    if str((autorisation.get("application") or {}).get("id")) != str(DISCORD_CLIENT_ID) or not autorisation.get("user"):
        refuser("Ce jeton Discord n'a pas été donné à ce site : reconnecte-toi")
    if "guilds" not in (autorisation.get("scopes") or []):
        refuser("Autorisation Discord incomplète, reconnecte-toi")
    g = requests.get(f"{DISCORD_API}/users/@me/guilds", headers=entetes, timeout=15)
    if g.status_code in (401, 403):
        raise HTTPException(401, "Autorisation Discord incomplète, reconnecte-toi")
    if g.status_code == 429:
        raise HTTPException(503, "Discord est surchargé, réessaie dans quelques secondes")
    if not g.ok:
        raise HTTPException(502, f"Discord ne répond pas correctement ({g.status_code})")

    infos = {"discord": autorisation["user"], "guilds": [{"id": x["id"], "name": x.get("name")} for x in g.json()]}
    if len(_cache_tokens) > 500:  # jetons expirés : oubliés
        for k in [k for k, v in _cache_tokens.items() if v[1] < instant]:
            _cache_tokens.pop(k, None)
    _cache_tokens[access_token] = (infos, instant + _duree_cache())
    return infos, True


def oublier_discord(discord_id: str) -> None:
    """Bot Discord : cette personne vient d'être bannie, on oublie ses serveurs gardés en mémoire."""
    for jeton, (infos, _) in list(_cache_tokens.items()):
        if str(infos["discord"].get("id")) == discord_id:
            _cache_tokens.pop(jeton, None)


def connecter(access_token: str, ip: str | None = None) -> dict:
    """Le compte de la personne et ses serveurs accessibles, ou un refus."""
    infos, fraiches = _infos_discord(access_token, ip)
    discord = infos["discord"]
    # On ne réécrit en base qu'au rafraîchissement du cache (toutes les 10 min par défaut)
    moi = None if fraiches else serveurs.par_discord_id(discord["id"])
    if moi is None:
        moi = serveurs.enregistrer_connexion(discord, infos["guilds"])
    # Accès = être membre (non banni) d'au moins un serveur partenaire, développeurs compris.
    # Seule exception : aucun serveur n'est encore ajouté (1re mise en route), un développeur peut entrer pour en ajouter.
    if not moi["serveurs"] and not (moi["developpeur"] and not serveurs.il_y_a_des_serveurs()):
        raise HTTPException(403, "Pas d'accès : ce site est réservé aux membres (non bannis) des serveurs Discord partenaires.",
                            headers={"X-Acces": "refuse"})
    return moi


def _jeton(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Connexion Discord requise")
    return authorization.removeprefix("Bearer ")


def utilisateur_connecte(
    request: Request,
    authorization: str | None = Header(default=None),
    x_voir_comme: str | None = Header(default=None),
) -> dict:
    """Dépendance FastAPI : la personne qui fait la requête (avec ses serveurs).

    En mode "Voir comme" (développeur seulement), c'est la personne regardée, avec
    `vu_par` = le développeur ; seules les lectures (GET) sont permises.
    """
    ip = request.client.host if request.client else None
    verifier_ip(ip)
    try:
        moi = connecter(_jeton(authorization), ip)
    except HTTPException as e:
        if e.status_code == 401:
            noter_echec(ip)
        raise
    if not x_voir_comme:
        return moi
    if not moi["developpeur"]:
        raise HTTPException(403, "« Voir comme » est réservé aux développeurs")
    cible = serveurs.charger_moi(int(x_voir_comme)) if x_voir_comme.isdigit() else None
    if cible is None:
        raise HTTPException(404, "Personne introuvable")
    if request.method not in ("GET", "HEAD"):
        raise HTTPException(403, "Mode « Voir comme » : lecture seule, reviens à ton compte pour modifier")
    cible["vu_par"] = {"id": moi["id"], "nom": moi["nom"] or moi["username"]}
    return cible


def mes_guilds_discord(authorization: str | None = Header(default=None)) -> list[dict]:
    """Dépendance FastAPI : les serveurs Discord de la personne connectée ([{id, name}])."""
    return _infos_discord(_jeton(authorization))[0]["guilds"]


def contexte_requete(
    moi: dict = Depends(utilisateur_connecte), x_serveurs: str | None = Header(default=None)
) -> tuple[dict, Contexte]:
    """Dépendance FastAPI : (moi, contexte) pour les serveurs sélectionnés (en-tête X-Serveurs)."""
    selection = [int(x) for x in (x_serveurs or "").split(",") if x.strip().isdigit()]
    return moi, serveurs.contexte(moi, selection)


def developpeur_requis(moi: dict = Depends(utilisateur_connecte)) -> dict:
    if not moi["developpeur"]:
        raise HTTPException(403, "Réservé aux développeurs")
    return moi
