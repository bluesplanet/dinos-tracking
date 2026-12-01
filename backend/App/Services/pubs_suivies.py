"""Pubs suivies : une publication relevée seule, à 1 h, 3 h et 24 h après sa sortie, puis toutes les N heures
si elle « décolle » (seuil de vues en X heures), pendant 48 h au plus.

- Le VA (ou son TL / un admin) lance le suivi depuis la fiche du compte, ou en collant le lien de la pub.
- Relevé d'UNE pub = 1 requête Instagram (au lieu de 3 à 5 pour un compte entier) : peu de risque pour les relecteurs.
- Les relevés passent par les mêmes relecteurs que la collecte (Api/releves.py) : mêmes pauses, mêmes limites par
  proxy, même pause du Moniteur, mêmes heures calmes, même plafond de relevés par jour et par relecteur.
- Doublons : une seule pub suivie à la fois pour une même publication (index unique en base).
- Places : par VA et par serveur (réglage « pubs_suivies », page Contrôle).
- Discord : « décolle » (suivi continue), bilan à la fin (@everyone si coché), arrêt à la main (Services/discord.py).
"""

import re
import threading
import time
from datetime import timedelta

from database import connexion_db
from Services import evenements, journal, reglages
from Services.suivi import Contexte, filtre_suivis
from Services.temps import maintenant

POINTS = (60, 180, 1440)  # minutes après la publication : les points « après 1 h, 3 h, 24 h »
CODE_LIEN = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,40})")
ERREURS_MAX = 3


def reglage() -> dict:
    return {**reglages.DEFAUTS["pubs_suivies"], **(reglages.lire("pubs_suivies") or {})}


def code_du_lien(texte: str) -> str | None:
    """Le code d'une publication dans un lien Instagram (ou le code tel quel)."""
    texte = (texte or "").strip()
    m = CODE_LIEN.search(texte)
    if m:
        return m.group(1)
    return texte if re.fullmatch(r"[A-Za-z0-9_-]{5,40}", texte) else None


# --- Lancer / arrêter --------------------------------------------------------------------------
def _peut_suivre(db, moi: dict, compte_id: int, ctx: Contexte) -> int:
    """Le serveur sur lequel cette personne peut suivre une pub de ce compte (sinon PermissionError).
    VA : seulement ses comptes ; TL : ceux de son équipe ; admin / développeur : tous ceux du serveur."""
    filtre, params = filtre_suivis(ctx, alias="s")
    lignes = db.execute(
        f"""SELECT s.serveur_id, s.proprietaire_id FROM suivis s
            WHERE s.compte_id = %s AND s.actif AND {filtre} ORDER BY s.serveur_id""",
        [compte_id, *params],
    ).fetchall()
    if not lignes:
        raise PermissionError(REFUS_COMPTE)  # même message partout : ne dit pas si le compte est suivi ailleurs
    from Api import serveurs

    for l in lignes:
        role = serveurs.role_sur(moi, l["serveur_id"])
        if role == "admin" or moi["developpeur"]:
            return l["serveur_id"]
        if l["proprietaire_id"] == moi["id"]:
            return l["serveur_id"]
        if role == "tl" and l["proprietaire_id"]:
            groupe = serveurs.groupe_sur(moi, l["serveur_id"])
            r = db.execute("SELECT groupe_id FROM membres WHERE serveur_id = %s AND utilisateur_id = %s",
                           [l["serveur_id"], l["proprietaire_id"]]).fetchone()
            if groupe and r and r["groupe_id"] == groupe:
                return l["serveur_id"]
    raise PermissionError(REFUS_COMPTE)


# Lectures Instagram demandées par lien (pub pas encore relevée) : limitées par personne,
# pour qu'un seul membre ne puisse pas épuiser les comptes relecteurs partagés.
LECTURES_LIEN_HEURE = 20
_lectures: dict[int, list[float]] = {}
_verrou_lectures = threading.Lock()
REFUS_COMPTE = "Tu ne peux suivre que les pubs de tes comptes suivis"


