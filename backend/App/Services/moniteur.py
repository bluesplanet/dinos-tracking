"""Moniteur (onglet à côté de Comptes et Vue globale) : ce qui tourne en direct, et le bilan des relevés.

- tournée en cours (avancement, fin prévue) et prochains comptes de la file
- frise des 10 dernières minutes : chaque compte relevé, par relecteur
- relevés réussis / erreurs : par jour du mois, ou par tournée lancée (avec le taux de réussite)
- pourcentages de progression, part de chaque relecteur, origine des erreurs
"""

from datetime import datetime, time, timedelta

from database import connexion_db
from Services import proxys
from Services.temps import aujourdhui, fuseau, maintenant, nom_fuseau

CAUSES = (
    ("Freiné par Instagram", ("PleaseWait", "Feedback", "RateLimit", "429")),
    ("Session perdue", ("LoginRequired", "Challenge", "Session")),
    ("Compte introuvable ou privé", ("UserNotFound", "NotFound", "Private", "privé", "404")),
    ("Proxy / réseau", ("Proxy", "Connection", "Timeout", "SOCKS", "ReadTimeout")),
)


def _cause(erreur: str | None) -> str:
    for nom, mots in CAUSES:
        if erreur and any(m.lower() in erreur.lower() for m in mots):
            return nom
    return "Autre"


def donnees(etat_releve: dict, en_service: dict[int, int | None]) -> dict:
    tz = nom_fuseau()
    # Bilan sur 30 jours glissants (ne repart pas à zéro le 1er du mois)
    debut_30j = datetime.combine(aujourdhui() - timedelta(days=29), time(0), tzinfo=fuseau())
    with connexion_db() as db:
        prochains = db.execute(
            """SELECT c.username FROM file_releves f JOIN comptes_instagram c ON c.id = f.compte_id
               WHERE f.reserve_par IS NULL ORDER BY f.priorite DESC, f.ajoute_le, f.compte_id LIMIT 6"""
        ).fetchall()
        en_cours = db.execute(
            """SELECT f.reserve_par AS relecteur_id, c.username, f.reserve_le FROM file_releves f
               JOIN comptes_instagram c ON c.id = f.compte_id WHERE f.reserve_par IS NOT NULL"""
        ).fetchall()
        relecteurs = db.execute(
            """SELECT r.id, r.username, r.etat, r.actif, r.repos_jusqu, p.nom AS proxy_nom
               FROM relecteurs r LEFT JOIN proxys p ON p.id = r.proxy_id ORDER BY r.id"""
        ).fetchall()
        frise = db.execute(
            """SELECT j.relecteur_id, j.debut, j.fin, j.ok, c.username FROM journal_releves j
               LEFT JOIN comptes_instagram c ON c.id = j.compte_id
               WHERE j.fin > now() - interval '11 minutes' ORDER BY j.fin"""
        ).fetchall()
        debit = db.execute(
            "SELECT count(*) FILTER (WHERE ok) AS n FROM journal_releves WHERE fin > now() - interval '10 minutes'"
        ).fetchone()["n"]
        par_jour = db.execute(
            """SELECT (fin AT TIME ZONE %s)::date AS jour, count(*) FILTER (WHERE ok) AS ok, count(*) FILTER (WHERE NOT ok) AS ko
               FROM journal_releves WHERE fin >= %s GROUP BY 1 ORDER BY 1""",
            [tz, debut_30j],
        ).fetchall()
        par_tournee = db.execute(
            """SELECT h.id, h.debut, h.fin, h.lance_par, h.lance_par_id, h.automatique, h.total,
                      (SELECT count(*) FROM journal_releves j WHERE j.tournee_id = h.id AND j.ok) AS ok,
                      (SELECT count(*) FROM journal_releves j WHERE j.tournee_id = h.id AND NOT j.ok) AS ko
               FROM historique_releves h ORDER BY h.debut DESC LIMIT 20"""
        ).fetchall()
        par_relecteur = db.execute(
            """SELECT r.id, r.username, count(*) FILTER (WHERE j.ok) AS ok, count(*) FILTER (WHERE NOT j.ok) AS ko
               FROM journal_releves j JOIN relecteurs r ON r.id = j.relecteur_id
               WHERE j.fin >= %s GROUP BY r.id, r.username ORDER BY count(*) DESC""",
            [debut_30j],
        ).fetchall()
        erreurs = db.execute("SELECT erreur FROM journal_releves WHERE NOT ok AND fin >= %s", [debut_30j]).fetchall()
        a_jour = db.execute(
            """SELECT count(DISTINCT c.id) FILTER (WHERE c.dernier_releve > now() - interval '24 hours') AS a_jour,
                      count(DISTINCT c.id) AS total
               FROM comptes_instagram c JOIN suivis s ON s.compte_id = c.id AND s.actif WHERE NOT c.demo"""
        ).fetchone()

    causes: dict[str, int] = {}
    for e in erreurs:
        c = _cause(e["erreur"])
        causes[c] = causes.get(c, 0) + 1
    ok_mois = sum(j["ok"] for j in par_jour)
    ko_mois = sum(j["ko"] for j in par_jour)
    jour = aujourdhui()
    import calendar

    jours_du_mois = calendar.monthrange(jour.year, jour.month)[1]
    return {
        "maintenant": maintenant(),
        "tournee": etat_releve,
        "prochains": [p["username"] for p in prochains],
        "relecteurs": [
            {**r, "en_service": r["id"] in en_service,
             "en_cours": next((e["username"] for e in en_cours if e["relecteur_id"] == r["id"]), None)}
            for r in relecteurs if r["actif"]
        ],
        "frise": frise,
        "debit_minute": round(debit / 10, 1),
        "proxys": [{"nom": p["nom"], "etat": p["etat"], "ip": p["ip"], "pays": p["pays"], "comptes": len(p["comptes"])}
                   for p in proxys.lister()],
        "mois": {
            "jours": jours_du_mois,
            "aujourdhui": jour.day,
        },
        "trente": {
            "par_jour": [{"date": j["jour"].isoformat(), "ok": j["ok"], "ko": j["ko"]} for j in par_jour],
            "ok": ok_mois,
            "ko": ko_mois,
        },
        "par_tournee": list(reversed(par_tournee)),
        "par_relecteur": par_relecteur,
        "causes": sorted(({"cause": k, "n": v} for k, v in causes.items()), key=lambda x: -x["n"]),
        "a_jour": a_jour,
    }
