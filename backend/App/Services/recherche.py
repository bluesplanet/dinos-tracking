"""Recherche de comptes Instagram (suggestions du champ « Suivre un compte »), avec photo.

- La recherche passe par un compte relecteur libre (Api/releves.client_libre).
- Pour ménager les comptes : 3 lettres minimum, résultats gardés 5 minutes,
  une recherche toutes les 2 secondes au plus par personne.
- Les photos de profil passent par notre serveur (Instagram bloque souvent ses images affichées
  ailleurs). Le relais ne sert QUE des adresses Instagram qu'il a lui-même signées : ce n'est
  pas un relais ouvert.
"""

import hashlib
import hmac
import secrets
import threading
import time
from collections import OrderedDict
from urllib.parse import quote, urlparse

import httpx

CACHE_SECONDES = 300
ECART_PAR_PERSONNE = 2.0
HOTES_PHOTOS = ("cdninstagram.com", "fbcdn.net")

_secret = secrets.token_bytes(32)
_verrou = threading.Lock()
_resultats: dict[str, tuple[float, list]] = {}
_derniere: dict[int, float] = {}
_photos: "OrderedDict[str, tuple[bytes, str]]" = OrderedDict()


class TropVite(Exception):
    pass


def _signer(url: str) -> str:
    return hmac.new(_secret, url.encode(), hashlib.sha256).hexdigest()[:32]


def lien_photo(url: str | None) -> str | None:
    """Chemin (après /api) vers la photo relayée par notre serveur."""
    if not url:
        return None
    return f"/photo-instagram?u={quote(url, safe='')}&s={_signer(url)}"


def photo(url: str, signature: str) -> tuple[bytes, str]:
    """Le contenu de la photo (gardée en mémoire), si la signature est bonne."""
    if not hmac.compare_digest(_signer(url), signature):
        raise PermissionError("Photo inconnue")
    hote = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or not any(hote == h or hote.endswith("." + h) for h in HOTES_PHOTOS):
        raise PermissionError("Photo inconnue")
    with _verrou:
        if url in _photos:
            _photos.move_to_end(url)
            return _photos[url]
    from Services.images import TAILLE_MAX, TYPES_IMAGES

    with httpx.stream("GET", url, timeout=10, follow_redirects=True) as r:
        r.raise_for_status()
        type_ = r.headers.get("content-type", "image/jpeg").split(";")[0].strip().lower()
        if type_ not in TYPES_IMAGES:
            raise PermissionError("Photo inconnue")
        morceaux, taille = [], 0
        for m in r.iter_bytes():
            taille += len(m)
            if taille > TAILLE_MAX:
                raise PermissionError("Photo trop lourde")
            morceaux.append(m)
    contenu = (b"".join(morceaux), type_)
    with _verrou:
        _photos[url] = contenu
        while len(_photos) > 400:
            _photos.popitem(last=False)
    return contenu


def chercher(utilisateur_id: int, texte: str, client_libre) -> list[dict]:
    """Les comptes Instagram qui correspondent à `texte` (8 au plus)."""
    q = texte.strip().lstrip("@").lower()
    if len(q) < 3:
        return []
    maintenant = time.monotonic()
    with _verrou:
        deja = _resultats.get(q)
        if deja and deja[0] > maintenant:
            return deja[1]
        if maintenant - _derniere.get(utilisateur_id, 0) < ECART_PAR_PERSONNE:
            raise TropVite()
        _derniere[utilisateur_id] = maintenant
    with client_libre(attente=5) as cl:
        delai = cl.delay_range
        cl.delay_range = [0.2, 0.6]  # une recherche doit répondre vite (un peu de pause quand même)
        try:
            brut = cl.private_request("users/search/", params={"query": q, "count": 8})
        finally:
            cl.delay_range = delai
    resultats = [
        {
            "username": u.get("username"),
            "nom": u.get("full_name") or None,
            "photo": lien_photo(u.get("profile_pic_url")),
            "prive": bool(u.get("is_private")),
            "verifie": bool(u.get("is_verified")),
            "abonnes": u.get("follower_count"),
            "contexte": u.get("search_social_context") or u.get("social_context") or None,
        }
        for u in (brut.get("users") or [])[:8]
        if u.get("username")
    ]
    with _verrou:
        _resultats[q] = (maintenant + CACHE_SECONDES, resultats)
        if len(_resultats) > 500:
            for cle in sorted(_resultats, key=lambda k: _resultats[k][0])[:100]:
                _resultats.pop(cle, None)
    return resultats
