"""Comptes Instagram relecteurs : ceux qui font les relevés (page Administration > Comptes).

Les données sont ici ; la connexion et le travail (threads) sont dans Api/releves.py.
États : nouveau -> connexion -> connecte ; ou code_demande (Instagram veut un code, à taper sur
le site), refuse (mauvais mot de passe), repos (bloqué un moment), erreur.
Le mot de passe et la clé 2FA sont chiffrés en base et jamais renvoyés au site.
"""

import os
import re
from pathlib import Path

from dotenv import dotenv_values

from database import connexion_db
from Services import evenements, proxys
from Services.chiffrement import chiffrer, dechiffrer

FICHIER_ENV_CORE = Path(__file__).resolve().parent.parent / "Core" / ".env"


def nettoyer(username: str) -> str:
    return username.strip().lstrip("@").lower()


def _public(r: dict) -> dict:
    return {
        "id": r["id"], "username": r["username"], "a_totp": bool(r["totp"]), "proxy_id": r["proxy_id"],
        "proxy_auto": r["proxy_auto"], "actif": r["actif"], "etat": r["etat"], "derniere_erreur": r["derniere_erreur"],
        "repos_jusqu": r["repos_jusqu"], "connecte_le": r["connecte_le"], "code_demande_le": r["code_demande_le"],
        "ajoute_par": r["ajoute_par"], "via_lien": r["via_lien"], "cree_le": r["cree_le"],
    }


def lister() -> list[dict]:
    with connexion_db() as db:
        rows = db.execute(
            """SELECT r.*, p.nom AS proxy_nom,
                      (SELECT count(*) FROM journal_releves j WHERE j.relecteur_id = r.id AND j.ok
                         AND j.fin > now() - interval '24 hours') AS releves_24h,
                      (SELECT count(*) FROM journal_releves j WHERE j.relecteur_id = r.id AND NOT j.ok
                         AND j.fin > now() - interval '24 hours') AS erreurs_24h
               FROM relecteurs r LEFT JOIN proxys p ON p.id = r.proxy_id ORDER BY r.id"""
        ).fetchall()
    return [{**_public(r), "proxy_nom": r["proxy_nom"], "releves_24h": r["releves_24h"], "erreurs_24h": r["erreurs_24h"]}
            for r in rows]


def lire(relecteur_id: int) -> dict:
    with connexion_db() as db:
        r = db.execute("SELECT * FROM relecteurs WHERE id = %s", [relecteur_id]).fetchone()
    if r is None:
        raise LookupError("Compte relecteur introuvable")
    return r


def secrets_de(r: dict) -> tuple[str | None, str | None]:
    return dechiffrer(r["mot_de_passe"]), dechiffrer(r["totp"])


