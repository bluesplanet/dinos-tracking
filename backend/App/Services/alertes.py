"""Alertes personnalisées (Contrôle) et notifications (cloche).

Une alerte = un type + ses réglages + une couleur + les rôles qui la voient + les comptes visés,
sur UN serveur (ses admins la gèrent) ou sur tous les serveurs (serveur_id NULL : développeurs seulement).
Types :
- sans_pub       : pas de publication depuis X jours                     (état)
- vues_baisse    : perte de vues : vues (médiane) des posts de 3 à 10 jours en baisse de X % vs les 10 à 60 jours (état)
- releve_rate    : le dernier relevé du compte a raté                    (état)
- prive          : le compte est passé en privé                          (état)
- creneau        : pas de publication entre deux heures (certains jours) (vérifié à la fin du créneau)
- nouvelle_pub   : le compte vient de publier                            (événement)
- va_min         : un VA a moins de N comptes suivis sur le serveur       (état, sur une personne)
- sans_story     : pas de story depuis X heures (une story dure 24 h : 24 = aucune en ligne) (état)
- decolle        : une pub (reel, vidéo) fait N vues en moins de X heures ; ses relevés sont relancés (événement)
- texte_requis   : compte ajouté dont le nom / la bio / le lien ne contient pas le texte demandé (événement)

Les alertes « état » rendent aussi le compte « Urgent » dans la liste des comptes.
Les notifications ne restent pas : celle d'un problème résolu (le compte a republié...) disparaît,
une notification lue disparaît de la cloche 1 heure après, et tout est effacé au bout de 3 jours.
L'évaluateur (thread, toutes les 2 minutes) crée les notifications ; chaque personne voit celles
de ses rôles : dev (toutes), admin (comptes de ses serveurs), TL (comptes de son équipe), VA (ses comptes).
"""

import threading
import time
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from database import connexion_db
from Services import evenements
from Services.temps import aujourdhui, fuseau, lire_heure, maintenant, nom_fuseau

TYPES = ("sans_pub", "vues_baisse", "releve_rate", "prive", "creneau", "nouvelle_pub", "va_min", "texte_requis", "decolle", "sans_story")
TYPES_ETAT = ("sans_pub", "vues_baisse", "releve_rate", "prive", "sans_story")
ROLES = ("dev", "admin", "tl", "va")
CHAMPS_TEXTE = {"username": "nom d'utilisateur", "nom": "nom", "biographie": "bio", "lien_externe": "lien"}
COULEURS = ("#E24B4A", "#BA7517", "#639922", "#378ADD", "#7F77DD", "#D4537E", "#888780")

_cache: tuple[float, dict] | None = None


# --- Les alertes ----------------------------------------------------------------------
def lister(serveurs: list[int] | None = None) -> list[dict]:
    """Les alertes (toutes si serveurs=None, sinon celles de ces serveurs + celles de tous les serveurs)."""
    with connexion_db() as db:
        rows = db.execute(
            """SELECT a.*, sv.nom AS serveur_nom,
                      (SELECT count(*) FROM notifications n WHERE n.alerte_id = a.id
                         AND (n.cree_le AT TIME ZONE %s)::date = (now() AT TIME ZONE %s)::date) AS aujourdhui
               FROM alertes a LEFT JOIN serveurs sv ON sv.id = a.serveur_id
               WHERE %s::int[] IS NULL OR a.serveur_id IS NULL OR a.serveur_id = ANY(%s::int[])
               ORDER BY a.ordre, a.id""",
            [nom_fuseau(), nom_fuseau(), serveurs, serveurs],
        ).fetchall()
    return rows


def lire(alerte_id: int) -> dict:
    with connexion_db() as db:
        a = db.execute("SELECT * FROM alertes WHERE id = %s", [alerte_id]).fetchone()
    if a is None:
        raise LookupError("Alerte introuvable")
    return a


