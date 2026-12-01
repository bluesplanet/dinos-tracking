"""API REST publique « Dinos Tracking V1 » (/dinos-tracking-v1) : clés, limites, journal des appels, relevés programmés.

- Une clé appartient à UN serveur : elle ne voit et ne modifie que les comptes suivis sur ce serveur.
- On ne garde que l'empreinte SHA-256 de la clé : elle est montrée une seule fois, à sa création.
- Permissions : lecture, comptes (ajouter / modifier / ne plus suivre), releves (lancer / programmer).
- Limites : celles du site (réglées par un développeur) s'appliquent à chaque clé ; chaque clé peut avoir
  les siennes : un admin peut les baisser (jusqu'au plafond du site), un développeur peut aller au-delà.
  Appels par minute et par jour, comptes ajoutés par jour, relevés demandés par heure. Au-delà : 429 + Retry-After.
"""

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from psycopg.types.json import Jsonb

from database import connexion_db
from Services import reglages

NOM = "Dinos Tracking"
VERSION = "1.0.0"
PERMISSIONS = {
    "lecture": "Lire les comptes, leurs chiffres, publications, VA, top et alertes",
    "comptes": "Ajouter un compte, changer son VA, le mettre en pause, ne plus le suivre",
    "releves": "Lancer un relevé tout de suite ou le programmer, l'annuler",
}
PREFIXE = "it_live_"

_jour: dict[int, tuple[float, int]] = {}  # clé -> (relire après, appels des 24 h)
_verrou = threading.Lock()
_minute: dict[int, deque] = defaultdict(deque)  # appels de la dernière minute, par clé


class LimiteAtteinte(Exception):
    def __init__(self, message: str, attente: int):
        super().__init__(message)
        self.attente = attente


def empreinte(cle: str) -> str:
    return hashlib.sha256(cle.encode()).hexdigest()


# --- Clés (Administration > Intégrations > API REST) ------------------------------------
def lister_cles(serveur_id: int) -> list[dict]:
    with connexion_db() as db:
        return db.execute(
            """SELECT k.id, k.nom, k.fin, k.permissions, k.actif, k.cree_le, k.dernier_appel, k.appels, k.limites,
                      coalesce(u.nom, u.username) AS cree_par,
                      (SELECT count(*) FROM api_appels a WHERE a.cle_id = k.id AND a.cree_le > now() - interval '24 hours') AS appels_24h
               FROM api_cles k LEFT JOIN utilisateurs u ON u.id = k.cree_par
               WHERE k.serveur_id = %s ORDER BY k.actif DESC, k.cree_le DESC""",
            [serveur_id],
        ).fetchall()


def _permissions(liste: list[str]) -> list[str]:
    p = [x for x in PERMISSIONS if x in (liste or [])]
    if not p:
        raise ValueError("Choisis au moins une permission")
    return p


def creer_cle(serveur_id: int, nom: str, permissions: list[str], cree_par: int | None) -> dict:
    """Crée une clé et la renvoie EN CLAIR, une seule fois."""
    nom = (nom or "").strip()[:40]
    if not nom:
        raise ValueError("Donne un nom à la clé (l'outil qui va s'en servir)")
    cle = PREFIXE + secrets.token_urlsafe(32)
    with connexion_db() as db:
        if db.execute("SELECT count(*) AS n FROM api_cles WHERE serveur_id = %s AND actif", [serveur_id]).fetchone()["n"] >= 20:
            raise ValueError("20 clés actives au plus par serveur : coupe celles qui ne servent plus")
        ligne = db.execute(
            """INSERT INTO api_cles (serveur_id, nom, empreinte, fin, permissions, cree_par)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, nom, fin, permissions, actif, cree_le""",
            [serveur_id, nom, empreinte(cle), cle[-4:], _permissions(permissions), cree_par],
        ).fetchone()
    return {**ligne, "cle": cle}


BORNES = {"par_minute": (1, 600), "par_jour": (10, 1_000_000), "ajouts_par_jour": (0, 5000), "releves_par_heure": (0, 2000)}


def _valider_limites(valeurs: dict, plafond: dict | None) -> dict:
    """Limites propres à une clé. plafond=None : développeur (pas de plafond, seulement les bornes)."""
    propres = {}
    for k, (bas, haut) in BORNES.items():
        v = valeurs.get(k)
        if v is None:
            continue
        v = int(v)
        if not bas <= v <= haut:
            raise ValueError(f"« {k} » : entre {bas} et {haut}")
        if plafond is not None and v > plafond[k]:
            raise PermissionError(f"« {k} » : {v} dépasse le plafond du site ({plafond[k]}), seul un développeur peut aller au-delà")
        propres[k] = v
    return propres