def ajouter(username: str, mot_de_passe: str, totp: str | None, proxy_id: int | None, proxy_auto: bool,
            ajoute_par: str | None, via_lien: bool = False) -> dict:
    username = nettoyer(username)
    if not username or not mot_de_passe:
        raise ValueError("Il faut le nom d'utilisateur et le mot de passe")
    if not re.fullmatch(r"[a-z0-9._]{1,30}", username) or username in (".", ".."):
        raise ValueError(f"Nom de compte invalide : {username[:30]}")  # il sert aussi de nom de dossier
    totp = (totp or "").replace(" ", "").strip() or None
    with connexion_db() as db:
        if db.execute("SELECT 1 FROM relecteurs WHERE username = %s", [username]).fetchone():
            raise ValueError(f"@{username} est déjà un compte relecteur")
        if proxy_auto:
            proxy_id = proxys.choisir(db)
        r = db.execute(
            """INSERT INTO relecteurs (username, mot_de_passe, totp, proxy_id, proxy_auto, ajoute_par, via_lien)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            [username, chiffrer(mot_de_passe), chiffrer(totp), proxy_id, proxy_auto, ajoute_par, via_lien],
        ).fetchone()
    evenements.publier("relecteurs", "controle")
    return _public(r)


def modifier(relecteur_id: int, champs: dict) -> dict:
    """Champs : mot_de_passe, totp ("" = retirer), proxy_id + proxy_auto, actif.
    Changer le mot de passe ou le proxy relance la connexion (état « nouveau »)."""
    r = lire(relecteur_id)
    maj: dict = {}
    reconnecter = False
    if champs.get("mot_de_passe"):
        maj["mot_de_passe"] = chiffrer(champs["mot_de_passe"])
        reconnecter = True
    if champs.get("totp") is not None:
        maj["totp"] = chiffrer(champs["totp"].replace(" ", "").strip() or None)
        reconnecter = True
    if "proxy_auto" in champs and champs["proxy_auto"] is not None:
        maj["proxy_auto"] = champs["proxy_auto"]
        if champs["proxy_auto"]:
            with connexion_db() as db:
                maj["proxy_id"] = proxys.choisir(db, relecteur_id) if r["proxy_auto"] is False or r["proxy_id"] is None else r["proxy_id"]
        else:
            maj["proxy_id"] = champs.get("proxy_id")
        reconnecter = reconnecter or maj["proxy_id"] != r["proxy_id"]
    if champs.get("actif") is not None:
        maj["actif"] = champs["actif"]
        if champs["actif"] and r["etat"] in ("repos", "erreur"):
            maj["etat"], maj["repos_jusqu"] = "connecte" if r["connecte_le"] else "nouveau", None
    if reconnecter:
        maj.update(etat="nouveau", derniere_erreur=None, code=None)
    if maj:
        with connexion_db() as db:
            db.execute(f"UPDATE relecteurs SET {', '.join(f'{c} = %s' for c in maj)} WHERE id = %s",
                       list(maj.values()) + [relecteur_id])
    evenements.publier("relecteurs", "controle")
    return _public(lire(relecteur_id)) | {"reconnecter": reconnecter}


def effacer_fichiers(username: str) -> None:
    """Session Instagram et profil Chrome du relecteur : ils donnent accès au compte, on les efface."""
    import re
    import shutil

    from Core.instagram import fichiers_session
    from Core.navigateur import DOSSIER_PROFILS

    if not re.fullmatch(r"[a-z0-9._]{1,30}", username or "") or username in (".", ".."):
        return  # jamais un chemin bizarre
    for f in fichiers_session(username):
        f.unlink(missing_ok=True)
    shutil.rmtree(DOSSIER_PROFILS / username, ignore_errors=True)


def supprimer(relecteur_id: int) -> str:
    with connexion_db() as db:
        r = db.execute("DELETE FROM relecteurs WHERE id = %s RETURNING username", [relecteur_id]).fetchone()
    if r is None:
        raise LookupError("Compte relecteur introuvable")
    effacer_fichiers(r["username"])
    evenements.publier("relecteurs", "controle")
    return r["username"]


def noter(relecteur_id: int, **champs) -> None:
    with connexion_db() as db:
        db.execute(f"UPDATE relecteurs SET {', '.join(f'{c} = %s' for c in champs)} WHERE id = %s",
                   list(champs.values()) + [relecteur_id])
    evenements.publier("relecteurs", "controle")


def donner_code(relecteur_id: int, code: str) -> None:
    code = code.replace(" ", "").strip()
    if not code.isdigit() or not 4 <= len(code) <= 8:
        raise ValueError("Le code doit faire 4 à 8 chiffres")
    r = lire(relecteur_id)
    if r["etat"] != "code_demande":
        raise ValueError("Ce compte n'attend pas de code")
    noter(relecteur_id, code=code)


def prendre_code(relecteur_id: int) -> str | None:
    """Le code tapé sur le site (une seule fois), et passe le compte en « code_demande » s'il ne l'est pas."""
    with connexion_db() as db:
        r = db.execute("SELECT code, etat FROM relecteurs WHERE id = %s FOR UPDATE", [relecteur_id]).fetchone()
        if r is None:
            return None
        if r["code"]:
            db.execute("UPDATE relecteurs SET code = NULL, etat = 'connexion' WHERE id = %s", [relecteur_id])
            return r["code"]
        if r["etat"] != "code_demande":
            db.execute("UPDATE relecteurs SET etat = 'code_demande', code_demande_le = now() WHERE id = %s", [relecteur_id])
            from Services import journal

            journal.noter("avertissement", "connexion", f"Relecteur {relecteur_id} : Instagram demande un code")
    return None


def importer_compte_env() -> None:
    """Au 1er démarrage : le compte de Core/.env devient le premier relecteur (sa session est déjà là)."""
    valeurs = dotenv_values(FICHIER_ENV_CORE) if FICHIER_ENV_CORE.exists() else {}
    username = valeurs.get("IG_USERNAME") or os.getenv("IG_USERNAME")
    if not username:
        return
    with connexion_db() as db:
        if db.execute("SELECT 1 FROM relecteurs").fetchone():
            return
    ajouter(username, valeurs.get("IG_PASSWORD") or "", valeurs.get("IG_TOTP_SEED"), None, True, "Core/.env")




# --- Import d'une liste de comptes relecteurs (.txt) ------------------------------------
def lire_liste(texte: str) -> tuple[list[tuple[str, str, str | None]], list[dict]]:
    """Une ligne = « nom:motdepasse » ou « nom:motdepasse:cléDeux-Facteurs ». # = commentaire.
    Renvoie (comptes, erreurs) ; les erreurs ne contiennent jamais de mot de passe."""
    import re

    comptes, erreurs, vus = [], [], set()
    for n, ligne in enumerate(texte.splitlines(), start=1):
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        nom, sep, reste = ligne.partition(":")
        nom = nettoyer(nom)
        if not sep or not nom or not reste:
            erreurs.append({"ligne": n, "erreur": "format attendu : nom:motdepasse (ou nom:motdepasse:clé2FA)"})
            continue
        if not re.fullmatch(r"[a-z0-9._]{1,30}", nom):
            erreurs.append({"ligne": n, "erreur": f"nom de compte invalide : {nom[:30]}"})
            continue
        mot_de_passe, totp = reste, None
        if ":" in reste:
            debut, _, fin = reste.rpartition(":")
            if re.fullmatch(r"[A-Za-z2-7 ]{16,}", fin.strip()):  # une clé 2FA (base32)
                mot_de_passe, totp = debut, fin.strip()
        if nom in vus:
            continue
        vus.add(nom)
        comptes.append((nom, mot_de_passe, totp))
    return comptes, erreurs


def importer(texte: str, ajoute_par: str) -> dict:
    comptes, erreurs = lire_liste(texte)
    if not comptes and not erreurs:
        raise ValueError("Aucun compte trouvé dans la liste")
    ajoutes, deja = [], []
    for nom, mot_de_passe, totp in comptes:
        try:
            ajouter(nom, mot_de_passe, totp, None, True, ajoute_par)
            ajoutes.append(nom)
        except ValueError as e:
            if "déjà" in str(e):
                deja.append(nom)
            else:
                erreurs.append({"compte": nom, "erreur": str(e)})
    from Services import journal

    journal.noter("avertissement" if erreurs else "info", "connexion",
                  f"Import de comptes relecteurs par {ajoute_par} : {len(ajoutes)} ajouté(s), {len(deja)} déjà là, {len(erreurs)} erreur(s)")
    return {"ajoutes": ajoutes, "deja": deja, "erreurs": erreurs}