def _valider(champs: dict) -> dict:
    if "type" in champs and champs["type"] not in TYPES:
        raise ValueError("Type d'alerte inconnu")
    if "roles" in champs:
        champs["roles"] = [r for r in ROLES if r in champs["roles"]]
        if not champs["roles"]:
            raise ValueError("Choisis au moins un rôle qui voit l'alerte")
    if "params" in champs:
        p = dict(champs["params"] or {})
        for cle in ("debut", "fin"):
            if cle in p:
                p[cle] = lire_heure(p[cle]).strftime("%H:%M")
        for cle in ("jours", "pct"):
            if cle in p and (not isinstance(p[cle], (int, float)) or p[cle] <= 0):
                raise ValueError("Le seuil doit être un nombre positif")
        bornes = {"vues": (100, 100_000_000), "heures": (1, 48), "delai": (5, 720), "intervalle": (5, 720), "relances": (0, 24)}
        for cle, (bas, haut) in bornes.items():
            if cle in p and (not isinstance(p[cle], (int, float)) or not bas <= p[cle] <= haut):
                raise ValueError(f"Réglage « {cle} » : entre {bas} et {haut}")
        if "minimum" in p and (not isinstance(p["minimum"], int) or not 1 <= p["minimum"] <= 1000):
            raise ValueError("Le minimum doit être un nombre entre 1 et 1000")
        if "textes" in p:
            textes = [str(x).strip().lower() for x in p["textes"] if str(x).strip()][:20]
            if not textes or any(len(x) > 60 for x in textes):
                raise ValueError("Mets au moins un texte (60 caractères au plus chacun)")
            p["textes"] = list(dict.fromkeys(textes))
        if "mode" in p and p["mode"] not in ("un", "tous"):
            raise ValueError("Mode inconnu")
        if "champs" in p:
            p["champs"] = [c for c in CHAMPS_TEXTE if c in p["champs"]]
            if not p["champs"]:
                raise ValueError("Choisis où chercher le texte")
        if "jours_semaine" in p:
            p["jours_semaine"] = sorted({int(j) for j in p["jours_semaine"] if 0 <= int(j) <= 6})
        champs["params"] = Jsonb(p)
    if "cible" in champs:
        c = champs["cible"] or {"type": "tous"}
        if c.get("type") not in ("tous", "equipes", "comptes", "va"):
            raise ValueError("Comptes visés inconnus")
        champs["cible"] = Jsonb({"type": c["type"], "ids": [int(i) for i in c.get("ids", [])]})
    return champs


ALERTES_MAX_SERVEUR = 25
CRENEAUX_MAX_SERVEUR = 6  # chaque fin de créneau relève tous les comptes visés avant la tournée normale


def _verifier_limites(db, serveur_id, type_: str | None, sauf_id: int | None = None) -> None:
    """Nombre d'alertes par serveur (à la création ET à la modification du type ou du serveur)."""
    if serveur_id is None:
        return
    n = db.execute(
        """SELECT count(*) AS n, count(*) FILTER (WHERE type = 'creneau') AS c FROM alertes
           WHERE serveur_id = %s AND id <> %s""", [serveur_id, sauf_id or 0]).fetchone()
    if n["n"] >= ALERTES_MAX_SERVEUR:
        raise ValueError(f"{ALERTES_MAX_SERVEUR} alertes au plus par serveur : supprime-en une d'abord")
    if type_ == "creneau" and n["c"] >= CRENEAUX_MAX_SERVEUR:
        raise ValueError(f"{CRENEAUX_MAX_SERVEUR} alertes « créneau » au plus par serveur (chacune relance des relevés)")


def creer(champs: dict) -> dict:
    champs = _valider({"params": {}, "cible": {"type": "tous"}, **champs})
    cols = [c for c in ("nom", "type", "params", "couleur", "roles", "cible", "actif", "serveur_id") if c in champs]
    with connexion_db() as db:
        _verifier_limites(db, champs.get("serveur_id"), champs.get("type"))
        ordre = db.execute("SELECT coalesce(max(ordre), 0) + 1 AS o FROM alertes").fetchone()["o"]
        return db.execute(
            f"INSERT INTO alertes ({', '.join(cols)}, ordre) VALUES ({', '.join(['%s'] * len(cols))}, %s) RETURNING *",
            [champs[c] for c in cols] + [ordre],
        ).fetchone()


def modifier(alerte_id: int, champs: dict) -> dict:
    champs = _valider(champs)
    if {"type", "serveur_id"} & champs.keys():
        with connexion_db() as db:
            avant = db.execute("SELECT type, serveur_id FROM alertes WHERE id = %s", [alerte_id]).fetchone()
            if avant:
                _verifier_limites(db, champs.get("serveur_id", avant["serveur_id"]), champs.get("type", avant["type"]), alerte_id)
    cols = [c for c in ("nom", "type", "params", "couleur", "roles", "cible", "actif", "serveur_id") if c in champs]
    with connexion_db() as db:
        if cols:
            db.execute(f"UPDATE alertes SET {', '.join(f'{c} = %s' for c in cols)} WHERE id = %s",
                       [champs[c] for c in cols] + [alerte_id])
        a = db.execute("SELECT * FROM alertes WHERE id = %s", [alerte_id]).fetchone()
    if a is None:
        raise LookupError("Alerte introuvable")
    _oublier()
    return a


def supprimer(alerte_id: int) -> None:
    with connexion_db() as db:
        if db.execute("DELETE FROM alertes WHERE id = %s", [alerte_id]).rowcount == 0:
            raise LookupError("Alerte introuvable")
        db.execute("DELETE FROM discord_routage WHERE cle = %s", [f"alerte:{alerte_id}"])
    _oublier()


