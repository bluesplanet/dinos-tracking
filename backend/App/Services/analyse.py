"""Onglet Performances (admins et développeurs) : Top et Analyse, calculés depuis la base.

Top : VA, équipes, comptes et serveurs, avec la période d'avant pour comparer.
  - vues gagnées    : vues prises pendant la période (relevé de fin - relevé d'avant la période)
  - abonnés gagnés  : abonnés en fin de période - abonnés au début
  - croissance      : abonnés gagnés / abonnés au début
  - engagement      : (likes + commentaires) par publication / abonnés

Analyse : chaque carte compare un compte à lui-même (un petit et un gros compte comptent pareil).
Les relevés faits plusieurs fois par jour (instantanes_*) donnent les premières heures et
ce qui se passe heure par heure.
"""

from collections import defaultdict
import threading
import time
from datetime import timedelta
from statistics import median

from database import connexion_db
from Services.liens import lien_publication
from Services.suivi import Contexte, filtre_suivis
from Services.temps import aujourdhui, en_local, fuseau, maintenant, nom_fuseau

PALIERS_ECART = [("0-2 j", 2), ("3-4 j", 4), ("5-7 j", 7), ("8-14 j", 14), ("15 j +", 10**6)]
HEURES_DEBUT = [1, 3, 6, 12, 24, 48]  # premières heures d'une publication


def _visibles(db, ctx: Contexte | None) -> list[dict]:
    filtre, params = filtre_suivis(ctx, alias="s")
    return db.execute(
        f"""SELECT s.compte_id, s.serveur_id, sv.nom AS serveur_nom, s.proprietaire_id,
                   coalesce(u.nom, u.username) AS proprietaire_nom, m.groupe_id, g.nom AS groupe_nom, c.username
            FROM suivis s JOIN serveurs sv ON sv.id = s.serveur_id
            JOIN comptes_instagram c ON c.id = s.compte_id
            LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
            LEFT JOIN membres m ON m.utilisateur_id = s.proprietaire_id AND m.serveur_id = s.serveur_id
            LEFT JOIN groupes g ON g.id = m.groupe_id
            WHERE s.actif AND {filtre}""",
        params,
    ).fetchall()


def _chiffres(db, ids: list[int], debut, fin) -> dict[int, dict]:
    """Par compte : vues gagnées, abonnés au début et à la fin, likes / commentaires / posts publiés."""
    tz = nom_fuseau()
    res: dict[int, dict] = {i: {"vues": 0, "abonnes_debut": None, "abonnes_fin": None, "interactions": 0, "posts": 0} for i in ids}
    if not ids:
        return res
    for r in db.execute(
        """WITH p AS (SELECT pk, compte_id, (publie_le AT TIME ZONE %(tz)s)::date AS jour_pub FROM publications
                       WHERE compte_id = ANY(%(ids)s))
           SELECT p.compte_id, sum(greatest(0, coalesce(f.vues, 0) - CASE WHEN p.jour_pub >= %(debut)s THEN 0
                                   ELSE coalesce(a.vues, pr.vues, pj.vues, f.vues, 0) END))::bigint AS vues
           FROM p
           -- Dernier relevé jusqu'à la fin de la période (index (pk, jour) : une seule ligne lue)
           JOIN LATERAL (SELECT r.vues FROM releves_publications r WHERE r.pk = p.pk AND r.jour <= %(fin)s
                         ORDER BY r.jour DESC LIMIT 1) f ON TRUE
           -- Relevé d'avant la période (seulement pour les publications plus anciennes que la période)
           LEFT JOIN LATERAL (SELECT r.vues FROM releves_publications r
                              WHERE p.jour_pub < %(debut)s AND r.pk = p.pk AND r.jour < %(debut)s
                              ORDER BY r.jour DESC LIMIT 1) a ON TRUE
           -- Pas de relevé avant la période : le 1er relevé de la période (chaque relevé, puis un par jour)
           LEFT JOIN LATERAL (SELECT i.vues FROM instantanes_publications i
                              WHERE p.jour_pub < %(debut)s AND a.vues IS NULL AND i.pk = p.pk
                                AND i.releve_le >= (%(debut)s::date::timestamp AT TIME ZONE %(tz)s) AND i.vues IS NOT NULL
                              ORDER BY i.releve_le LIMIT 1) pr ON TRUE
           LEFT JOIN LATERAL (SELECT r.vues FROM releves_publications r
                              WHERE p.jour_pub < %(debut)s AND a.vues IS NULL AND pr.vues IS NULL
                                AND r.pk = p.pk AND r.jour >= %(debut)s
                              ORDER BY r.jour LIMIT 1) pj ON TRUE
           GROUP BY p.compte_id""",
        {"tz": tz, "ids": ids, "fin": fin, "debut": debut},
    ).fetchall():
        res[r["compte_id"]]["vues"] = r["vues"] or 0
    for r in db.execute(
        """SELECT c AS compte_id,
                  (SELECT abonnes FROM releves_comptes WHERE compte_id = c AND jour <= %s ORDER BY jour DESC LIMIT 1) AS fin,
                  coalesce((SELECT abonnes FROM releves_comptes WHERE compte_id = c AND jour < %s ORDER BY jour DESC LIMIT 1),
                           (SELECT abonnes FROM instantanes_comptes WHERE compte_id = c AND abonnes IS NOT NULL
                              AND releve_le >= (%s::date::timestamp AT TIME ZONE %s) ORDER BY releve_le LIMIT 1),
                           (SELECT abonnes FROM releves_comptes WHERE compte_id = c AND jour >= %s ORDER BY jour LIMIT 1)) AS debut
           FROM unnest(%s::int[]) c""",
        [fin, debut, debut, tz, debut, ids],
    ).fetchall():
        res[r["compte_id"]]["abonnes_debut"] = r["debut"]
        res[r["compte_id"]]["abonnes_fin"] = r["fin"]
    for r in db.execute(
        """SELECT compte_id, count(*) AS posts, coalesce(sum(coalesce(likes, 0) + coalesce(commentaires, 0)), 0)::bigint AS inter
           FROM publications WHERE compte_id = ANY(%s) AND (publie_le AT TIME ZONE %s)::date BETWEEN %s AND %s GROUP BY compte_id""",
        [ids, tz, debut, fin],
    ).fetchall():
        res[r["compte_id"]]["posts"] = r["posts"]
        res[r["compte_id"]]["interactions"] = r["inter"]
    return res


