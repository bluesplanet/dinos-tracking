"""Chiffrement des secrets gardés en base et sur le disque (mots de passe Instagram, clés 2FA, proxys,
webhooks Discord, sessions des relecteurs).

La clé est dans backend/App/.env (TRACKING_CLE_CHIFFREMENT). Si elle manque ET que la base n'a encore
aucun secret, elle est créée au premier usage et ajoutée au .env. Si elle manque alors que la base contient
déjà des secrets chiffrés (.env perdu, mauvais fichier...), le site REFUSE de démarrer au lieu de créer
une nouvelle clé qui rendrait tous ces secrets illisibles. Ne la perds pas, ne la partage pas.
"""

import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

FICHIER_ENV = Path(__file__).resolve().parent.parent / ".env"
NOM_CLE = "TRACKING_CLE_CHIFFREMENT"
_fernet: Fernet | None = None
_verrou = threading.Lock()

# Colonnes qui contiennent des secrets chiffrés
COLONNES_CHIFFREES = (("relecteurs", "mot_de_passe"), ("relecteurs", "totp"), ("proxys", "mot_de_passe"),
                      ("proxys", "lien_rotation"), ("discord_salons", "url"), ("secrets", "valeur"))


class CleAbsente(RuntimeError):
    pass


def _secrets_en_base() -> int:
    """Combien de secrets chiffrés la base contient déjà (0 si les tables n'existent pas encore)."""
    from database import connexion_db

    n = 0
    with connexion_db() as db:
        for table, colonne in COLONNES_CHIFFREES:
            try:
                n += db.execute(f"SELECT count(*) AS n FROM {table} WHERE {colonne} IS NOT NULL").fetchone()["n"]
            except Exception:
                db.rollback()
    return n


def _outil() -> Fernet:
    global _fernet
    with _verrou:
        if _fernet is None:
            cle = os.getenv(NOM_CLE)
            if not cle:
                if _secrets_en_base():
                    raise CleAbsente(
                        f"{NOM_CLE} absente de backend/App/.env alors que la base contient des secrets chiffrés : "
                        "remets l'ancienne valeur (sauvegarde du .env). Aucune nouvelle clé n'est créée.")
                cle = Fernet.generate_key().decode()
                with open(FICHIER_ENV, "a", encoding="utf-8") as f:
                    f.write(f"\n# Clé de chiffrement des secrets : ne pas perdre, ne pas partager\n{NOM_CLE}={cle}\n")
                os.environ[NOM_CLE] = cle
            _fernet = Fernet(cle.encode())
        return _fernet


def verifier_au_demarrage() -> None:
    """Appelé au démarrage du site : lève CleAbsente (le site ne démarre pas) si la clé a été perdue."""
    _outil()


def cle_brute() -> bytes:
    """La clé du site (pour dériver d'autres secrets, ex. la signature des adresses d'images)."""
    _outil()
    return os.environ[NOM_CLE].encode()


def chiffrer(texte: str | None) -> str | None:
    if not texte:
        return None
    return _outil().encrypt(texte.encode()).decode()


def dechiffrer(texte: str | None) -> str | None:
    if not texte:
        return None
    try:
        return _outil().decrypt(texte.encode()).decode()
    except InvalidToken:
        raise RuntimeError("Secret illisible : la clé de chiffrement du .env a changé") from None


def chiffrer_octets(donnees: bytes) -> bytes:
    return _outil().encrypt(donnees)


def dechiffrer_octets(donnees: bytes) -> bytes:
    try:
        return _outil().decrypt(donnees)
    except InvalidToken:
        raise RuntimeError("Fichier chiffré illisible : la clé de chiffrement du .env a changé") from None
