"""Lecture des publications enregistrées (aucun appel à Instagram).

Attention : on ne connaît que les publications vues lors des collectes. Un post
publié puis supprimé entre deux collectes n'apparaîtra pas.

Le paramètre `ctx` limite aux comptes que la personne a le droit de voir (voir suivi.py).
"""

from datetime import date, datetime, time, timedelta

from database import connexion_db
from Services.liens import lien_publication
from Services.suivi import Contexte, filtre_suivis, trouver_compte
from Services.temps import aujourdhui, dans_plage, en_local, fuseau


def _formater(p: dict) -> dict:
    p["publie_le_local"] = en_local(p["publie_le"])
    p["lien"] = lien_publication(p["code"], p.get("type"))
    return p


def publications(
    username: str,
    du: date | None = None,
    au: date | None = None,
    heure_debut: time | None = None,
    heure_fin: time | None = None,
    ctx: Contexte | None = None,
) -> list[dict]:
    """Publications d'un compte, de la plus récente à la plus ancienne.

    du / au           : jours inclus (heure de Paris). None = pas de limite.
    heure_debut / fin : garde seulement les posts publiés dans cette plage horaire,
                        chaque jour. Ex. 18:00 -> 22:00. Une plage peut passer
                        minuit (22:00 -> 02:00). Fin exclue.
    """
    if (heure_debut is None) != (heure_fin is None):
        raise ValueError("Donne heure_debut ET heure_fin, ou aucune des deux")
    with connexion_db() as db:
        compte = trouver_compte(db, username, ctx)
        rows = db.execute(
            "SELECT * FROM publications WHERE compte_id = %s ORDER BY publie_le DESC", [compte["id"]]
        ).fetchall()

    resultat = []
    for row in rows:
        p = _formater(row)
        local = p["publie_le_local"]
        if du and local.date() < du:
            continue
        if au and local.date() > au:
            continue
        if heure_debut is not None and not dans_plage(local.time(), heure_debut, heure_fin):
            continue
        resultat.append(p)
    return resultat


def publications_entre(username: str, debut: datetime, fin: datetime, ctx: Contexte | None = None) -> list[dict]:
    """Publications entre deux instants précis (ex. hier 18h -> hier 22h).

    Les datetimes sans fuseau sont comprises dans le fuseau du site.
    """
    if debut.tzinfo is None:
        debut = debut.replace(tzinfo=fuseau())
    if fin.tzinfo is None:
        fin = fin.replace(tzinfo=fuseau())
    return [p for p in publications(username, du=debut.date(), au=fin.date(), ctx=ctx)
            if debut <= p["publie_le_local"] < fin]


def publications_par_jour(username: str, jours: int = 30, ctx: Contexte | None = None) -> dict[str, int]:
    """Nombre de publications par jour sur les `jours` derniers jours (jours sans post = 0)."""
    fin = aujourdhui()
    debut = fin - timedelta(days=jours - 1)
    compte = {(debut + timedelta(days=i)).isoformat(): 0 for i in range(jours)}
    for p in publications(username, du=debut, au=fin, ctx=ctx):
        compte[p["publie_le_local"].date().isoformat()] += 1
    return compte


def evolution_publication(code_ou_lien: str, ctx: Contexte | None = None) -> list[dict]:
    """Likes / commentaires / vues d'une publication, jour par jour."""
    code = code_ou_lien.rstrip("/").split("/")[-1]
    filtre, params = filtre_suivis(ctx)
    with connexion_db() as db:
        return db.execute(
            f"""SELECT r.jour, r.likes, r.commentaires, r.vues
                FROM releves_publications r
                JOIN publications p ON p.pk = r.pk
                WHERE p.code = %s
                  AND EXISTS (SELECT 1 FROM suivis s WHERE s.compte_id = p.compte_id AND {filtre})
                ORDER BY r.jour""",
            [code, *params],
        ).fetchall()