def _cumul(comptes: set[int], ch: dict[int, dict]) -> dict:
    vues = sum(ch[c]["vues"] for c in comptes)
    complets = [c for c in comptes if ch[c]["abonnes_debut"] is not None and ch[c]["abonnes_fin"] is not None]
    debut = sum(ch[c]["abonnes_debut"] for c in complets)
    fin_ = sum(ch[c]["abonnes_fin"] for c in complets)
    gagnes = fin_ - debut
    base = sum((ch[c]["abonnes_fin"] or 0) * ch[c]["posts"] for c in comptes)
    inter = sum(ch[c]["interactions"] for c in comptes if ch[c]["abonnes_fin"])
    return {
        "vues": vues,
        "abonnes": gagnes,
        "croissance": round(gagnes / debut * 100, 2) if debut else None,
        "engagement": round(inter / base * 100, 2) if base else None,
    }


_tops: dict[tuple, tuple[float, dict]] = {}
GARDE_TOP = 180


def _cle(ctx: Contexte | None, *autres) -> tuple:
    return (*autres, None if ctx is None else (ctx.utilisateur_id, tuple(sorted(ctx.serveurs)), ctx.developpeur, ctx.seulement_moi))


def _verrou_pour(cle: tuple) -> threading.Lock:
    with _verrous_garde:
        v = _verrous.get(cle)
        if v is None:
            if len(_verrous) > 500:
                _verrous.clear()
            v = _verrous[cle] = threading.Lock()
        return v


_verrous: dict[tuple, threading.Lock] = {}
_verrous_garde = threading.Lock()


def top(ctx: Contexte | None, jours: int = 30, fin=None) -> dict:
    """Le Top (gardé 3 min : la page le redemande pendant les collectes). `fin` : dernier jour compté."""
    cle = _cle(ctx, "top", jours, fin)
    garde = _tops.get(cle)
    if garde and garde[0] > time.monotonic():
        return garde[1]
    with _verrou_pour(cle):  # deux demandes identiques en même temps : un seul calcul
        garde = _tops.get(cle)
        if garde and garde[0] > time.monotonic():
            return garde[1]
        resultat = _calculer_top(ctx, jours, fin)
        instant = time.monotonic()
        for k in [k for k, v in _tops.items() if v[0] < instant]:
            _tops.pop(k, None)
        _tops[cle] = (instant + GARDE_TOP, resultat)
        return resultat


