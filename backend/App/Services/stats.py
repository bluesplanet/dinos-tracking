"""Statistiques calculées à partir de la base (aucun appel à Instagram).

Le paramètre `ctx` limite aux comptes que la personne a le droit de voir (voir suivi.py).
"""

from datetime import timedelta

from database import connexion_db
from Services.publications import publications
from Services.suivi import Contexte, trouver_compte
from Services.temps import aujourdhui


def evolution_abonnes(username: str, jours: int = 30, ctx: Contexte | None = None) -> list[dict]:
    """Abonnés, abonnements et nb de posts jour par jour, avec la variation d'un jour à l'autre."""
    depuis = aujourdhui() - timedelta(days=jours - 1)
    with connexion_db() as db:
        compte = trouver_compte(db, username, ctx)
        rows = db.execute(
            """SELECT jour, abonnes, abonnements, publications FROM releves_comptes
               WHERE compte_id = %s AND jour >= %s ORDER BY jour""",
            [compte["id"], depuis],
        ).fetchall()
    precedent = None
    for ligne in rows:
        ligne["variation"] = None if precedent is None else ligne["abonnes"] - precedent
        precedent = ligne["abonnes"]
    return rows


def _moyenne(valeurs: list) -> float | None:
    valeurs = [v for v in valeurs if v is not None]
    return round(sum(valeurs) / len(valeurs), 1) if valeurs else None


def resume(username: str, jours: int = 30, ctx: Contexte | None = None) -> dict:
    """Le résumé d'un compte sur les `jours` derniers jours."""
    evolution = evolution_abonnes(username, jours, ctx)
    dernier = evolution[-1] if evolution else None
    posts = publications(username, du=aujourdhui() - timedelta(days=jours - 1), ctx=ctx)

    moy_likes = _moyenne([p["likes"] for p in posts])
    moy_coms = _moyenne([p["commentaires"] for p in posts])
    abonnes = dernier["abonnes"] if dernier else None
    engagement = None
    if abonnes and moy_likes is not None:
        engagement = round((moy_likes + (moy_coms or 0)) / abonnes * 100, 2)

    meilleure = max(posts, key=lambda p: (p["likes"] or 0) + (p["commentaires"] or 0), default=None)
    par_type: dict[str, int] = {}
    for p in posts:
        par_type[p["type"]] = par_type.get(p["type"], 0) + 1

    return {
        "username": username,
        "jours": jours,
        "abonnes": abonnes,
        "abonnements": dernier["abonnements"] if dernier else None,
        "publications_total": dernier["publications"] if dernier else None,
        "gain_abonnes": (evolution[-1]["abonnes"] - evolution[0]["abonnes"]) if len(evolution) > 1 else None,
        "jours_de_releve": len(evolution),
        "publications_periode": len(posts),
        "publications_par_semaine": round(len(posts) / max(jours, 1) * 7, 1),
        "par_type": par_type,
        "moyenne_likes": moy_likes,
        "moyenne_commentaires": moy_coms,
        "moyenne_vues_videos": _moyenne([p["vues"] for p in posts if p["type"] in ("reel", "video")]),
        "engagement_pourcent": engagement,
        "derniere_publication": posts[0]["publie_le_local"] if posts else None,
        "meilleure_publication": meilleure,
    }