def _compter_lecture(utilisateur_id: int) -> None:
    instant = time.monotonic()
    with _verrou_lectures:
        liste = [t for t in _lectures.get(utilisateur_id, []) if t > instant - 3600]
        if len(liste) >= LECTURES_LIEN_HEURE:
            raise ValueError(f"Trop de liens lus cette heure ({LECTURES_LIEN_HEURE} au plus) : réessaie plus tard")
        liste.append(instant)
        _lectures[utilisateur_id] = liste


def ajouter(moi: dict, ctx: Contexte, pk: str | None = None, lien: str | None = None, client_libre=None) -> dict:
    """Lance le suivi d'une pub (déjà relevée : pk ; pas encore : lien). Refus clairs : doublon, places, trop ancienne."""
    r = reglage()
    lue = None  # pub lue sur Instagram (lien d'une pub pas encore relevée), AVANT d'ouvrir la transaction
    if lien and not pk:
        code = code_du_lien(lien)
        if not code:
            raise ValueError("Lien Instagram non reconnu (il faut un lien de publication : /p/... ou /reel/...)")
        with connexion_db() as db:
            connue = db.execute("SELECT 1 FROM publications WHERE code = %s", [code]).fetchone()
        if connue is None:
            if client_libre is None:
                raise ValueError("Pub pas encore relevée")
            _compter_lecture(moi["id"])
            from Services import collecte

            with client_libre(attente=20) as cl:
                lue = collecte.lire_publication(cl, code)
    with connexion_db() as db:
        pub = None
        if pk:
            pub = db.execute("SELECT pk, code, compte_id, publie_le, type FROM publications WHERE pk = %s", [str(pk)]).fetchone()
        elif lien:
            pub = db.execute("SELECT pk, code, compte_id, publie_le, type FROM publications WHERE code = %s", [code]).fetchone()
            if pub is None and lue is not None:
                pub = _enregistrer_lue(db, moi, ctx, lue)
        if pub is None:  # inconnue ou à un autre serveur : même message (ne dit rien des autres serveurs)
            raise PermissionError(REFUS_COMPTE)
        if db.execute("SELECT demo FROM comptes_instagram WHERE id = %s", [pub["compte_id"]]).fetchone()["demo"]:
            raise ValueError("Compte de démonstration : pas de suivi (rien n'est relevé sur Instagram)")
        serveur_id = _peut_suivre(db, moi, pub["compte_id"], ctx)

        deja = db.execute(
            """SELECT p.id, coalesce(u.nom, u.username) AS par FROM pubs_suivies p LEFT JOIN utilisateurs u ON u.id = p.par_id
               WHERE p.pk = %s AND p.etat = 'actif'""", [pub["pk"]]).fetchone()
        if deja:
            raise ValueError(f"Cette pub est déjà suivie{' par ' + deja['par'] if deja['par'] else ''}")
        age = maintenant() - pub["publie_le"]
        if age > timedelta(hours=r["age_max_heures"]):
            raise ValueError(f"Pub publiée il y a plus de {r['age_max_heures']} h : trop tard pour la suivre "
                             "(elle reste relevée avec son compte)")
        a_moi = db.execute("SELECT count(*) AS n FROM pubs_suivies WHERE etat = 'actif' AND par_id = %s",
                           [moi["id"]]).fetchone()["n"]
        if a_moi >= r["places_va"]:
            raise ValueError(f"Tes {r['places_va']} places sont prises : arrête le suivi d'une autre pub d'abord")
        sur_serveur = db.execute("SELECT count(*) AS n FROM pubs_suivies WHERE etat = 'actif' AND serveur_id = %s",
                                 [serveur_id]).fetchone()["n"]
        if sur_serveur >= r["places_serveur"]:
            raise ValueError(f"Les {r['places_serveur']} places du serveur sont prises : réessaie plus tard")
        try:
            ps = db.execute(
                """INSERT INTO pubs_suivies (pk, code, compte_id, serveur_id, par_id, publie_le, fin_prevue, prochain, prochain_type)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, now(), 'depart') RETURNING id""",
                [pub["pk"], pub["code"], pub["compte_id"], serveur_id, moi["id"], pub["publie_le"],
                 pub["publie_le"] + timedelta(hours=r["duree_heures"])],
            ).fetchone()
        except Exception as e:  # deux clics en même temps : l'index unique refuse le 2e
            if "pubs_suivies_une_active" in str(e):
                raise ValueError("Cette pub est déjà suivie") from None
            raise
    journal.noter("info", "pub_suivie", f"Pub {pub['code']} suivie par {moi['nom'] or moi['username']}")
    evenements.publier("pubs_suivies", "releve")
    return {"id": ps["id"]}