def _calculer_top(ctx: Contexte | None, jours: int = 30, fin=None) -> dict:
    fin = fin or aujourdhui()
    debut = fin - timedelta(days=jours - 1)
    fin_avant, debut_avant = debut - timedelta(days=1), debut - timedelta(days=jours)
    with connexion_db() as db:
        lignes = _visibles(db, ctx)
        ids = sorted({l["compte_id"] for l in lignes})
        maintenant_ = _chiffres(db, ids, debut, fin)
        avant = _chiffres(db, ids, debut_avant, fin_avant)

    groupes: dict[str, dict[tuple, dict]] = {"va": {}, "equipes": {}, "comptes": {}, "serveurs": {}}

    def ajouter(type_, cle, nom, detail, compte):
        g = groupes[type_].setdefault(cle, {"nom": nom, "detail": detail, "comptes": set()})
        g["comptes"].add(compte)

    for l in lignes:
        ajouter("comptes", l["compte_id"], "@" + l["username"], l["proprietaire_nom"], l["compte_id"])
        ajouter("serveurs", l["serveur_id"], l["serveur_nom"] or "Serveur", None, l["compte_id"])
        if l["proprietaire_id"]:
            ajouter("va", l["proprietaire_id"], l["proprietaire_nom"] or "?", None, l["compte_id"])
        if l["groupe_id"]:
            ajouter("equipes", l["groupe_id"], l["groupe_nom"], l["serveur_nom"], l["compte_id"])

    sortie = {}
    for type_, g in groupes.items():
        sortie[type_] = [
            {"id": cle, "nom": v["nom"], "detail": v["detail"], "comptes": len(v["comptes"]),
             "actuel": _cumul(v["comptes"], maintenant_), "avant": _cumul(v["comptes"], avant)}
            for cle, v in g.items()
        ]
    return {"jours": jours, "du": debut, "au": fin, **sortie}


# --- Analyse ------------------------------------------------------------------
def _perf(p: dict) -> float | None:
    """La mesure d'une publication : vues pour les reels et vidéos, likes sinon."""
    return p["vues"] if p["type"] in ("reel", "video") and p["vues"] else p["likes"]


def _sorte(p: dict) -> str:
    return "vues" if p["type"] in ("reel", "video") and p["vues"] else "likes"


def _interpoler(points: list[tuple[int, int]], t: int) -> float | None:
    """Valeur à t minutes, entre deux relevés (points triés par âge)."""
    if not points or t < points[0][0] - 30 or t > points[-1][0]:
        return None
    if t <= points[0][0]:
        return points[0][1]
    for (a, va), (b, vb) in zip(points, points[1:]):
        if a <= t <= b:
            return va + (vb - va) * ((t - a) / (b - a) if b > a else 1)
    return None


# Analyse : calcul lourd (tous les relevés détaillés de la période). Un seul calcul à la fois, résultat gardé 2 min :
# plusieurs onglets ou clics ne multiplient ni la mémoire ni le temps de calcul.
_verrou_analyse = threading.BoundedSemaphore(2)
_analyses: dict[tuple, tuple[float, dict]] = {}
GARDE_ANALYSE = 120


def analyse(ctx: Contexte | None, jours: int = 90) -> dict:
    cle = _cle(ctx, "analyse", jours)
    garde = _analyses.get(cle)
    if garde and garde[0] > time.monotonic():
        return garde[1]
    # Un calcul à la fois par demande identique, et au plus 2 analyses lourdes en même temps pour tout le site
    with _verrou_pour(cle), _verrou_analyse:
        garde = _analyses.get(cle)  # calculée par un autre pendant qu'on attendait
        if garde and garde[0] > time.monotonic():
            return garde[1]
        resultat = _calculer_analyse(ctx, jours)
        instant = time.monotonic()
        for k in [k for k, v in _analyses.items() if v[0] < instant]:
            _analyses.pop(k, None)
        _analyses[cle] = (instant + GARDE_ANALYSE, resultat)
        return resultat