def creer_alertes_de_base() -> None:
    """Au 1er démarrage : les règles « urgent » d'avant deviennent des alertes modifiables.
    Les anciennes alertes « perte d'abonnés » deviennent des alertes « perte de vues »."""
    with connexion_db() as db:
        anciennes = db.execute("SELECT id FROM alertes WHERE type = 'perte_abonnes'").fetchall()
        if anciennes:
            ids = [a["id"] for a in anciennes]
            db.execute("DELETE FROM notifications WHERE alerte_id = ANY(%s)", [ids])
            db.execute(
                """UPDATE alertes SET type = 'vues_baisse', nom = 'Perte de vues', params = '{"pct": 40}'
                   WHERE id = ANY(%s)""",
                [ids],
            )
            # L'ancienne alerte « Vues en baisse » (désactivée) ferait doublon
            db.execute("DELETE FROM alertes WHERE type = 'vues_baisse' AND NOT actif AND nom = 'Vues en baisse'")
        db.execute("UPDATE alertes SET nom = 'Perte de vues' WHERE type = 'vues_baisse' AND nom = 'Vues en baisse'")
        if db.execute("SELECT 1 FROM alertes LIMIT 1").fetchone():
            return
    for a in (
        {"nom": "Pas de pub", "type": "sans_pub", "params": {"jours": 7}, "couleur": "#E24B4A",
         "roles": ["dev", "admin", "tl", "va"]},
        {"nom": "Perte de vues", "type": "vues_baisse", "params": {"pct": 40}, "couleur": "#378ADD",
         "roles": ["dev", "admin", "tl"]},
        {"nom": "Relevé raté", "type": "releve_rate", "params": {}, "couleur": "#BA7517", "roles": ["dev", "admin"]},
        {"nom": "Compte privé", "type": "prive", "params": {}, "couleur": "#888780", "roles": ["dev", "admin"], "actif": False},
    ):
        creer(a)


# --- L'état des comptes (pour les alertes « état ») --------------------------------------
def _oublier() -> None:
    global _cache
    _cache = None
    evenements.publier("controle", "notifications")


def _donnees() -> dict:
    """Pour chaque compte : dernier post, gain 30 j, erreur, privé, baisse des vues ; et ses équipes.
    Gardé 30 secondes."""
    global _cache
    if _cache and _cache[0] > time.monotonic():
        return _cache[1]
    with connexion_db() as db:
        comptes = db.execute(
            """WITH dernier AS (SELECT DISTINCT ON (compte_id) compte_id, abonnes FROM releves_comptes
                                WHERE jour >= %s ORDER BY compte_id, jour DESC),
                    reference AS (SELECT DISTINCT ON (compte_id) compte_id, abonnes FROM releves_comptes
                                  WHERE jour >= %s ORDER BY compte_id, jour ASC),
                    -- Un post fait l'essentiel de ses vues en 1 à 3 jours : on ne compare que des posts « mûrs »
                    -- (3 à 10 jours) aux semaines d'avant (10 à 60 jours), en médiane (un post viral ne fausse rien)
                    vues AS (SELECT compte_id,
                                percentile_cont(0.5) WITHIN GROUP (ORDER BY vues) FILTER (
                                    WHERE publie_le BETWEEN now() - interval '10 days' AND now() - interval '3 days') AS recentes,
                                percentile_cont(0.5) WITHIN GROUP (ORDER BY vues) FILTER (
                                    WHERE publie_le BETWEEN now() - interval '60 days' AND now() - interval '10 days') AS avant,
                                count(vues) FILTER (WHERE publie_le BETWEEN now() - interval '10 days' AND now() - interval '3 days') AS n_recentes,
                                count(vues) FILTER (WHERE publie_le BETWEEN now() - interval '60 days' AND now() - interval '10 days') AS n_avant
                             FROM publications WHERE publie_le > now() - interval '60 days' GROUP BY compte_id),
                    -- Dernier post : lu dans l'index (compte, date), pas toute la table
                    derniers AS (SELECT c.id AS compte_id,
                                        (SELECT max(publie_le) FROM publications p WHERE p.compte_id = c.id) AS dernier_post
                                 FROM comptes_instagram c)
               SELECT c.id, c.username, c.prive, c.derniere_erreur, c.dernier_releve, dp.dernier_post, v.recentes, v.avant,
                      c.stories_le, c.derniere_story, c.stories_actives,
                      v.n_recentes, v.n_avant,
                      CASE WHEN r.abonnes > 0 THEN (d.abonnes - r.abonnes)::float / r.abonnes * 100 END AS gain_pct
               FROM comptes_instagram c
               LEFT JOIN dernier d ON d.compte_id = c.id LEFT JOIN reference r ON r.compte_id = c.id
               LEFT JOIN vues v ON v.compte_id = c.id
               LEFT JOIN derniers dp ON dp.compte_id = c.id""",
            [aujourdhui() - timedelta(days=30), aujourdhui() - timedelta(days=30)],
        ).fetchall()
        serveurs_suivis = db.execute(
            """SELECT DISTINCT s.compte_id, s.serveur_id FROM suivis s
               JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif WHERE s.actif""").fetchall()
        equipes = db.execute(
            """SELECT DISTINCT s.compte_id, m.groupe_id FROM suivis s
               JOIN membres m ON m.utilisateur_id = s.proprietaire_id AND m.serveur_id = s.serveur_id
               WHERE s.actif AND m.groupe_id IS NOT NULL"""
        ).fetchall()
        alertes = db.execute("SELECT * FROM alertes WHERE actif ORDER BY ordre, id").fetchall()
    par_equipe: dict[int, set[int]] = {}
    for e in equipes:
        par_equipe.setdefault(e["compte_id"], set()).add(e["groupe_id"])
    par_serveur: dict[int, set[int]] = {}
    for x in serveurs_suivis:
        par_serveur.setdefault(x["compte_id"], set()).add(x["serveur_id"])
    donnees = {"comptes": {c["id"]: c for c in comptes}, "equipes": par_equipe, "serveurs": par_serveur, "alertes": alertes}
    _cache = (time.monotonic() + 30, donnees)
    return donnees


