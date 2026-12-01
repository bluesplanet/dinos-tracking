"""Fenêtre « Métriques » d'un compte (icône à côté de son nom) : ce qui aide un VA à agir.

Tout est calculé à partir de ce que le site a déjà relevé ; l'analyse du passé marche dès l'ajout d'un compte
(le 1er relevé lit jusqu'à « Publications au 1er relevé » pubs).

- Habitude = vues d'un reel normal du compte (médiane des reels de 7 à 180 jours : leurs vues ont fini de monter).
- Les pubs de moins de 7 jours sont mises de côté pour les jours / heures / durées... (elles prennent encore des vues).
- Sous MIN_PUBS pubs pour un créneau, pas de chiffre : « pas assez de pubs pour conclure ».
- Instagram ne donne pas les vues des photos (seulement les likes) : les analyses portent sur les reels et vidéos.
- Nuage de points : seulement les reels SUIVIS (Services/pubs_suivies.py), mesurés à 1 h, 3 h, 24 h.
"""

from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median, pstdev

from database import connexion_db
from Services.liens import lien_publication
from Services.suivi import Contexte, trouver_compte
from Services.temps import fuseau, maintenant

MIN_PUBS = 3          # pubs au moins pour donner un chiffre sur un créneau (jour, heure, durée...)
MIN_ANALYSE = 10      # reels « posés » au moins pour l'analyse du passé
TRANCHES = tuple((a, a + 3, f"{a}–{a + 3} h") for a in range(0, 24, 3))  # 8 tranches de 3 h sur toute la journée
JOURS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")
DUREES = ((0, 15, "0–15 s"), (15, 30, "15–30 s"), (30, 60, "30–60 s"), (60, 10**6, "60–180 s"))  # un reel : 3 min au plus


def _ratio(valeurs: list[float], habitude: float | None) -> float | None:
    if len(valeurs) < MIN_PUBS or not habitude:
        return None
    return round(median(valeurs) / habitude, 2)


