"""Les données des deux vues du site (aucun appel à Instagram).

- liste_comptes : la liste du côté gauche (vue « Comptes »), avec favoris et urgents
- fiche         : la fiche d'un compte (chiffres, vues par jour, publications)
- vue_globale   : la vue « Vue globale » (chiffres, courbes, tops, croissances)

Les "vues par jour" = les vues des posts publiés ce jour-là (Instagram ne donne pas
les vues gagnées jour par jour). Les vues ne sont connues que pour les reels et vidéos.
"""

from datetime import timedelta

from database import connexion_db
from Services.liens import lien_publication
from Services.suivi import Contexte, filtre_suivis, trouver_compte
from Services.temps import aujourdhui, maintenant, nom_fuseau



def _motif_urgent(c: dict) -> str | None:
    """Pourquoi un compte est urgent : le nom de l'alerte active qui le touche (voir Services/alertes.py)."""
    from Services import alertes

    return alertes.motif_urgent(c.get("compte_id") or c.get("id"))


# --- Vue « Comptes » : la liste --------------------------------------------
def liste_comptes(ctx: Contexte | None, jours: int = 30) -> list[dict]:
    """Un élément par compte Instagram visible (même s'il est suivi sur plusieurs serveurs)."""
    filtre, params = filtre_suivis(ctx, alias="s")
    moi = ctx.utilisateur_id if ctx else None
    debut = aujourdhui() - timedelta(days=jours)
    rows = []
    with connexion_db() as db:
        rows = db.execute(
            f"""
            WITH visibles AS (SELECT s.* FROM suivis s WHERE s.actif AND {filtre}),
            -- Limités aux comptes visibles : pas de tri de toute la table à chaque affichage
            ids AS (SELECT DISTINCT compte_id FROM visibles),
            dernier AS (SELECT i.compte_id, d.abonnes FROM ids i CROSS JOIN LATERAL
                          (SELECT abonnes FROM releves_comptes r WHERE r.compte_id = i.compte_id
                           ORDER BY r.jour DESC LIMIT 1) d),
            reference AS (SELECT i.compte_id, d.abonnes FROM ids i CROSS JOIN LATERAL
                            (SELECT abonnes FROM releves_comptes r WHERE r.compte_id = i.compte_id AND r.jour >= %s
                             ORDER BY r.jour ASC LIMIT 1) d),
            pubs AS (SELECT compte_id, sum(vues)::bigint AS vues_total, max(publie_le) AS dernier_post
                     FROM publications WHERE compte_id IN (SELECT compte_id FROM visibles) GROUP BY compte_id)
            SELECT DISTINCT ON (c.id)
                   c.id AS compte_id, c.username, c.nom, c.photo, c.demo, c.dernier_releve, c.derniere_erreur,
                   v.id AS suivi_id, v.serveur_id, v.proprietaire_id,
                   u.nom AS proprietaire_nom, u.username AS proprietaire_username,
                   d.abonnes, d.abonnes - r.abonnes AS gain,
                   CASE WHEN r.abonnes > 0 THEN round(((d.abonnes - r.abonnes)::numeric / r.abonnes * 100), 1)::float END AS gain_pct,
                   coalesce(p.vues_total, 0) AS vues_total, p.dernier_post,
                   EXISTS (SELECT 1 FROM favoris f WHERE f.compte_id = c.id AND f.utilisateur_id = %s) AS favori
            FROM visibles v
            JOIN comptes_instagram c ON c.id = v.compte_id
            LEFT JOIN utilisateurs u ON u.id = v.proprietaire_id
            LEFT JOIN dernier d ON d.compte_id = c.id
            LEFT JOIN reference r ON r.compte_id = c.id
            LEFT JOIN pubs p ON p.compte_id = c.id
            ORDER BY c.id, (v.proprietaire_id = %s) DESC NULLS LAST
            """,
            [*params, debut, moi, moi],
        ).fetchall()
    for c in rows:
        c["urgent"] = _motif_urgent(c)
    return sorted(rows, key=lambda c: -(c["abonnes"] or 0))