def _vise(alerte: dict, compte_id: int, d: dict) -> bool:
    """Le compte est-il visé par l'alerte ? (suivi sur son serveur, puis équipes / comptes choisis)
    Un compte en pause partout, ou suivi seulement sur des serveurs désactivés, n'est jamais visé."""
    suivi_sur = d["serveurs"].get(compte_id, set())
    if not suivi_sur:
        return False
    if alerte.get("serveur_id") and alerte["serveur_id"] not in suivi_sur:
        return False
    equipes = d["equipes"]
    cible = alerte["cible"] or {"type": "tous"}
    if cible.get("type") == "comptes":
        return compte_id in cible.get("ids", [])
    if cible.get("type") == "equipes":
        return bool(equipes.get(compte_id, set()) & set(cible.get("ids", [])))
    return True


def _verifier_etat(alerte: dict, c: dict) -> str | None:
    """Le message si le compte est dans l'état de l'alerte, sinon None."""
    p = alerte["params"] or {}
    t = alerte["type"]
    if t == "sans_pub":
        if c["dernier_releve"] is None or c["prive"]:
            return None  # jamais relevé, ou privé (ses posts sont cachés) : on ne sait pas s'il publie
        jours = p.get("jours", 1)
        if c["dernier_post"] is None or c["dernier_post"] < maintenant() - timedelta(days=jours):
            return f"n'a rien publié depuis {jours} jour{'s' if jours > 1 else ''}"
    elif t == "vues_baisse":
        if (not c["prive"] and c["recentes"] is not None and c["avant"] and c["avant"] > 0
                and (c["n_recentes"] or 0) >= 3 and (c["n_avant"] or 0) >= 3):
            baisse = (1 - float(c["recentes"]) / float(c["avant"])) * 100
            if baisse >= p.get("pct", 40):
                return f"perd {baisse:.0f} % de vues (posts de 3 à 10 jours vs les semaines d'avant)"
    elif t == "sans_story":
        if c["prive"] or c["stories_le"] is None:
            return None  # privé, ou stories jamais regardées : on ne sait pas
        heures = p.get("heures", 24)
        if c["derniere_story"] is None or c["derniere_story"] < maintenant() - timedelta(hours=heures):
            if c["derniere_story"] is None:
                return "n'a aucune story en ligne"
            return f"n'a pas mis de story depuis {duree_texte(int((maintenant() - c['derniere_story']).total_seconds() // 60))}"
    elif t == "releve_rate":
        if c["derniere_erreur"]:
            return "n'a pas pu être relevé"
    elif t == "prive":
        if c["prive"]:
            return "est passé en privé"
    return None


def motif_urgent(compte_id: int) -> str | None:
    """Le nom de la 1re alerte « état » active qui touche ce compte (= compte urgent), ou None."""
    d = _donnees()
    c = d["comptes"].get(compte_id)
    if c is None:
        return None
    for a in d["alertes"]:
        if a["type"] in TYPES_ETAT and _vise(a, compte_id, d) and _verifier_etat(a, c):
            return a["nom"]
    return None