def _tranche(h: int) -> str:
    return TRANCHES[h // 3][2]


def _variation(nouveau, ancien) -> float | None:
    if nouveau is None or not ancien:
        return None
    return round((nouveau - ancien) / ancien * 100)


def _vues_gagnees(series: dict, baseline: dict, publies: dict, debut, fin) -> int:
    """Vues gagnées entre deux jours (relevés quotidiens des publications ; une pub sortie dans la période part de 0)."""
    total = 0
    for pk, points in series.items():
        avant = [v for j, v in points if j < debut]
        fin_p = [v for j, v in points if j <= fin]
        if not fin_p:
            continue
        depart = avant[-1] if avant else (baseline.get(pk) if publies.get(pk) and publies[pk] < debut else 0) or 0
        total += max(0, fin_p[-1] - depart)
    return total


def calculer(username: str, ctx: Contexte, court: bool = False) -> dict:
    """court=True (fiche du compte) : seulement les chiffres du haut (vues 7 j, reel normal, abonnés 7 j, portée)."""
    tz = fuseau()
    ici = maintenant()
    aujourdhui = ici.astimezone(tz).date()
    with connexion_db() as db:
        c = trouver_compte(db, username, ctx)
        pubs = db.execute(
            """SELECT pk, code, type, publie_le, vues, likes, commentaires, legende, longueur_legende,
                      coalesce(array_length(hashtags, 1), 0) AS nb_hashtags, duree_video, miniature
               FROM publications WHERE compte_id = %s ORDER BY publie_le""", [c["id"]]).fetchall()
        abonnes = db.execute(
            "SELECT jour, abonnes FROM releves_comptes WHERE compte_id = %s AND jour >= %s ORDER BY jour",
            [c["id"], aujourdhui - timedelta(days=15)]).fetchall()
        pks = [p["pk"] for p in pubs]
        rp = db.execute(
            "SELECT pk, jour, vues FROM releves_publications WHERE pk = ANY(%s) AND jour >= %s AND vues IS NOT NULL ORDER BY pk, jour",
            [pks, aujourdhui - timedelta(days=15)]).fetchall()
        base = db.execute(
            """SELECT DISTINCT ON (pk) pk, vues FROM releves_publications WHERE pk = ANY(%s) AND jour < %s AND vues IS NOT NULL
               ORDER BY pk, jour DESC""", [pks, aujourdhui - timedelta(days=15)]).fetchall()
        jours_story = db.execute(
            """SELECT count(DISTINCT (publie_le AT TIME ZONE %s)::date) AS n FROM stories
               WHERE compte_id = %s AND publie_le > now() - interval '7 days'""", [tz.key, c["id"]]).fetchone()["n"]
        story_auj = db.execute(
            "SELECT 1 FROM stories WHERE compte_id = %s AND (publie_le AT TIME ZONE %s)::date = %s LIMIT 1",
            [c["id"], tz.key, aujourdhui]).fetchone() is not None
        instants = db.execute(
            """SELECT i.pk, i.age_minutes, i.vues FROM instantanes_publications i JOIN publications p ON p.pk = i.pk
               WHERE p.compte_id = %s AND p.type IN ('reel', 'video') AND i.vues IS NOT NULL AND p.publie_le > now() - interval '60 days'
               ORDER BY i.pk, i.age_minutes""", [c["id"]]).fetchall()
        suivies = db.execute(
            """SELECT DISTINCT ON (p.pk) p.pk, p.publie_le, p.etat, pub.code, pub.type, pub.vues
               FROM pubs_suivies p JOIN publications pub ON pub.pk = p.pk
               WHERE p.compte_id = %s AND pub.type IN ('reel', 'video') ORDER BY p.pk, p.debut DESC""", [c["id"]]).fetchall()
        from Services import pubs_suivies

        nuage = []
        for s in suivies:
            loc = s["publie_le"].astimezone(tz)
            nuage.append({"pk": s["pk"], "lien": lien_publication(s["code"], s["type"]), "jour": loc.weekday(),
                          "date": loc.strftime("%d/%m"), "heure": round(loc.hour + loc.minute / 60, 2),
                          "points": pubs_suivies.mesures(db, s["pk"], s["publie_le"]), "en_cours": s["etat"] == "actif"})

    reels = [p for p in pubs if p["type"] in ("reel", "video") and p["vues"] is not None]
    poses = [p for p in reels if timedelta(days=7) <= ici - p["publie_le"] <= timedelta(days=180)]
    habitude = median([p["vues"] for p in poses]) if len(poses) >= MIN_PUBS else (median([p["vues"] for p in reels]) if reels else None)

    # --- Tendance (7 jours / 7 jours d'avant)
    series = defaultdict(list)
    for x in rp:
        series[x["pk"]].append((x["jour"], x["vues"]))
    baseline = {x["pk"]: x["vues"] for x in base}
    publies = {p["pk"]: p["publie_le"].astimezone(tz).date() for p in pubs}
    v7 = _vues_gagnees(series, baseline, publies, aujourdhui - timedelta(days=6), aujourdhui)
    v7a = _vues_gagnees(series, baseline, publies, aujourdhui - timedelta(days=13), aujourdhui - timedelta(days=7))
    ab = {x["jour"]: x["abonnes"] for x in abonnes}

    def abonnes_au(j):
        avant = [v for d, v in sorted(ab.items()) if d <= j]
        return avant[-1] if avant else None

    a_fin, a_7, a_14 = abonnes_au(aujourdhui), abonnes_au(aujourdhui - timedelta(days=7)), abonnes_au(aujourdhui - timedelta(days=14))
    gain7 = a_fin - a_7 if a_fin is not None and a_7 is not None else None
    gain7a = a_7 - a_14 if a_7 is not None and a_14 is not None else None
    dernier_abonnes = a_fin or (abonnes[-1]["abonnes"] if abonnes else None)
    tendance = {"vues_7j": v7, "vues_7j_avant": v7a, "vues_variation": _variation(v7, v7a),
                "abonnes_7j": gain7, "abonnes_7j_avant": gain7a, "abonnes_variation": _variation(gain7, gain7a) if gain7a and gain7a > 0 else None,
                "abonnes_mois": round(gain7 * 30 / 7) if gain7 is not None else None,
                "portee": round(habitude / dernier_abonnes, 2) if habitude and dernier_abonnes else None}
    if court:
        return {"username": c["username"], "habitude": round(habitude) if habitude else None, "tendance": tendance}

    # --- Qualité
    recents30 = [p for p in reels if ici - p["publie_le"] <= timedelta(days=30)]
    avant30 = [p for p in reels if timedelta(days=30) < ici - p["publie_le"] <= timedelta(days=90)]

    def engagement(liste):
        vues = sum(p["vues"] for p in liste)
        return round((sum((p["likes"] or 0) + (p["commentaires"] or 0) for p in liste)) / vues * 100, 2) if vues else None

    def com_1000(liste):
        vues = sum(p["vues"] for p in liste)
        return round(sum(p["commentaires"] or 0 for p in liste) / vues * 1000, 1) if vues else None

    semaine = [p for p in pubs if ici - p["publie_le"] <= timedelta(days=7)]
    reels_semaine = [p for p in semaine if p in reels]
    au_dessus = sum(1 for p in reels_semaine if habitude and p["vues"] >= habitude)
    cv = (pstdev([p["vues"] for p in poses[-30:]]) / median([p["vues"] for p in poses[-30:]])
          if len(poses) >= MIN_ANALYSE and median([p["vues"] for p in poses[-30:]]) else None)
    regularite = None if cv is None else "Régulière" if cv < 0.6 else "Moyenne" if cv < 1.2 else "Irrégulière"

    # --- Meilleures pubs de la semaine (vues pour les reels, likes sinon)
    def carte(p):
        loc = p["publie_le"].astimezone(tz)
        mesure = p["vues"] if p["vues"] is not None else p["likes"]
        return {"pk": p["pk"], "lien": lien_publication(p["code"], p["type"]), "miniature": p["miniature"],
                "vues": p["vues"], "likes": p["likes"], "publie_le": p["publie_le"],
                "jour": JOURS[loc.weekday()], "heure": loc.strftime("%H:%M"), "date": loc.strftime("%d/%m"),
                "fois": round(p["vues"] / habitude, 1) if p["vues"] and habitude else None, "_mesure": mesure or 0}

    def top(liste):
        return sorted((carte(p) for p in liste), key=lambda x: -x["_mesure"])[:4]

    du_jour = [p for p in pubs if p["publie_le"].astimezone(tz).date() == aujourdhui]
    du_mois = [p for p in pubs if (d := p["publie_le"].astimezone(tz).date()).year == aujourdhui.year and d.month == aujourdhui.month]
    top_semaine, top_jour, top_mois = top(semaine), top(du_jour), top(du_mois)

    # --- À faire aujourd'hui
    a_faire = []
    if c.get("stories_le") and not story_auj:
        a_faire.append({"type": "story", "texte": "Pas de story aujourd'hui"})
    dernier_post = max((p["publie_le"] for p in pubs), default=None)
    if dernier_post and ici - dernier_post >= timedelta(days=2):
        a_faire.append({"type": "pub", "texte": f"Pas de pub depuis {(ici - dernier_post).days} j"})
    courbes = defaultdict(list)
    for x in instants:
        courbes[x["pk"]].append((x["age_minutes"], x["vues"]))
    from Services.analyse import _interpoler

    for p in [p for p in reels if ici - p["publie_le"] <= timedelta(hours=48)]:
        age = int((ici - p["publie_le"]).total_seconds() // 60)
        if age < 120:
            continue
        autres = [v for pk, pts in courbes.items() if pk != p["pk"] and (v := _interpoler(pts, age)) is not None]
        if len(autres) >= MIN_PUBS and median(autres):
            part = p["vues"] / median(autres)
            if part < 0.5:
                a_faire.append({"type": "lent", "pk": p["pk"],
                                "texte": f"Démarre lentement : pub du {carte(p)['jour'].lower()} {carte(p)['heure']} "
                                         f"({round(part * 100)} % après {age // 60} h)"})
    if top_semaine and top_semaine[0]["fois"] and top_semaine[0]["fois"] >= 1.5:
        a_faire.append({"type": "refaire", "pk": top_semaine[0]["pk"],
                        "texte": f"À refaire : pub du {top_semaine[0]['jour'].lower()} {top_semaine[0]['heure']} "
                                 f"({str(top_semaine[0]['fois']).replace('.', ',')}×)"})

    # --- Analyse du passé (dès l'ajout du compte)
    analyse = None
    if len(poses) >= MIN_ANALYSE and habitude:
        par_jour, par_tranche, par_duree = defaultdict(list), defaultdict(list), defaultdict(list)
        legende_courte, legende_longue, h_peu, h_plus = [], [], [], []
        for p in poses:
            loc = p["publie_le"].astimezone(tz)
            par_jour[loc.weekday()].append(p["vues"])
            par_tranche[_tranche(loc.hour)].append(p["vues"])
            if p["duree_video"]:
                for a, b, nom in DUREES:
                    if a <= p["duree_video"] < b:
                        par_duree[nom].append(p["vues"])
            if p["longueur_legende"] is not None:
                (legende_courte if p["longueur_legende"] < 80 else legende_longue).append(p["vues"])
            if p["nb_hashtags"] <= 2:
                h_peu.append(p["vues"])
            elif p["nb_hashtags"] <= 5:  # Instagram limite à 5 : les anciennes pubs à plus sont mises de côté
                h_plus.append(p["vues"])
        # Tendance sur 3 mois : vues habituelles par tranches de 2 semaines
        tendance_3m = []
        for k in range(6, -1, -1):
            fin_t, debut_t = ici - timedelta(days=7 + 14 * k), ici - timedelta(days=21 + 14 * k)
            lot = [p["vues"] for p in poses if debut_t < p["publie_le"] <= fin_t]
            tendance_3m.append({"jusqu_au": fin_t.astimezone(tz).strftime("%d/%m"), "vues": round(median(lot)) if len(lot) >= 2 else None})
        valeurs = [t["vues"] for t in tendance_3m if t["vues"] is not None]
        evolution = _variation(valeurs[-1], valeurs[0]) if len(valeurs) >= 2 else None
        # Rythme passé (toutes les pubs des 90 derniers jours)
        dates = sorted(p["publie_le"] for p in pubs if ici - p["publie_le"] <= timedelta(days=90))
        ecarts = [(b - a, b) for a, b in zip(dates, dates[1:])]
        plus_longue = max(ecarts, default=None, key=lambda x: x[0])
        apres_pause = [p["vues"] for p in poses
                       if any(e >= timedelta(days=3) and fin == p["publie_le"] for e, fin in ecarts)]
        # Pubs hors norme et leurs points communs
        hors = [p for p in poses if p["vues"] >= 3 * habitude]
        communs = []
        if len(hors) >= 2:
            jours_h = Counter(p["publie_le"].astimezone(tz).weekday() for p in hors).most_common(2)
            n_j = sum(n for _, n in jours_h)
            if n_j >= len(hors) * 0.6:
                communs.append(f"{n_j}/{len(hors)} le " + " ou ".join(JOURS[j].lower() for j, _ in jours_h))
            tr, n_t = Counter(_tranche(p["publie_le"].astimezone(tz).hour) for p in hors).most_common(1)[0]
            if n_t >= len(hors) * 0.5:
                communs.append(f"{n_t}/{len(hors)} entre {tr}")
            durees = [nom for p in hors if p["duree_video"] for a, b, nom in DUREES if a <= p["duree_video"] < b]
            if durees:
                d, n_d = Counter(durees).most_common(1)[0]
                if n_d >= len(hors) * 0.5:
                    communs.append(d)
            courtes = sum(1 for p in hors if (p["longueur_legende"] or 0) < 80)
            if courtes >= len(hors) * 0.6:
                communs.append("légende courte")
        # Conseils en phrases (**gras** pour l'essentiel) ; seulement quand l'écart est net et appuyé sur assez de pubs
        conseils = []
        x = lambda v: str(round(v, 1)).replace(".", ",")  # noqa: E731
        bons_jours = sorted(((r, j) for j in range(7) if (r := _ratio(par_jour[j], habitude)) and r >= 1.2), reverse=True)[:2]
        bonne_heure = max(((r, nom) for _, _, nom in TRANCHES if (r := _ratio(par_tranche[nom], habitude)) and r >= 1.2), default=None)
        noms_jours = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
        if bons_jours or bonne_heure:
            jours_txt = " et le ".join(f"**{noms_jours[j]}**" for _, j in sorted(bons_jours, key=lambda t: t[1]))
            heure_txt = f"entre **{bonne_heure[1].replace('–', ' h et ').replace(' h h', ' h')}**" if bonne_heure else ""
            conseils.append("Publie plutôt " + ", ".join(filter(None, [f"le {jours_txt}" if jours_txt else "", heure_txt])) + ".")
        rd = max(((r, nom) for _, _, nom in DUREES if (r := _ratio(par_duree[nom], habitude)) and r >= 1.2), default=None)
        if rd:
            conseils.append(f"Vise des reels de **{rd[1].replace('–', ' à ')}** ({x(rd[0])}×).")
        rc, rl = _ratio(legende_courte, habitude), _ratio(legende_longue, habitude)
        if rc and rl and abs(rc - rl) >= 0.15:
            conseils.append(f"Les **légendes {'courtes' if rc > rl else 'longues'}** font plus de vues ici ({x(max(rc, rl))}×).")
        rp_, rh = _ratio(h_peu, habitude), _ratio(h_plus, habitude)
        if rp_ and rh and abs(rp_ - rh) >= 0.15:
            conseils.append(f"Mets **{'3 à 5' if rh > rp_ else '0 à 2'} hashtags** plutôt que {'0 à 2' if rh > rp_ else '3 à 5'} "
                            f"({x(max(rp_, rh))}×).")
        analyse = {
            "pubs_analysees": len(poses),
            "jours": [{"jour": JOURS[j], "ratio": _ratio(par_jour[j], habitude), "n": len(par_jour[j])} for j in range(7)],
            "heures": [{"tranche": nom, "ratio": _ratio(par_tranche[nom], habitude), "n": len(par_tranche[nom])}
                       for _, _, nom in TRANCHES],
            "durees": [{"tranche": nom, "ratio": _ratio(par_duree[nom], habitude), "n": len(par_duree[nom])} for _, _, nom in DUREES],
            "tendance": tendance_3m, "evolution": evolution,
            "rythme": {"par_semaine": round(len(dates) / (90 / 7), 1),
                       "plus_longue_pause_jours": plus_longue[0].days if plus_longue else None,
                       "plus_longue_pause_le": plus_longue[1].astimezone(tz).strftime("%d/%m") if plus_longue else None,
                       "apres_pause": _ratio(apres_pause, habitude)},
            "hors_norme": {"n": len(hors), "communs": communs},
            "conseils": conseils,
        }

    for liste in (top_semaine, top_jour, top_mois):
        for x in liste:
            x.pop("_mesure", None)
    return {
        "username": c["username"],
        "habitude": round(habitude) if habitude else None,
        "tendance": tendance,
        "qualite": {"engagement": engagement(recents30), "engagement_habitude": engagement(avant30),
                    "abonnes_1000_vues": round(gain7 / v7 * 1000, 1) if gain7 is not None and v7 else None,
                    "au_dessus": au_dessus, "reels_semaine": len(reels_semaine), "regularite": regularite,
                    "commentaires_1000": com_1000(recents30), "commentaires_1000_avant": com_1000(avant30)},
        "stories": {"jours_7": jours_story if c.get("stories_le") else None, "en_ligne": c.get("stories_actives"),
                    "derniere": c.get("derniere_story")},
        "meilleures": {"jour": top_jour, "semaine": top_semaine, "mois": top_mois}, "a_faire": a_faire,
        "analyse": analyse, "nuage": nuage,
    }