def _calculer_analyse(ctx: Contexte | None, jours: int = 90) -> dict:
    depuis = maintenant() - timedelta(days=jours)
    tz = nom_fuseau()
    with connexion_db() as db:
        lignes = _visibles(db, ctx)
        ids = sorted({l["compte_id"] for l in lignes})
        noms = {l["compte_id"]: l["username"] for l in lignes}
        posts = db.execute(
            """SELECT pk, code, compte_id, type, publie_le, vues, likes, commentaires, longueur_legende,
                      coalesce(cardinality(hashtags), 0) AS nb_hashtags
               FROM publications WHERE compte_id = ANY(%s) AND publie_le >= %s ORDER BY publie_le""",
            [ids, depuis],
        ).fetchall()
        abonnes = db.execute(
            """SELECT compte_id, (array_agg(abonnes ORDER BY jour))[1] AS debut, (array_agg(abonnes ORDER BY jour DESC))[1] AS fin,
                      max(jour) - min(jour) AS duree
               FROM releves_comptes WHERE compte_id = ANY(%s) AND jour >= %s GROUP BY compte_id""",
            [ids, depuis.date()],
        ).fetchall()
        quotidien = db.execute(
            """SELECT r.pk, r.jour - (p.publie_le AT TIME ZONE %s)::date AS age, r.vues
               FROM releves_publications r JOIN publications p ON p.pk = r.pk
               WHERE p.compte_id = ANY(%s) AND p.type IN ('reel', 'video') AND p.publie_le >= %s AND r.vues IS NOT NULL
               ORDER BY r.pk, r.jour""",
            [tz, ids, depuis],
        ).fetchall()
        instants = db.execute(
            """SELECT i.pk, i.releve_le, i.age_minutes, i.vues, i.likes, p.compte_id, p.type
               FROM instantanes_publications i JOIN publications p ON p.pk = i.pk
               WHERE p.compte_id = ANY(%s) AND i.releve_le >= %s ORDER BY i.pk, i.releve_le""",
            [ids, depuis],
        ).fetchall()
        inst_comptes = db.execute(
            """SELECT compte_id, releve_le, abonnes FROM instantanes_comptes
               WHERE compte_id = ANY(%s) AND releve_le >= %s ORDER BY compte_id, releve_le""",
            [ids, depuis],
        ).fetchall()
        par_jour = db.execute(
            """SELECT count(*) AS n, count(DISTINCT (compte_id, (releve_le AT TIME ZONE %s)::date)) AS jours
               FROM instantanes_comptes WHERE compte_id = ANY(%s) AND releve_le >= %s""",
            [tz, ids, maintenant() - timedelta(days=7)],
        ).fetchone()

    # Habitude de chaque compte : médiane de sa mesure
    par_compte: dict[int, list[dict]] = defaultdict(list)
    for p in posts:
        par_compte[p["compte_id"]].append(p)
    # (vues des reels d'un côté, likes des autres publications de l'autre : on ne mélange pas les deux)
    mesures: dict[tuple, list] = defaultdict(list)
    for p in posts:
        if _perf(p) is not None:
            mesures[(p["compte_id"], _sorte(p))].append(_perf(p))
    habitude = {k: median(v) for k, v in mesures.items() if len(v) >= 3}
    for p in posts:
        h = habitude.get((p["compte_id"], _sorte(p)))
        v = _perf(p)
        p["ratio"] = (v / h) if h and v is not None else None

    croissance = {a["compte_id"]: (a["fin"] - a["debut"]) / a["debut"] * 100 / max(1, a["duree"]) * 30
                  for a in abonnes if a["debut"] and a["duree"]}

    return {
        "jours": jours,
        "posts": len(posts),
        "comptes": len(par_compte),
        "releves_par_jour": round(par_jour["n"] / par_jour["jours"], 1) if par_jour["jours"] else None,
        "regularite": _regularite(par_compte, croissance),
        "demarrage": _demarrage(quotidien, {p["pk"]: p["compte_id"] for p in posts}),
        "premieres_heures": _premieres_heures(instants),
        "heures_vues": _heures_vues(instants, inst_comptes),
        "portee": _portee(par_compte, abonnes, noms),
        "formats": _formats(par_compte),
        "hors_norme": _hors_norme(posts, noms),
        "heures": _heures(posts),
        "jours_semaine": _jours_semaine(posts),
        "aujourdhui": _aujourdhui(instants, inst_comptes, noms),
    }