# --- Création des notifications --------------------------------------------------------------
def _noter(db, alerte: dict, compte_id: int | None, message: str, cle: str,
           serveur_id: int | None = None, utilisateur_id: int | None = None, pk: str | None = None) -> None:
    db.execute(
        """INSERT INTO notifications (alerte_id, compte_id, message, cle, serveur_id, utilisateur_id, pk)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (cle) DO UPDATE SET message = EXCLUDED.message WHERE notifications.message <> EXCLUDED.message""",
        [alerte["id"], compte_id, message, cle, serveur_id, utilisateur_id, pk],
    )


def _nombre(n: float | int) -> str:
    return f"{round(n):,}".replace(",", " ")


def duree_texte(minutes: int) -> str:
    """45 -> « 45 min », 68 -> « 1 h 08 »"""
    minutes = max(1, int(minutes))
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def _decolle(db, a: dict, d: dict) -> None:
    """Pub qui décolle : N vues atteintes avant X heures (vu sur un relevé fait avant X heures).
    Notification une fois par pub, et relevés du compte relancés (R min après, puis toutes les R min, M fois)."""
    p = a["params"] or {}
    seuil, minutes_max = int(p.get("vues", 10000)), int(float(p.get("heures", 3)) * 60)
    for x in db.execute(
        """SELECT p.pk, p.compte_id, c.username,
                  coalesce(
                    (SELECT min(ip.age_minutes) FROM instantanes_publications ip
                      WHERE ip.pk = p.pk AND ip.vues >= %(v)s AND ip.age_minutes <= %(m)s),
                    CASE WHEN p.maj_le - p.publie_le <= make_interval(mins => %(m)s)
                         THEN (extract(epoch FROM p.maj_le - p.publie_le) / 60)::int END) AS minutes
           FROM publications p JOIN comptes_instagram c ON c.id = p.compte_id
           WHERE p.type IN ('reel', 'video') AND p.vues >= %(v)s
             AND p.publie_le > now() - make_interval(mins => %(m)s) - interval '1 day'""",
        {"v": seuil, "m": minutes_max},
    ).fetchall():
        if x["minutes"] is None or not _vise(a, x["compte_id"], d):
            continue
        _noter(db, a, x["compte_id"], f"@{x['username']} a fait {_nombre(seuil)} vues en {duree_texte(x['minutes'])}",
               f"{a['id']}:decolle:{x['pk']}", pk=x["pk"])
        relances = int(p.get("relances", 0))
        if relances > 0:
            db.execute(
                """INSERT INTO relances_releves (alerte_id, pk, compte_id, vues_depart, minutes_depart, prochain, total, intervalle)
                   SELECT %s, pk, compte_id, vues, %s, now() + make_interval(mins => %s), %s, %s FROM publications WHERE pk = %s
                   ON CONFLICT (alerte_id, pk) DO NOTHING""",
                [a["id"], x["minutes"], int(p.get("delai", 30)), relances, int(p.get("intervalle", 30)), x["pk"]],
            )


def relances_dues() -> list[int]:
    """Les comptes dont un relevé relancé est dû maintenant (chaque relance avance d'un cran)."""
    with connexion_db() as db:
        rows = db.execute(
            """UPDATE relances_releves r SET faites = r.faites + 1,
                   prochain = CASE WHEN r.faites + 1 >= r.total THEN NULL ELSE now() + make_interval(mins => r.intervalle) END
               FROM alertes a
               WHERE a.id = r.alerte_id AND a.actif AND r.prochain IS NOT NULL AND r.prochain <= now()
               RETURNING r.compte_id"""
        ).fetchall()
        # Alerte coupée : ses relances s'arrêtent
        db.execute("""UPDATE relances_releves r SET prochain = NULL FROM alertes a
                      WHERE a.id = r.alerte_id AND NOT a.actif AND r.prochain IS NOT NULL""")
    return sorted({r["compte_id"] for r in rows})


def relances(serveurs: list[int] | None) -> list[dict]:
    """Pubs qui décollent des 2 derniers jours, avec leurs relevés relancés (serveurs=None : toutes)."""
    with connexion_db() as db:
        return db.execute(
            """SELECT r.id, r.pk, r.vues_depart, r.minutes_depart, r.prochain, r.faites, r.total, r.intervalle, r.cree_le,
                      c.username, p.publie_le, p.vues, p.type, p.code, a.nom AS alerte_nom, a.couleur
               FROM relances_releves r
               JOIN alertes a ON a.id = r.alerte_id
               JOIN comptes_instagram c ON c.id = r.compte_id
               JOIN publications p ON p.pk = r.pk
               WHERE r.cree_le > now() - interval '2 days'
                 AND (%(sv)s::int[] IS NULL OR (
                      (a.serveur_id IS NULL OR a.serveur_id = ANY(%(sv)s))
                      AND EXISTS (SELECT 1 FROM suivis s WHERE s.compte_id = r.compte_id AND s.actif AND s.serveur_id = ANY(%(sv)s))))
               ORDER BY (r.prochain IS NULL), r.prochain, r.cree_le DESC
               LIMIT 50""",
            {"sv": serveurs},
        ).fetchall()