def _enregistrer_lue(db, moi: dict, ctx: Contexte, m) -> dict:
    """Pub lue sur Instagram : on vérifie d'abord que c'est un compte de la personne (sinon le même refus,
    qu'il soit suivi ailleurs ou nulle part), puis seulement on l'enregistre."""
    from Services import collecte

    compte = db.execute("SELECT id FROM comptes_instagram WHERE user_id = %s", [str(m.user.pk)]).fetchone()
    if compte is None:
        raise PermissionError(REFUS_COMPTE)
    try:
        _peut_suivre(db, moi, compte["id"], ctx)
    except PermissionError:
        raise PermissionError(REFUS_COMPTE) from None
    from Services.temps import jour_local

    instant = maintenant()
    collecte._enregistrer_media(db, compte["id"], m, instant, jour_local(instant), None, None, collecte._url_miniature(m))
    return db.execute("SELECT pk, code, compte_id, publie_le, type FROM publications WHERE pk = %s", [str(m.pk)]).fetchone()


def arreter(suivi_id: int, moi: dict, ctx: Contexte) -> dict:
    with connexion_db() as db:
        ps = db.execute("SELECT * FROM pubs_suivies WHERE id = %s", [suivi_id]).fetchone()
        if ps is None or ps["etat"] != "actif":
            raise LookupError("Ce suivi n'est plus en cours")
        serveur = _peut_suivre(db, moi, ps["compte_id"], ctx)
        # Le même compte peut être suivi sur deux serveurs : on n'arrête que le suivi de SON serveur
        if not moi.get("developpeur") and ps["par_id"] != moi["id"] and serveur != ps["serveur_id"]:
            raise PermissionError("Cette pub est suivie sur un autre serveur")
        db.execute("""UPDATE pubs_suivies SET etat = 'arrete', arrete_par = %s, fini_le = now(), prochain = NULL
                      WHERE id = %s AND etat = 'actif'""", [moi["nom"] or moi["username"], suivi_id])
    _annoncer(suivi_id, "arret")
    evenements.publier("pubs_suivies", "releve")
    return {"ok": True}


# --- Relevés (appelé par les relecteurs, Api/releves.py) ---------------------------------------
def dues() -> bool:
    with connexion_db() as db:
        return db.execute("""SELECT 1 FROM pubs_suivies p JOIN comptes_instagram c ON c.id = p.compte_id AND NOT c.demo
                             WHERE p.etat = 'actif' AND p.prochain <= now() AND p.reserve_par IS NULL LIMIT 1""").fetchone() is not None


def prendre(rid: int) -> dict | None:
    """Réserve la pub suivie la plus en retard pour ce relecteur."""
    with connexion_db() as db:
        return db.execute(
            """UPDATE pubs_suivies p SET reserve_par = %s
               FROM comptes_instagram c
               WHERE p.id = (SELECT ps.id FROM pubs_suivies ps JOIN comptes_instagram cd ON cd.id = ps.compte_id AND NOT cd.demo
                             WHERE ps.etat = 'actif' AND ps.prochain <= now() AND ps.reserve_par IS NULL
                             ORDER BY ps.prochain FOR UPDATE OF ps SKIP LOCKED LIMIT 1)
                 AND c.id = p.compte_id
               RETURNING p.*, c.username""",
            [rid],
        ).fetchone()