def _regularite(par_compte, croissance) -> dict:
    """Croissance des abonnés (sur 30 jours) selon le plus long écart entre deux publications."""
    paliers: dict[str, list[float]] = {nom: [] for nom, _ in PALIERS_ECART}
    for c, ps in par_compte.items():
        if c not in croissance or len(ps) < 2:
            continue
        dates = [p["publie_le"] for p in ps] + [maintenant()]
        ecart = max((b - a).days for a, b in zip(dates, dates[1:]))
        nom = next(n for n, limite in PALIERS_ECART if ecart <= limite)
        paliers[nom].append(croissance[c])
    barres = [{"palier": n, "croissance": round(median(v), 2) if v else None, "comptes": len(v)} for n, v in paliers.items()]
    return {"barres": barres}


def _demarrage(quotidien, compte_de) -> dict:
    """Part des vues (à J+7) déjà atteinte après 1, 2, ... 7 jours ; et si un reel faible à J+1 le reste."""
    series: dict[str, dict[int, int]] = defaultdict(dict)
    for r in quotidien:
        series[r["pk"]][r["age"]] = r["vues"]
    parts: dict[int, list[float]] = defaultdict(list)
    j1, j7 = {}, {}
    for pk, s in series.items():
        finale = s.get(7) or s.get(6) or s.get(8)
        if not finale:
            continue
        for d in range(1, 8):
            connus = [v for a, v in s.items() if a <= d]
            if connus:
                parts[d].append(min(1, max(connus) / finale))
        if 1 in s or 0 in s:
            j1[pk], j7[pk] = s.get(1) or s.get(0), finale
    # Faible à J+1 = sous la médiane J+1 de son compte
    faibles, restes = 0, 0
    par_c: dict[int, list[str]] = defaultdict(list)
    for pk in j1:
        par_c[compte_de.get(pk)].append(pk)
    for pks in par_c.values():
        if len(pks) < 4:
            continue
        m1 = median(j1[p] for p in pks)
        m7 = median(j7[p] for p in pks)
        for p in pks:
            if j1[p] < m1:
                faibles += 1
                restes += j7[p] < m7
    return {
        "courbe": [{"jour": d, "part": round(median(parts[d]) * 100) if parts[d] else None} for d in range(1, 8)],
        "reels": len({pk for pk, s in series.items() if s.get(7) or s.get(6) or s.get(8)}),
        "faibles_restent": round(restes / faibles * 100) if faibles else None,
    }


def _premieres_heures(instants) -> dict:
    """Relevés faits plusieurs fois par jour : part des vues à 48 h atteinte après 1, 3, 6, 12, 24 h."""
    series: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for i in instants:
        if i["type"] in ("reel", "video") and i["vues"] is not None:
            series[i["pk"]].append((i["age_minutes"], i["vues"]))
    parts: dict[int, list[float]] = defaultdict(list)
    vitesses: list[float] = []
    reels = 0
    for pts in series.values():
        pts.sort()
        finale = _interpoler(pts, 48 * 60)
        if not finale:
            continue
        reels += 1
        for h in HEURES_DEBUT:
            v = _interpoler(pts, h * 60)
            if v is not None:
                parts[h].append(min(1, v / finale))
        v1 = _interpoler(pts, 60)
        if v1:
            vitesses.append(v1)
    return {
        "courbe": [{"heure": h, "part": round(median(parts[h]) * 100) if parts[h] else None} for h in HEURES_DEBUT],
        "reels": reels,
        "vues_premiere_heure": round(median(vitesses)) if vitesses else None,
    }