def _va_min(db, a: dict, jour: str) -> None:
    """Comptes minimum par VA : chaque VA visé (sur le serveur de l'alerte, ou sur chaque serveur)."""
    minimum = int((a["params"] or {}).get("minimum", 5))
    cible = a["cible"] or {"type": "tous"}
    ids = [int(i) for i in cible.get("ids", [])]
    lignes = db.execute(
        """SELECT m.serveur_id, m.utilisateur_id, coalesce(u.nom, u.username) AS nom, m.groupe_id, m.role,
                  (SELECT count(*) FROM suivis s WHERE s.serveur_id = m.serveur_id AND s.actif
                     AND s.proprietaire_id = m.utilisateur_id) AS n
           FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id JOIN serveurs sv ON sv.id = m.serveur_id
           WHERE m.present AND m.actif AND sv.actif AND (%s::int IS NULL OR m.serveur_id = %s)""",
        [a["serveur_id"], a["serveur_id"]],
    ).fetchall()
    en_etat = []
    for l in lignes:
        t = cible.get("type")
        if t == "va":
            vise = l["utilisateur_id"] in ids
        elif t == "equipes":
            vise = l["groupe_id"] in ids and l["role"] != "admin"
        else:
            vise = l["role"] == "utilisateur"
        if not vise or l["n"] >= minimum:
            continue
        en_etat.append(f"{l['serveur_id']}:{l['utilisateur_id']}")
        _noter(db, a, None, f"{l['nom']} a {l['n']} compte{'s' if l['n'] > 1 else ''} (minimum {minimum})",
               f"{a['id']}:u{l['utilisateur_id']}:s{l['serveur_id']}:{jour}", l["serveur_id"], l["utilisateur_id"])
    # Remonté au-dessus du minimum (ou plus visé) : la notification disparaît
    db.execute(
        """DELETE FROM notifications WHERE alerte_id = %s
           AND NOT (coalesce(serveur_id || ':' || utilisateur_id, '') = ANY(%s))""",
        [a["id"], en_etat],
    )


def texte_manquant(p: dict, compte: dict) -> list[str] | None:
    """Les textes demandés qui manquent (None si le compte est en règle)."""
    textes = p.get("textes") or []
    if not textes:
        return None
    champs = p.get("champs") or ["username"]
    contenu = " ".join(str(compte.get(c) or "") for c in champs).lower()
    manquants = [x for x in textes if x not in contenu]
    if p.get("mode") == "tous":
        return manquants or None
    return manquants if len(manquants) == len(textes) else None


def _texte_requis(db, a: dict, d: dict) -> None:
    """Comptes ajoutés depuis la création de l'alerte (7 jours au plus) : le texte est-il là ?
    On attend le 1er relevé pour avoir la bio et le lien (24 h au plus)."""
    p = a["params"] or {}
    seulement_nom = set(p.get("champs") or ["username"]) <= {"username"}
    for s in db.execute(
        """SELECT s.id, s.serveur_id, s.compte_id, s.proprietaire_id, s.ajoute_le,
                  c.username, c.nom, c.biographie, c.lien_externe, c.dernier_releve
           FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
           JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif
           WHERE s.actif AND s.ajoute_le >= greatest(%s, now() - interval '7 days')
             AND (%s::int IS NULL OR s.serveur_id = %s)""",
        [a["cree_le"], a["serveur_id"], a["serveur_id"]],
    ).fetchall():
        if not _vise(a, s["compte_id"], d):
            continue
        pret = seulement_nom or s["dernier_releve"] is not None or s["ajoute_le"] < maintenant() - timedelta(hours=24)
        if not pret:
            continue
        manquants = texte_manquant(p, s)
        if manquants:
            ou = ", ".join(CHAMPS_TEXTE[c] for c in (p.get("champs") or ["username"]))
            textes = " ni ".join(f"« {x} »" for x in manquants)
            _noter(db, a, s["compte_id"], f"@{s['username']} ajouté sans {textes} ({ou})",
                   f"{a['id']}:ajout:{s['id']}", s["serveur_id"], s["proprietaire_id"])