def modifier_cle(serveur_id: int, cle_id: int, champs: dict, developpeur: bool = False) -> None:
    maj = {}
    if "limites" in champs:
        propres = _valider_limites(champs["limites"] or {}, None if developpeur else limites())
        maj["limites"] = Jsonb({**propres, "_dev": bool(developpeur)}) if propres else None
    if "nom" in champs and champs["nom"] is not None:
        maj["nom"] = champs["nom"].strip()[:40] or "Clé"
    if "permissions" in champs and champs["permissions"] is not None:
        maj["permissions"] = _permissions(champs["permissions"])
    if "actif" in champs and champs["actif"] is not None:
        maj["actif"] = bool(champs["actif"])
    if not maj:
        return
    with connexion_db() as db:
        n = db.execute(
            f"UPDATE api_cles SET {', '.join(f'{k} = %s' for k in maj)} WHERE id = %s AND serveur_id = %s",
            [*maj.values(), cle_id, serveur_id],
        ).rowcount
    if not n:
        raise LookupError("Clé introuvable sur ce serveur")


def supprimer_cle(serveur_id: int, cle_id: int) -> None:
    with connexion_db() as db:
        if not db.execute("DELETE FROM api_cles WHERE id = %s AND serveur_id = %s", [cle_id, serveur_id]).rowcount:
            raise LookupError("Clé introuvable sur ce serveur")


def statistiques(serveur_id: int) -> dict:
    with connexion_db() as db:
        s = db.execute(
            """SELECT count(*) FILTER (WHERE a.cree_le > now() - interval '24 hours') AS appels_24h,
                      count(*) FILTER (WHERE a.cree_le > now() - interval '24 hours' AND a.statut = 429) AS refuses_24h,
                      count(*) FILTER (WHERE a.cree_le > now() - interval '24 hours' AND a.statut >= 400 AND a.statut <> 429) AS erreurs_24h
               FROM api_appels a JOIN api_cles k ON k.id = a.cle_id WHERE k.serveur_id = %s""",
            [serveur_id],
        ).fetchone()
        s["cles_actives"] = db.execute("SELECT count(*) AS n FROM api_cles WHERE serveur_id = %s AND actif",
                                       [serveur_id]).fetchone()["n"]
        s["derniers"] = db.execute(
            """SELECT a.methode, a.route, a.statut, a.duree_ms, a.cree_le, k.nom AS cle
               FROM api_appels a JOIN api_cles k ON k.id = a.cle_id WHERE k.serveur_id = %s
               ORDER BY a.id DESC LIMIT 15""",
            [serveur_id],
        ).fetchall()
    return s


def url_publique() -> str:
    """L'adresse publique du site (réglage, sinon TRACKING_URL_PUBLIQUE du .env), sans / à la fin ; "" si inconnue."""
    import os

    return (reglages.lire("url_publique") or os.getenv("TRACKING_URL_PUBLIQUE") or "").strip().rstrip("/")


def changer_url_publique(url: str) -> str:
    import re

    url = (url or "").strip().rstrip("/")
    if url and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?", url):
        raise ValueError("Adresse attendue : https://mon-domaine.fr (sans chemin ni espace)")
    reglages.ecrire({"url_publique": url})
    return url_publique()


def limites(cle: dict | None = None) -> dict:
    """Les limites du site, ou celles d'une clé (ses limites propres par-dessus celles du site)."""
    site = {**reglages.DEFAUTS["api_limites"], **(reglages.lire("api_limites") or {})}
    propres = dict((cle or {}).get("limites") or {})
    par_dev = propres.pop("_dev", False)
    # Réglées par un admin : plafonnées par le site (si un dev baisse le plafond, elles baissent aussi)
    return {k: (v if par_dev or k not in site else min(v, site[k])) for k, v in {**site, **propres}.items()}


def changer_limites(valeurs: dict) -> dict:
    nouvelles = limites()
    for k, (bas, haut) in BORNES.items():
        if k in valeurs and valeurs[k] is not None:
            v = int(valeurs[k])
            if not bas <= v <= haut:
                raise ValueError(f"« {k} » : entre {bas} et {haut}")
            nouvelles[k] = v
    reglages.ecrire({"api_limites": nouvelles})
    return nouvelles


# --- Côté API : qui appelle, et a-t-il le droit ----------------------------------------------
def trouver(cle: str) -> dict | None:
    if not cle or not cle.startswith(PREFIXE) or len(cle) > 100:
        return None
    with connexion_db() as db:
        return db.execute(
            """SELECT k.*, sv.nom AS serveur_nom, sv.actif AS serveur_actif FROM api_cles k
               JOIN serveurs sv ON sv.id = k.serveur_id WHERE k.empreinte = %s""",
            [empreinte(cle)],
        ).fetchone()