def liberer_orphelines(vivants: list[int]) -> None:
    """Pubs réservées par un relecteur qui ne travaille plus : rendues."""
    with connexion_db() as db:
        db.execute("UPDATE pubs_suivies SET reserve_par = NULL WHERE reserve_par IS NOT NULL AND NOT (reserve_par = ANY(%s))",
                   [vivants])


def rendre(ps: dict) -> None:
    """Pas relevée (relecteur freiné, session perdue...) : elle reste due, un autre relecteur la prendra."""
    with connexion_db() as db:
        db.execute("UPDATE pubs_suivies SET reserve_par = NULL WHERE id = %s", [ps["id"]])


def apres_releve(ps: dict, resultat: dict | None, erreur: str | None = None, introuvable: bool = False) -> None:
    """Prochain relevé de la pub, « décolle » et fin du suivi."""
    r = reglage()
    ici = maintenant()
    annonces = []
    with connexion_db() as db:
        # Arrêtée à la main pendant le relevé : on la laisse « arrêtée » (pas de « terminée » ni 2e message)
        etat = db.execute("SELECT etat FROM pubs_suivies WHERE id = %s FOR UPDATE", [ps["id"]]).fetchone()
        if etat is None or etat["etat"] != "actif":
            db.execute("UPDATE pubs_suivies SET reserve_par = NULL WHERE id = %s", [ps["id"]])
            return
        if resultat is None:
            erreurs = ps["erreurs"] + 1
            if introuvable or erreurs >= ERREURS_MAX:
                db.execute("""UPDATE pubs_suivies SET etat = 'termine', fini_le = now(), prochain = NULL, reserve_par = NULL,
                              erreurs = %s, arrete_par = %s WHERE id = %s""",
                           [erreurs, "pub supprimée ou privée" if introuvable else "relevés ratés", ps["id"]])
                annonces.append("bilan")
            else:
                db.execute("""UPDATE pubs_suivies SET erreurs = %s, reserve_par = NULL, prochain = now() + interval '10 minutes'
                              WHERE id = %s""", [erreurs, ps["id"]])
            journal.noter("avertissement", "pub_suivie", f"Pub {ps['code']} : relevé raté ({erreur})")
        else:
            age = resultat["age_minutes"]
            decolle_le = ps["decolle_le"]
            if (decolle_le is None and resultat["vues"] is not None and resultat["vues"] >= r["seuil_vues"]
                    and age <= r["seuil_heures"] * 60):
                decolle_le = ici
                annonces.append("decolle")
            relances = ps["relances_faites"] + (1 if ps["prochain_type"] == "relance" else 0)
            candidats = []
            point = next((t for t in POINTS if t > age + 5), None)
            if point is not None:
                candidats.append((ps["publie_le"] + timedelta(minutes=point), "point"))
            if decolle_le is not None and relances < r["relances_max"]:
                candidats.append((ici + timedelta(hours=r["relance_heures"]), "relance"))
            candidats = [c for c in candidats if c[0] <= ps["fin_prevue"]]
            if candidats:
                prochain, sorte = min(candidats)
                db.execute(
                    """UPDATE pubs_suivies SET prochain = %s, prochain_type = %s, reserve_par = NULL, erreurs = 0,
                           decolle_le = %s, relances_faites = %s WHERE id = %s""",
                    [prochain, sorte, decolle_le, relances, ps["id"]])
            else:
                db.execute(
                    """UPDATE pubs_suivies SET etat = 'termine', fini_le = now(), prochain = NULL, reserve_par = NULL,
                           decolle_le = %s, relances_faites = %s WHERE id = %s""",
                    [decolle_le, relances, ps["id"]])
                annonces.append("bilan")
    for sorte in annonces:
        _annoncer(ps["id"], sorte)
    evenements.publier("pubs_suivies")


def terminer_expirees() -> None:
    """Suivis arrivés au bout de leur durée sans relevé prévu (site arrêté entre-temps...) : terminés, avec bilan."""
    with connexion_db() as db:
        ids = [x["id"] for x in db.execute(
            """UPDATE pubs_suivies SET etat = 'termine', fini_le = now(), prochain = NULL, reserve_par = NULL
               WHERE etat = 'actif' AND fin_prevue < now() - interval '30 minutes' AND reserve_par IS NULL RETURNING id"""
        ).fetchall()]
    for i in ids:
        _annoncer(i, "bilan")