def _fenetre(alerte: dict, ici: datetime) -> tuple[datetime, datetime] | None:
    """Le dernier créneau terminé (début, fin) : aujourd'hui, ou hier s'il n'est pas encore fini aujourd'hui."""
    p = alerte["params"] or {}
    try:
        debut_h, fin_h = lire_heure(p["debut"]), lire_heure(p["fin"])
    except (KeyError, ValueError):
        return None
    fin = ici.replace(hour=fin_h.hour, minute=fin_h.minute, second=0, microsecond=0)
    if fin > ici:
        fin -= timedelta(days=1)  # le créneau d'hier (ex. fini à 23:30, on vérifie à 00:10) : pas perdu à minuit
    debut = fin.replace(hour=debut_h.hour, minute=debut_h.minute)
    if debut >= fin:
        debut -= timedelta(days=1)  # créneau qui passe minuit
    if debut.weekday() not in p.get("jours_semaine", list(range(7))):
        return None
    return debut, fin


def evaluer() -> int:
    """Crée les notifications dues. Renvoie le nombre de nouvelles notifications."""
    global _cache
    _cache = None  # données fraîches, sans prévenir les pages (elles ne sont prévenues que si quelque chose change)
    d = _donnees()
    ici = maintenant().astimezone(fuseau())
    jour = ici.date().isoformat()
    avant = 0
    with connexion_db() as db:
        avant = db.execute("SELECT count(*) AS n FROM notifications").fetchone()["n"]
        for a in d["alertes"]:
            if a["type"] in TYPES_ETAT:
                en_etat = []
                for cid, c in d["comptes"].items():
                    if _vise(a, cid, d):
                        message = _verifier_etat(a, c)
                        if message:
                            en_etat.append(cid)
                            _noter(db, a, cid, f"@{c['username']} {message}", f"{a['id']}:{cid}:{jour}")
                # Problème résolu (ou compte plus visé) : sa notification disparaît
                db.execute("DELETE FROM notifications WHERE alerte_id = %s AND NOT (compte_id = ANY(%s))", [a["id"], en_etat])
            elif a["type"] == "va_min":
                _va_min(db, a, jour)
            elif a["type"] == "texte_requis":
                _texte_requis(db, a, d)
            elif a["type"] == "decolle":
                _decolle(db, a, d)
            elif a["type"] == "nouvelle_pub":
                # Trouvée par un relevé récent (même si le relevé arrive tard : après les heures calmes, une
                # longue tournée...), publiée il y a moins de 3 jours, et pas au tout 1er relevé du compte
                for p in db.execute(
                    """SELECT p.pk, p.compte_id, c.username FROM publications p JOIN comptes_instagram c ON c.id = p.compte_id
                       WHERE p.premier_vu_le > greatest(now() - interval '12 hours', %s)
                         AND p.publie_le > now() - interval '3 days'
                         AND p.premier_vu_le > (SELECT min(ic.releve_le) FROM instantanes_comptes ic
                                                WHERE ic.compte_id = p.compte_id) + interval '1 minute'""",
                    [a["cree_le"]],
                ).fetchall():
                    if _vise(a, p["compte_id"], d):
                        _noter(db, a, p["compte_id"], f"@{p['username']} vient de publier", f"{a['id']}:pub:{p['pk']}")
            elif a["type"] == "creneau":
                fenetre = _fenetre(a, ici)
                if fenetre is None or ici - fenetre[1] > timedelta(hours=3):
                    continue
                debut, fin = fenetre
                vises = [cid for cid in d["comptes"] if _vise(a, cid, d)]
                # On attend que les comptes visés aient été relevés après la fin du créneau (45 min au plus)
                attente = db.execute(
                    "SELECT count(*) AS n FROM file_releves WHERE compte_id = ANY(%s)", [vises]
                ).fetchone()["n"]
                if attente and ici - fin < timedelta(minutes=45):
                    continue
                for cid in vises:
                    a_publie = db.execute(
                        "SELECT 1 FROM publications WHERE compte_id = %s AND publie_le >= %s AND publie_le < %s LIMIT 1",
                        [cid, debut, fin],
                    ).fetchone()
                    if not a_publie:
                        c = d["comptes"][cid]
                        _noter(db, a, cid, f"@{c['username']} n'a pas publié entre {debut:%H:%M} et {fin:%H:%M}",
                               f"{a['id']}:{cid}:{fin.date().isoformat()}")
        db.execute("DELETE FROM notifications WHERE cree_le < now() - interval '3 days'")
        # Alertes désactivées : leurs notifications partent aussi
        db.execute("DELETE FROM notifications n USING alertes a WHERE a.id = n.alerte_id AND NOT a.actif")
        apres = db.execute("SELECT count(*) AS n FROM notifications").fetchone()["n"]
    if apres != avant:
        evenements.publier("notifications", "controle")
    return apres - avant


def comptes_vises_creneau(ici: datetime) -> dict[int, list[int]]:
    """Les créneaux qui se terminent maintenant (à la minute) -> comptes à relever tout de suite."""
    d = _donnees()
    resultat = {}
    for a in d["alertes"]:
        if a["type"] != "creneau":
            continue
        fenetre = _fenetre(a, ici)
        if fenetre and fenetre[1].strftime("%H:%M") == ici.strftime("%H:%M"):
            resultat[a["id"]] = [cid for cid in d["comptes"] if _vise(a, cid, d)]
    return resultat


