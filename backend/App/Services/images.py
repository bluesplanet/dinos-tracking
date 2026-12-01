"""Images copiées d'Instagram (photos de profil, miniatures des posts).

Les liens d'Instagram expirent au bout de quelques jours : on garde une copie dans
la table images, servie par l'API sur /api/images/<clé> (sans connexion, pour les balises <img>).
La clé finit par une signature (HMAC tirée de la clé de chiffrement du site) : on ne peut pas
deviner les adresses des images des autres comptes ni les parcourir une par une.
"""

import hashlib
import hmac
import re

import requests

SIGNEE = re.compile(r"-[0-9a-f]{16}$")
TYPES_IMAGES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/avif"}
TAILLE_MAX = 5 * 1024 * 1024  # 5 Mo


def _secret() -> bytes:
    from Services.chiffrement import cle_brute

    return hashlib.sha256(b"images:" + cle_brute()).digest()


def cle_signee(base: str) -> str:
    """« profil-12 » -> « profil-12-<16 caractères> » (toujours la même pour une même base)."""
    if SIGNEE.search(base):
        return base
    return f"{base}-{hmac.new(_secret(), base.encode(), hashlib.sha256).hexdigest()[:16]}"


def telecharger_image(url: str | None) -> tuple[str, bytes] | None:
    """Télécharge une image d'Instagram : (type, contenu), ou None. À faire HORS d'une transaction
    (jusqu'à 15 s par image : on ne garde pas une connexion à la base ouverte pendant ce temps)."""
    if not url:
        return None
    try:
        with requests.get(url, timeout=15, stream=True) as r:
            type_ = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if not r.ok or type_ not in TYPES_IMAGES:
                return None
            contenu = b""
            for morceau in r.iter_content(64 * 1024):
                contenu += morceau
                if len(contenu) > TAILLE_MAX:  # image anormale : pas gardée
                    return None
    except requests.RequestException:
        return None
    return type_, contenu


def ranger_image(db, cle: str, image: tuple[str, bytes] | None) -> str | None:
    """Range une image déjà téléchargée dans la table images. Renvoie la clé (signée), ou None."""
    if image is None:
        return None
    cle = cle_signee(cle)
    db.execute(
        """INSERT INTO images (cle, type, contenu, maj_le) VALUES (%s, %s, %s, now())
           ON CONFLICT (cle) DO UPDATE SET type = EXCLUDED.type, contenu = EXCLUDED.contenu, maj_le = now()""",
        [cle, image[0], image[1]],
    )
    return cle


def copier_image(db, cle: str, url: str | None) -> str | None:
    """Télécharge et range (pour un appel isolé ; dans un relevé, télécharger d'abord puis ranger)."""
    return ranger_image(db, cle, telecharger_image(url))


def signer_anciennes() -> int:
    """Au démarrage : les images gardées avant la signature reçoivent leur clé signée (et les liens suivent)."""
    from database import connexion_db

    n = 0
    with connexion_db() as db:
        for r in db.execute("SELECT cle FROM images WHERE cle !~ '-[0-9a-f]{16}$'").fetchall():
            nouvelle = cle_signee(r["cle"])
            if db.execute("SELECT 1 FROM images WHERE cle = %s", [nouvelle]).fetchone():
                db.execute("DELETE FROM images WHERE cle = %s", [r["cle"]])
            else:
                db.execute("UPDATE images SET cle = %s WHERE cle = %s", [nouvelle, r["cle"]])
            db.execute("UPDATE comptes_instagram SET photo = %s WHERE photo = %s", [nouvelle, r["cle"]])
            db.execute("UPDATE publications SET miniature = %s WHERE miniature = %s", [nouvelle, r["cle"]])
            n += 1
    return n