def _annoncer(suivi_id: int, sorte: str) -> None:
    try:
        from Services import discord

        discord.annoncer_pub_suivie(suivi_id, sorte)
    except Exception as e:  # Discord ne doit jamais bloquer le suivi
        journal.erreur("discord", f"Pub suivie {suivi_id} : message {sorte}", e)


# --- Lecture (pages) ---------------------------------------------------------------------------
def mesures(db, pk: str, publie_le) -> dict:
    """Vues après 1 h, 3 h, 24 h (mesurées si un relevé est à moins de 20 min du point, sinon estimées entre deux relevés)."""
    from Services.analyse import _interpoler

    pts = [(x["age_minutes"], x["vues"]) for x in db.execute(
        "SELECT age_minutes, vues FROM instantanes_publications WHERE pk = %s AND vues IS NOT NULL ORDER BY age_minutes",
        [pk]).fetchall()]
    res = {}
    for t in POINTS:
        proche = min((abs(a - t) for a, _ in pts), default=None)
        v = _interpoler(pts, t) if pts else None
        res[str(t)] = {"vues": round(v) if v is not None else None, "mesure": proche is not None and proche <= 20}
    return res


def lister(moi: dict, ctx: Contexte, compte_id: int | None = None) -> dict:
    """Les pubs suivies visibles (en cours + terminées depuis 24 h), avec leurs points et les places."""
    r = reglage()
    filtre, params = filtre_suivis(ctx, alias="s")
    with connexion_db() as db:
        lignes = db.execute(
            f"""SELECT p.id, p.pk, p.code, p.etat, p.publie_le, p.debut, p.fin_prevue, p.fini_le, p.prochain, p.prochain_type,
                       p.decolle_le, p.relances_faites, p.arrete_par, p.serveur_id, p.par_id,
                       coalesce(u.nom, u.username) AS par_nom, c.username, pub.type, pub.legende, pub.vues, pub.likes,
                       pub.miniature
                FROM pubs_suivies p
                JOIN comptes_instagram c ON c.id = p.compte_id
                LEFT JOIN publications pub ON pub.pk = p.pk
                LEFT JOIN utilisateurs u ON u.id = p.par_id
                WHERE (p.etat = 'actif' OR p.fini_le > now() - interval '24 hours')
                  AND (%s::int IS NULL OR p.compte_id = %s)
                  AND EXISTS (SELECT 1 FROM suivis s WHERE s.compte_id = p.compte_id AND s.serveur_id = p.serveur_id AND {filtre})
                ORDER BY (p.etat = 'actif') DESC, p.debut DESC LIMIT 100""",
            [compte_id, compte_id, *params],
        ).fetchall()
        for l in lignes:
            l["points"] = mesures(db, l["pk"], l["publie_le"])
        a_moi = db.execute("SELECT count(*) AS n FROM pubs_suivies WHERE etat = 'actif' AND par_id = %s",
                           [moi["id"]]).fetchone()["n"]
    from Services.liens import lien_publication

    for l in lignes:
        l["lien"] = lien_publication(l["code"], l["type"])
        l["legende"] = (l["legende"] or "")[:80]
    return {"pubs": lignes, "places": {"utilisees": a_moi, "total": r["places_va"]}, "reglage": r}


def planning() -> list[dict]:
    """Moniteur > File : les relevés de pubs prévus (sans le nom des comptes : masqué selon les droits par l'appelant)."""
    with connexion_db() as db:
        return db.execute(
            """SELECT p.id, p.prochain, p.prochain_type, c.username, p.reserve_par IS NOT NULL AS en_cours
               FROM pubs_suivies p JOIN comptes_instagram c ON c.id = p.compte_id
               WHERE p.etat = 'actif' AND p.prochain IS NOT NULL ORDER BY p.prochain LIMIT 200"""
        ).fetchall()