# --- Vue « Comptes » : la fiche --------------------------------------------
def fiche(username: str, ctx: Contexte | None, jours: int = 30) -> dict:
    """Tout ce qu'affiche la fiche d'un compte."""
    filtre, params = filtre_suivis(ctx, alias="s")
    moi = ctx.utilisateur_id if ctx else None
    debut = aujourdhui() - timedelta(days=jours - 1)
    with connexion_db() as db:
        c = trouver_compte(db, username, ctx)
        suivis = db.execute(
            f"""SELECT s.id, s.serveur_id, sv.nom AS serveur_nom, s.proprietaire_id, s.actif, s.retire_le, s.motif,
                       u.nom AS proprietaire_nom, u.username AS proprietaire_username,
                       EXISTS (SELECT 1 FROM membres m WHERE m.utilisateur_id = %s AND m.serveur_id = s.serveur_id
                                 AND m.role = 'admin') AS admin_ici
                FROM suivis s JOIN serveurs sv ON sv.id = s.serveur_id
                LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
                WHERE s.compte_id = %s AND {filtre} ORDER BY sv.nom""",
            [moi, c["id"], *params],
        ).fetchall()
        # Retiré partout où on le voit : seuls les admins de son serveur et les devs gardent l'accès (Corbeille)
        if not any(s["actif"] for s in suivis) and not (ctx is None or ctx.developpeur or any(s["admin_ici"] for s in suivis)):
            raise ValueError(f"@{c['username']} n'est pas dans tes comptes suivis")
        abonnes = db.execute(
            "SELECT jour, abonnes FROM releves_comptes WHERE compte_id = %s ORDER BY jour DESC LIMIT 1", [c["id"]]
        ).fetchone()
        reference = db.execute(
            "SELECT abonnes FROM releves_comptes WHERE compte_id = %s AND jour >= %s ORDER BY jour ASC LIMIT 1",
            [c["id"], aujourdhui() - timedelta(days=jours)],
        ).fetchone()
        vues_total = db.execute(
            "SELECT coalesce(sum(vues), 0)::bigint AS n FROM publications WHERE compte_id = %s", [c["id"]]
        ).fetchone()["n"]
        par_jour = db.execute(
            """SELECT j::date AS jour, coalesce(sum(p.vues), 0)::bigint AS vues, count(p.pk) AS posts
               FROM generate_series(%s::date, %s::date, interval '1 day') j
               LEFT JOIN publications p ON p.compte_id = %s
                    AND (p.publie_le AT TIME ZONE %s)::date = j::date
               GROUP BY j ORDER BY j""",
            [debut, aujourdhui(), c["id"], nom_fuseau()],
        ).fetchall()
        publications = db.execute(
            """SELECT pk, code, type, publie_le, legende, vues, likes, commentaires, miniature
               FROM publications WHERE compte_id = %s ORDER BY publie_le DESC LIMIT 20""",
            [c["id"]],
        ).fetchall()
        favori = db.execute(
            "SELECT 1 FROM favoris WHERE compte_id = %s AND utilisateur_id = %s", [c["id"], moi]
        ).fetchone() is not None
    for p in publications:
        p["lien"] = lien_publication(p["code"], p.get("type"))
    gain = (abonnes["abonnes"] - reference["abonnes"]) if abonnes and reference else None
    reference_abonnes = reference["abonnes"] if reference else None
    gain_pct = round(gain / reference_abonnes * 100, 1) if gain is not None and reference_abonnes else None
    resume = {"id": c["id"], "gain_pct": gain_pct, "dernier_post": publications[0]["publie_le"] if publications else None,
              "derniere_erreur": c["derniere_erreur"]}
    return {
        "username": c["username"], "nom": c["nom"], "photo": c["photo"], "demo": c["demo"], "prive": c["prive"],
        "dernier_releve": c["dernier_releve"], "derniere_erreur": c["derniere_erreur"], "cree_le": c.get("cree_le"),
        "stories_actives": c["stories_actives"], "derniere_story": c["derniere_story"], "stories_le": c["stories_le"],
        "suivis": suivis, "favori": favori,
        "abonnes": abonnes["abonnes"] if abonnes else None, "gain": gain, "gain_pct": gain_pct, "vues_total": vues_total,
        "urgent": _motif_urgent(resume),
        "vues_par_jour": par_jour, "publications": publications,
    }