def _heures_vues(instants, inst_comptes) -> dict:
    """À quelle heure de la journée les vues et les abonnés montent (écarts entre deux relevés, répartis par heure)."""
    tz = fuseau()  # lu une seule fois

    class Repartition:
        """Gains répartis sur une ligne du temps à l'heure près (en heures UTC depuis 1970).
        Chaque écart entre deux relevés coûte 2 ou 3 opérations, quelle que soit sa durée :
        les heures pleines passent par un tableau de différences, cumulé une seule fois à la fin."""

        def __init__(self):
            self.partiel: dict[int, float] = {}  # heure -> gain des morceaux d'heure (début et fin d'écart)
            self.diff: dict[int, float] = {}  # heures pleines : +taux à la 1re, -taux après la dernière

        def ajouter(self, debut, fin, gain):
            a, b = debut.timestamp(), fin.timestamp()
            duree = b - a
            if gain <= 0 or duree <= 0 or duree > 36 * 3600:  # trou trop long : on ne sait pas quand
                return
            par_seconde = gain / duree
            h1, h2 = int(a // 3600), int(b // 3600)
            if h1 == h2:
                self.partiel[h1] = self.partiel.get(h1, 0.0) + gain
                return
            self.partiel[h1] = self.partiel.get(h1, 0.0) + par_seconde * ((h1 + 1) * 3600 - a)
            self.partiel[h2] = self.partiel.get(h2, 0.0) + par_seconde * (b - h2 * 3600)
            if h2 > h1 + 1:  # heures pleines h1+1 .. h2-1
                plein = par_seconde * 3600
                self.diff[h1 + 1] = self.diff.get(h1 + 1, 0.0) + plein
                self.diff[h2] = self.diff.get(h2, 0.0) - plein

        def par_heure_locale(self) -> list[float]:
            from datetime import datetime, timezone

            tab = [0.0] * 24
            heures = set(self.partiel) | set(self.diff)
            if not heures:
                return tab
            courant = 0.0
            for h in range(min(heures), max(heures) + 1):
                courant += self.diff.get(h, 0.0)
                total = courant + self.partiel.get(h, 0.0)
                if total:
                    decalage = int(datetime.fromtimestamp(h * 3600, timezone.utc).astimezone(tz).utcoffset().total_seconds())
                    tab[((h * 3600 + decalage) // 3600) % 24] += total
            return tab

    r_vues, r_abos = Repartition(), Repartition()

    precedent: dict = {}
    for i in instants:
        if i["vues"] is None:
            continue
        p = precedent.get(i["pk"])
        if p:
            r_vues.ajouter(p["releve_le"], i["releve_le"], i["vues"] - p["vues"])
        precedent[i["pk"]] = i
    precedent = {}
    for i in inst_comptes:
        p = precedent.get(i["compte_id"])
        if p and i["abonnes"] is not None and p["abonnes"] is not None:
            r_abos.ajouter(p["releve_le"], i["releve_le"], i["abonnes"] - p["abonnes"])
        precedent[i["compte_id"]] = i
    vues, abos = r_vues.par_heure_locale(), r_abos.par_heure_locale()
    tv, ta = sum(vues), sum(abos)
    return {
        "vues": [round(v / tv * 100, 1) if tv else 0 for v in vues],
        "abonnes": [round(v / ta * 100, 1) if ta else 0 for v in abos],
        "assez": tv > 0,
    }


def _portee(par_compte, abonnes, noms) -> list[dict]:
    """Vues médianes d'un reel / abonnés du compte."""
    ab = {a["compte_id"]: a["fin"] for a in abonnes}
    sortie = []
    for c, ps in par_compte.items():
        v = [p["vues"] for p in ps if p["type"] in ("reel", "video") and p["vues"]]
        if len(v) >= 2 and ab.get(c):
            sortie.append({"username": noms.get(c), "portee": round(median(v) / ab[c] * 100, 1), "reels": len(v)})
    return sorted(sortie, key=lambda x: -x["portee"])[:8]


def _formats(par_compte) -> dict:
    """Likes moyens de chaque format par rapport à la moyenne du compte ; meilleur format de chaque compte."""
    ratios: dict[str, list[float]] = defaultdict(list)
    meilleur: dict[str, int] = defaultdict(int)
    for ps in par_compte.values():
        likes = [p["likes"] for p in ps if p["likes"] is not None]
        if len(likes) < 3 or not sum(likes):
            continue
        moy = sum(likes) / len(likes)
        par_type: dict[str, list[int]] = defaultdict(list)
        for p in ps:
            if p["likes"] is not None:
                par_type["reel" if p["type"] == "video" else p["type"]].append(p["likes"])
        moyennes = {t: sum(v) / len(v) / moy for t, v in par_type.items() if len(v) >= 2}
        for t, r in moyennes.items():
            ratios[t].append(r)
        if len(moyennes) >= 2:
            meilleur[max(moyennes, key=moyennes.get)] += 1
    return {
        "barres": [{"type": t, "ratio": round(median(ratios[t]), 2), "comptes": len(ratios[t])}
                   for t in ("reel", "carrousel", "photo") if ratios.get(t)],
        "meilleur": dict(meilleur),
    }


def _hors_norme(posts, noms) -> dict:
    """Publications à plus de 3 fois l'habitude de leur compte : ce qu'elles ont en commun."""
    hors = [p for p in posts if p["ratio"] and p["ratio"] >= 3]
    autres = [p for p in posts if p["ratio"] is not None and p["ratio"] < 3]
    if not hors:
        return {"n": 0, "total": len(posts)}
    tranches = defaultdict(int)
    for p in hors:
        tranches[en_local(p["publie_le"]).hour // 3] += 1
    t = max(tranches, key=tranches.get)
    return {
        "n": len(hors),
        "total": len(posts),
        "part_reels": round(sum(p["type"] in ("reel", "video") for p in hors) / len(hors) * 100),
        "part_reels_autres": round(sum(p["type"] in ("reel", "video") for p in autres) / len(autres) * 100) if autres else None,
        "tranche": f"{t * 3}-{t * 3 + 3} h",
        "legende": round(median(p["longueur_legende"] or 0 for p in hors)),
        "legende_autres": round(median(p["longueur_legende"] or 0 for p in autres)) if autres else None,
        "hashtags": round(median(p["nb_hashtags"] for p in hors), 1),
        "hashtags_autres": round(median(p["nb_hashtags"] for p in autres), 1) if autres else None,
        "liste": [{"username": noms.get(p["compte_id"]), "type": p["type"], "ratio": round(p["ratio"], 1),
                   "lien": lien_publication(p["code"], p["type"]), "publie_le": p["publie_le"]}
                  for p in sorted(hors, key=lambda p: -p["ratio"])[:12]],
    }


def _moyenne_ratios(groupes: dict[int, list[float]], cles) -> list[dict]:
    return [{"cle": k, "ratio": round(sum(groupes[k]) / len(groupes[k]), 2) if groupes.get(k) else None,
             "posts": len(groupes.get(k, []))} for k in cles]


def _heures(posts) -> list[dict]:
    """Performance par rapport à l'habitude du compte, selon l'heure de publication (tranches de 3 h)."""
    g: dict[int, list[float]] = defaultdict(list)
    for p in posts:
        if p["ratio"] is not None:
            g[en_local(p["publie_le"]).hour // 3 * 3].append(min(p["ratio"], 10))
    return _moyenne_ratios(g, range(0, 24, 3))


def _jours_semaine(posts) -> list[dict]:
    g: dict[int, list[float]] = defaultdict(list)
    for p in posts:
        if p["ratio"] is not None:
            g[en_local(p["publie_le"]).weekday()].append(min(p["ratio"], 10))
    return _moyenne_ratios(g, range(7))


def _aujourdhui(instants, inst_comptes, noms) -> dict:
    """Ce qui s'est passé aujourd'hui, relevé après relevé : vues et abonnés gagnés depuis minuit."""
    debut = en_local(maintenant()).replace(hour=0, minute=0, second=0, microsecond=0)
    gains: dict[int, dict] = defaultdict(lambda: {"vues": 0, "abonnes": 0})
    points: dict = defaultdict(float)
    precedent: dict = {}
    for i in instants:
        p = precedent.get(i["pk"])
        precedent[i["pk"]] = i
        if not p or i["releve_le"] < debut or i["vues"] is None or p["vues"] is None:
            continue
        g = max(0, i["vues"] - p["vues"])
        gains[i["compte_id"]]["vues"] += g
        points[i["releve_le"].replace(minute=i["releve_le"].minute // 15 * 15, second=0, microsecond=0)] += g
    precedent = {}
    nb_releves = 0
    for i in inst_comptes:
        p = precedent.get(i["compte_id"])
        precedent[i["compte_id"]] = i
        if i["releve_le"] >= debut:
            nb_releves += 1
        if p and i["releve_le"] >= debut and i["abonnes"] is not None and p["abonnes"] is not None:
            gains[i["compte_id"]]["abonnes"] += i["abonnes"] - p["abonnes"]
    cumul, total = ([{"heure": debut, "vues": 0}] if points else []), 0.0
    for t in sorted(points):
        total += points[t]
        cumul.append({"heure": t, "vues": round(total)})
    return {
        "releves": nb_releves,
        "vues": round(total),
        "abonnes": sum(g["abonnes"] for g in gains.values()),
        "courbe": cumul,
        "comptes": sorted(({"username": noms.get(c), **g} for c, g in gains.items() if g["vues"] or g["abonnes"]),
                          key=lambda x: -x["vues"])[:6],
    }