def verifier_debit(cle: dict) -> dict:
    """Appels par minute (en mémoire) et par jour (en base), selon les limites de la clé. Renvoie ce qu'il reste."""
    lim = limites(cle)
    cle_id = cle["id"]
    ici = time.monotonic()
    with _verrou:
        q = _minute[cle_id]
        while q and q[0] < ici - 60:
            q.popleft()
        if len(q) >= lim["par_minute"]:
            raise LimiteAtteinte(f"Limite atteinte : {lim['par_minute']} appels par minute", int(60 - (ici - q[0])) + 1)
        q.append(ici)
        reste_minute = lim["par_minute"] - len(q)
    # Appels des 24 h : relus en base au plus toutes les 30 s, comptés en mémoire entre-temps
    garde = _jour.get(cle_id)
    if garde and garde[0] > ici:
        jour = garde[1]
    else:
        with connexion_db() as db:
            jour = db.execute("""SELECT count(*) AS n FROM api_appels WHERE cle_id = %s AND statut <> 429
                                 AND cree_le > now() - interval '24 hours'""",
                              [cle_id]).fetchone()["n"]
    _jour[cle_id] = (garde[0] if garde and garde[0] > ici else ici + 30, jour + 1)
    if jour >= lim["par_jour"]:
        raise LimiteAtteinte(f"Limite atteinte : {lim['par_jour']} appels par 24 heures", 3600)
    return {"minute": reste_minute, "jour": lim["par_jour"] - jour - 1}


# Quantités réservées par les appels en cours (pas encore notés dans api_appels) : des appels envoyés
# en même temps ne peuvent pas dépasser la limite à eux tous.
_reserves: dict[int, tuple[int, str, int, float]] = {}
_numero_reserve = 0
_verrou_quantite = threading.Lock()


def verifier_quantite(cle_id: int, route: str, demande: int, limite: int, heures: int, quoi: str) -> int:
    """Limite par action (comptes ajoutés, relevés demandés) sur une fenêtre glissante.
    Réserve la quantité demandée et renvoie le numéro de la réserve (à libérer une fois l'appel noté)."""
    global _numero_reserve
    with _verrou_quantite:
        instant = time.monotonic()
        for k in [k for k, v in _reserves.items() if v[3] < instant]:
            _reserves.pop(k, None)
        en_cours = sum(q for c, r, q, _ in _reserves.values() if c == cle_id and r == route)
        with connexion_db() as db:
            deja = db.execute(
                """SELECT coalesce(sum(quantite), 0) AS n FROM api_appels WHERE cle_id = %s AND route = %s
                     AND statut < 400 AND cree_le > now() - make_interval(hours => %s)""",
                [cle_id, route, heures],
            ).fetchone()["n"]
        if deja + en_cours + demande > limite:
            raise LimiteAtteinte(f"Limite atteinte : {limite} {quoi} par {heures} h (déjà {deja + en_cours})",
                                 3600 if heures == 1 else 3600 * 4)
        _numero_reserve += 1
        _reserves[_numero_reserve] = (cle_id, route, demande, instant + 300)
        return _numero_reserve


def liberer_quantite(numero: int | None) -> None:
    if numero is not None:
        with _verrou_quantite:
            _reserves.pop(numero, None)


def noter_appel(cle_id: int | None, methode: str, route: str, statut: int, quantite: int, duree_ms: int, ip: str | None) -> None:
    with connexion_db() as db:
        db.execute(
            """INSERT INTO api_appels (cle_id, methode, route, statut, quantite, duree_ms, ip)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [cle_id, methode, route, statut, quantite, duree_ms, ip],
        )
        if cle_id:
            db.execute("UPDATE api_cles SET dernier_appel = now(), appels = appels + 1 WHERE id = %s", [cle_id])
        # Le journal des appels est gardé 30 jours
        if secrets.randbelow(200) == 0:
            db.execute("DELETE FROM api_appels WHERE cree_le < now() - interval '30 days'")


# --- Relevés programmés --------------------------------------------------------------------
def remettre_programme(programme_id: int) -> None:
    """Le lancement a raté : le relevé repasse « programmé » (repris au tour suivant, pas perdu)."""
    with connexion_db() as db:
        db.execute("UPDATE releves_programmes SET etat = 'programme' WHERE id = %s AND etat = 'lance'", [programme_id])


def programmes_dus() -> list[dict]:
    """Les relevés programmés dont l'heure est venue (passés à « lancé »)."""
    with connexion_db() as db:
        return db.execute(
            """UPDATE releves_programmes SET etat = 'lance' WHERE etat = 'programme' AND quand <= now()
               RETURNING id, serveur_id, compte_ids"""
        ).fetchall()