def _evaluateur() -> None:
    while True:
        try:
            evaluer()
        except Exception as e:  # ne doit jamais s'arrêter
            from Services import journal

            journal.erreur("alerte", "Évaluation des alertes", e)
        from Services import discord  # messages Discord, après les notifications (n'échoue jamais)

        discord.tourner()
        time.sleep(120)


def demarrer() -> None:
    try:
        creer_alertes_de_base()
    except Exception as e:
        from Services import journal

        journal.erreur("alerte", "Création des alertes de base", e)
    threading.Thread(target=_evaluateur, daemon=True, name="alertes").start()


# --- Notifications d'une personne ------------------------------------------------------------
def _filtre_visibles(moi: dict) -> tuple[str, dict]:
    admin_sv = [s["id"] for s in moi["serveurs"] if s["role"] == "admin" or moi["developpeur"]]
    tl = [f"{s['id']}:{s['groupe_id']}" for s in moi["serveurs"] if s["role"] == "tl" and s["groupe_id"]]
    sql = """(
        (%(dev)s AND 'dev' = ANY(a.roles))
        OR ('admin' = ANY(a.roles) AND s.serveur_id = ANY(%(admin_sv)s))
        OR ('tl' = ANY(a.roles) AND (mp.serveur_id || ':' || mp.groupe_id) = ANY(%(tl)s))
        OR ('va' = ANY(a.roles) AND s.proprietaire_id = %(moi)s AND s.serveur_id = ANY(%(mes_sv)s))
    )"""
    # VA : seulement sur les serveurs où la personne a encore accès (désactivé sur un serveur = plus ses notifications)
    mes_sv = [s["id"] for s in moi["serveurs"]]
    return sql, {"dev": bool(moi["developpeur"]), "admin_sv": admin_sv, "tl": tl, "moi": moi["id"], "mes_sv": mes_sv}


def notifications(moi: dict, jours: int = 7) -> list[dict]:
    filtre, params = _filtre_visibles(moi)
    with connexion_db() as db:
        return db.execute(
            f"""SELECT DISTINCT ON (n.id) n.id, n.message, n.cree_le, n.compte_id, c.username, c.photo,
                       a.id AS alerte_id, a.nom AS alerte_nom, a.couleur, a.type,
                       coalesce(u.nom, u.username) AS va,
                       EXISTS (SELECT 1 FROM notifications_lues l WHERE l.notification_id = n.id AND l.utilisateur_id = %(moi)s) AS lu
                FROM notifications n
                JOIN alertes a ON a.id = n.alerte_id
                LEFT JOIN comptes_instagram c ON c.id = n.compte_id
                -- Sur un compte : ses suivis (sur le serveur de la notification s'il est donné) ;
                -- sur une personne (compte_id NULL) : son serveur et elle-même
                LEFT JOIN suivis s0 ON s0.compte_id = n.compte_id AND s0.actif
                                   AND (n.serveur_id IS NULL OR s0.serveur_id = n.serveur_id)
                CROSS JOIN LATERAL (SELECT CASE WHEN n.compte_id IS NULL THEN n.serveur_id ELSE s0.serveur_id END AS serveur_id,
                                           CASE WHEN n.compte_id IS NULL THEN n.utilisateur_id ELSE s0.proprietaire_id END
                                             AS proprietaire_id) s
                LEFT JOIN membres mp ON mp.utilisateur_id = s.proprietaire_id AND mp.serveur_id = s.serveur_id
                LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
                WHERE n.cree_le > now() - make_interval(days => %(jours)s) AND s.serveur_id IS NOT NULL AND {filtre}
                  AND (a.serveur_id IS NULL OR s.serveur_id = a.serveur_id)
                  AND NOT EXISTS (SELECT 1 FROM notifications_lues l WHERE l.notification_id = n.id
                                  AND l.utilisateur_id = %(moi)s AND l.lu_le < now() - interval '1 hour')
                ORDER BY n.id DESC
                LIMIT 300""",
            {**params, "jours": jours},
        ).fetchall()


def marquer_lues(moi: dict, ids: list[int] | None) -> int:
    visibles = [n["id"] for n in notifications(moi) if not n["lu"]]
    a_marquer = [i for i in visibles if ids is None or i in ids]
    with connexion_db() as db:
        for i in a_marquer:
            db.execute("INSERT INTO notifications_lues (utilisateur_id, notification_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                       [moi["id"], i])
    if a_marquer:
        evenements.publier("notifications")
    return len(a_marquer)