def basculer_favori(username: str, ctx: Contexte, favori: bool) -> bool:
    with connexion_db() as db:
        c = trouver_compte(db, username, ctx)
        if favori:
            db.execute("INSERT INTO favoris (utilisateur_id, compte_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                       [ctx.utilisateur_id, c["id"]])
        else:
            db.execute("DELETE FROM favoris WHERE utilisateur_id = %s AND compte_id = %s", [ctx.utilisateur_id, c["id"]])
    return favori


# --- Vue globale ------------------------------------------------------------
_globales: dict[tuple, tuple[float, dict]] = {}
GARDE_GLOBALE = 30  # secondes


def oublier_globales() -> None:
    """Comptes ajoutés, retirés ou réattribués : la Vue globale est recalculée à la prochaine demande."""
    _globales.clear()


def vue_globale(ctx: Contexte | None, jours: int = 30) -> dict:
    """La Vue globale, gardée 30 s (plusieurs onglets ou rechargements en direct ne refont pas tout le calcul)."""
    import time as _t

    cle = (jours, None if ctx is None else (ctx.utilisateur_id, tuple(sorted(ctx.serveurs)), ctx.developpeur, ctx.seulement_moi))
    garde = _globales.get(cle)
    if garde and garde[0] > _t.monotonic():
        return garde[1]
    resultat = _calculer_vue_globale(ctx, jours)
    instant = _t.monotonic()
    for k in [k for k, v in _globales.items() if v[0] < instant]:
        _globales.pop(k, None)
    _globales[cle] = (instant + GARDE_GLOBALE, resultat)
    return resultat


def _calculer_vue_globale(ctx: Contexte | None, jours: int = 30) -> dict:
    filtre, params = filtre_suivis(ctx, alias="s")
    fin = aujourdhui()
    debut = fin - timedelta(days=jours - 1)
    avant_debut = debut - timedelta(days=jours)
    visibles = f"SELECT DISTINCT s.compte_id FROM suivis s WHERE s.actif AND {filtre}"

    tz = nom_fuseau()  # nom vérifié (liste IANA)
    jour_local = f"(p.publie_le AT TIME ZONE '{tz}')::date"
    # « publié le jour J ou après » écrit sur la colonne elle-même : l'index (publie_le) peut servir
    a_partir = f"(%s::date::timestamp AT TIME ZONE '{tz}')"
    with connexion_db() as db:
        periode = db.execute(
            f"""SELECT coalesce(sum(p.vues) FILTER (WHERE {jour_local} >= %s), 0)::bigint AS vues,
                       coalesce(sum(p.vues) FILTER (WHERE {jour_local} < %s), 0)::bigint AS vues_avant,
                       count(*) FILTER (WHERE {jour_local} >= %s) AS posts
                FROM publications p WHERE p.compte_id IN ({visibles}) AND p.publie_le >= {a_partir}""",
            [debut, debut, debut, *params, avant_debut],
        ).fetchone()

        comptes = db.execute(
            f"""SELECT c.id, c.username, c.nom, c.photo, c.demo,
                       (SELECT abonnes FROM releves_comptes r WHERE r.compte_id = c.id ORDER BY jour DESC LIMIT 1) AS abonnes,
                       (SELECT abonnes FROM releves_comptes r WHERE r.compte_id = c.id AND jour >= %s
                        ORDER BY jour ASC LIMIT 1) AS reference
                FROM comptes_instagram c WHERE c.id IN ({visibles})""",
            [fin - timedelta(days=jours), *params],
        ).fetchall()

        personnes = db.execute(
            f"SELECT count(DISTINCT s.proprietaire_id) AS n FROM suivis s WHERE s.actif AND {filtre}", params
        ).fetchone()["n"]

        vues_par_jour = db.execute(
            f"""WITH v AS (SELECT {jour_local} AS jour, sum(p.vues)::bigint AS vues FROM publications p
                            WHERE p.compte_id IN ({visibles}) AND p.publie_le >= {a_partir} GROUP BY 1)
                SELECT j::date AS jour, coalesce(v.vues, 0)::bigint AS vues
                FROM generate_series(%s::date, %s::date, interval '1 day') j LEFT JOIN v ON v.jour = j::date
                ORDER BY j""",
            [*params, debut, debut, fin],
        ).fetchall()

        premier = db.execute(
            f"SELECT min(jour) AS j FROM releves_comptes WHERE compte_id IN ({visibles})", params
        ).fetchone()["j"]
        debut_abonnes = max(debut, premier) if premier else fin
        lignes_abonnes = db.execute(
            f"""SELECT c.compte_id, d.jour, d.abonnes FROM ({visibles}) c
                CROSS JOIN LATERAL (
                    (SELECT jour, abonnes FROM releves_comptes rc WHERE rc.compte_id = c.compte_id AND rc.jour < %s
                     ORDER BY rc.jour DESC LIMIT 1)
                    UNION ALL
                    (SELECT jour, abonnes FROM releves_comptes rc WHERE rc.compte_id = c.compte_id
                     AND rc.jour BETWEEN %s AND %s)) d
                ORDER BY d.jour""",
            [*params, debut_abonnes, debut_abonnes, fin],
        ).fetchall()
        abonnes_par_jour = []
        derniers: dict[int, int] = {}
        k = 0
        j = debut_abonnes
        while j <= fin:
            while k < len(lignes_abonnes) and lignes_abonnes[k]["jour"] <= j:
                if lignes_abonnes[k]["abonnes"] is not None:
                    derniers[lignes_abonnes[k]["compte_id"]] = lignes_abonnes[k]["abonnes"]
                k += 1
            abonnes_par_jour.append({"jour": j, "abonnes": sum(derniers.values()) if derniers else None})
            j += timedelta(days=1)

        top_publications = db.execute(
            f"""SELECT p.pk, p.code, p.type, p.publie_le, p.vues, p.likes, p.miniature, p.miniature_url, p.legende,
                       c.username, c.photo
                FROM publications p JOIN comptes_instagram c ON c.id = p.compte_id
                WHERE p.compte_id IN ({visibles}) AND p.publie_le >= %s
                ORDER BY p.vues DESC NULLS LAST, p.likes DESC NULLS LAST LIMIT 4""",
            [*params, maintenant() - timedelta(days=7)],
        ).fetchall()

        def top_comptes(depuis):
            return db.execute(
                f"""SELECT c.username, c.photo, sum(p.vues)::bigint AS vues
                    FROM publications p JOIN comptes_instagram c ON c.id = p.compte_id
                    WHERE p.compte_id IN ({visibles}) AND p.publie_le >= {a_partir} AND p.vues IS NOT NULL
                    GROUP BY c.id ORDER BY vues DESC LIMIT 5""",
                [*params, depuis],
            ).fetchall()

        tops = {"jour": top_comptes(fin), "semaine": top_comptes(fin - timedelta(days=6))}

    for p in top_publications:
        p["lien"] = lien_publication(p["code"], p.get("type"))
        if not p["miniature"] and p.get("miniature_url"):
            from Services.images import ranger_image, telecharger_image

            image = telecharger_image(p["miniature_url"])  # sans tenir de connexion à la base
            if image is None:
                p.pop("miniature_url", None)
                continue
            with connexion_db() as db:
                cle = ranger_image(db, f"post-{p['pk']}", image)
                if cle:
                    db.execute("UPDATE publications SET miniature = %s WHERE pk = %s", [cle, p["pk"]])
                    p["miniature"] = cle
        p.pop("miniature_url", None)

    croissances = []
    for c in comptes:
        if c["abonnes"] and c["reference"]:
            croissances.append({"username": c["username"], "photo": c["photo"],
                                "gain_pct": round((c["abonnes"] - c["reference"]) / c["reference"] * 100, 1),
                                "gain": c["abonnes"] - c["reference"]})
    croissances.sort(key=lambda x: -x["gain_pct"])
    hausses = [x for x in croissances if x["gain_pct"] > 0][:4]
    baisses = [x for x in croissances if x["gain_pct"] < 0][-3:]

    abonnes = sum(c["abonnes"] or 0 for c in comptes)
    gain = sum((c["abonnes"] - c["reference"]) for c in comptes if c["abonnes"] and c["reference"])
    urgents = sum(1 for c in comptes if _motif_urgent({"id": c["id"]}))
    vues, vues_avant = periode["vues"], periode["vues_avant"]
    return {
        "jours": jours,
        "kpi": {
            "vues": vues,
            "vues_evolution": round((vues - vues_avant) / vues_avant * 100, 1) if vues_avant else None,
            "abonnes": abonnes, "gain": gain,
            "posts": periode["posts"], "posts_par_jour": round(periode["posts"] / jours, 1),
            "comptes": len(comptes), "personnes": personnes, "urgents": urgents,
        },
        "vues_par_jour": vues_par_jour,
        "abonnes_par_jour": abonnes_par_jour,
        "top_publications": top_publications,
        "top_comptes": tops,
        "croissances": hausses + baisses,
    }


# --- Fiche d'une personne (propriétaire de comptes) -------------------------
def personne(utilisateur_id: int, ctx: Contexte, jours: int = 30) -> dict:
    """Infos d'une personne et de ses comptes, limitées à ce que `ctx` a le droit de voir."""
    comptes = [c for c in liste_comptes(ctx, jours) if c["proprietaire_id"] == utilisateur_id]
    if not comptes and utilisateur_id != ctx.utilisateur_id and not ctx.developpeur:
        raise ValueError("Cette personne n'est pas dans tes comptes suivis")
    with connexion_db() as db:
        p = db.execute(
            "SELECT id, discord_id, username, nom, derniere_connexion FROM utilisateurs WHERE id = %s",
            [utilisateur_id],
        ).fetchone()
        if p is None:
            raise ValueError("Personne introuvable")
        p["roles"] = db.execute(
            """SELECT sv.nom AS serveur_nom, m.role, g.nom AS groupe_nom,
                      (SELECT string_agg(coalesce(u.nom, u.username), ', ') FROM membres t
                       JOIN utilisateurs u ON u.id = t.utilisateur_id
                       WHERE t.serveur_id = m.serveur_id AND t.groupe_id = m.groupe_id AND t.role = 'tl'
                         AND m.groupe_id IS NOT NULL AND t.utilisateur_id <> m.utilisateur_id) AS tls
               FROM membres m JOIN serveurs sv ON sv.id = m.serveur_id LEFT JOIN groupes g ON g.id = m.groupe_id
               WHERE m.utilisateur_id = %s AND m.serveur_id = ANY(%s) AND m.present
               ORDER BY sv.nom""",
            [utilisateur_id, ctx.serveurs],
        ).fetchall()
        ids = [c["compte_id"] for c in comptes]
        vues_periode = db.execute(
            "SELECT coalesce(sum(vues), 0)::bigint AS n FROM publications WHERE compte_id = ANY(%s) AND publie_le >= %s",
            [ids, maintenant() - timedelta(days=jours)],
        ).fetchone()["n"]
    p["comptes"] = comptes
    p["kpi"] = {
        "comptes": len(comptes),
        "vues_periode": vues_periode,
        "abonnes": sum(c["abonnes"] or 0 for c in comptes),
        "gain": sum(c["gain"] or 0 for c in comptes),
    }
    return p


# --- Fenêtre d'une publication ----------------------------------------------
def detail_publication(pk: str, ctx: Contexte | None) -> dict:
    """Une publication (si son compte est visible), son évolution et la moyenne du compte."""
    filtre, params = filtre_suivis(ctx, alias="s")
    with connexion_db() as db:
        p = db.execute(
            f"""SELECT p.pk, p.code, p.type, p.publie_le, p.legende, p.vues, p.likes, p.commentaires, p.miniature,
                       c.id AS compte_id, c.username, c.photo
                FROM publications p JOIN comptes_instagram c ON c.id = p.compte_id
                WHERE p.pk = %s AND EXISTS (SELECT 1 FROM suivis s WHERE s.compte_id = c.id AND {filtre})""",
            [pk, *params],
        ).fetchone()
        if p is None:
            raise ValueError("Publication introuvable ou pas dans tes comptes suivis")
        moyennes = db.execute(
            """SELECT avg(vues) FILTER (WHERE type IN ('reel', 'video')) AS vues, avg(likes) AS likes
               FROM publications WHERE compte_id = %s""",
            [p["compte_id"]],
        ).fetchone()
        abonnes = db.execute(
            "SELECT abonnes FROM releves_comptes WHERE compte_id = %s ORDER BY jour DESC LIMIT 1", [p["compte_id"]]
        ).fetchone()
        p["evolution"] = db.execute(
            "SELECT jour, vues, likes, commentaires FROM releves_publications WHERE pk = %s ORDER BY jour", [pk]
        ).fetchall()
    p["lien"] = lien_publication(p["code"], p.get("type"))
    p["abonnes_compte"] = abonnes["abonnes"] if abonnes else None
    p["engagement"] = (
        round(((p["likes"] or 0) + (p["commentaires"] or 0)) / abonnes["abonnes"] * 100, 2)
        if abonnes and abonnes["abonnes"] else None
    )
    # Comparaison avec la moyenne du compte (sur les vues si on les a, sinon sur les likes)
    if p["vues"] and moyennes["vues"]:
        p["comparaison"] = {"sur": "vues", "fois": round(p["vues"] / float(moyennes["vues"]), 1)}
    elif p["likes"] and moyennes["likes"]:
        p["comparaison"] = {"sur": "likes", "fois": round(p["likes"] / float(moyennes["likes"]), 1)}
    else:
        p["comparaison"] = None
    return p
