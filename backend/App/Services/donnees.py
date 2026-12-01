"""Administration > Data (développeurs) : tout ce qui est gardé dans la base, en chiffres.

Rien n'est envoyé à Instagram : on compte ce que les relevés ont déjà enregistré.
"""

from database import connexion_db
from Services.temps import nom_fuseau

# Tables affichées dans « Toutes les tables », avec ce qu'elles gardent
TABLES = {
    "comptes_instagram": "Comptes Instagram (profil actuel)",
    "historique_profils": "Historique des profils (bio, nom, lien...)",
    "releves_comptes": "Abonnés : dernier relevé de chaque jour",
    "instantanes_comptes": "Abonnés : chaque relevé",
    "publications": "Publications (légende, hashtags, détails, données brutes)",
    "historique_legendes": "Anciennes légendes",
    "releves_publications": "Vues / likes : dernier relevé de chaque jour",
    "instantanes_publications": "Vues / likes : chaque relevé (moins de 30 jours)",
    "images": "Photos de profil et miniatures",
    "journal_releves": "Chaque relevé fait par un relecteur",
    "historique_releves": "Tournées",
    "file_releves": "File d'attente",
    "suivis": "Comptes suivis par serveur",
    "serveurs": "Serveurs",
    "utilisateurs": "Personnes",
    "membres": "Membres des serveurs",
    "groupes": "Équipes",
    "favoris": "Favoris",
    "alertes": "Alertes",
    "notifications": "Notifications",
    "journal": "Logs",
    "relecteurs": "Comptes relecteurs",
    "proxys": "Proxys",
    "reglages": "Réglages",
    "notifications_lues": "Notifications lues",
    "stories": "Stories vues (historique)",
    "relances_releves": "Pubs qui décollent : relevés relancés",
    "discord_salons": "Discord : salons (webhooks chiffrés)",
    "discord_routage": "Discord : ce qui part dans chaque salon",
    "discord_envoyes": "Discord : déjà envoyé (une seule fois)",
    "discord_file": "Discord : messages en attente",
    "api_cles": "API REST : clés (empreintes)",
    "api_appels": "API REST : appels (30 jours)",
    "releves_programmes": "API REST : relevés programmés",
}


def _un(db, sql: str, params=None):
    return db.execute(sql, params or []).fetchone()


def inventaire() -> dict:
    with connexion_db() as db:
        taille = _un(db, "SELECT pg_size_pretty(pg_database_size(current_database())) AS t, pg_database_size(current_database()) AS o")
        noms = [r["table_name"] for r in db.execute(
            """SELECT table_name FROM information_schema.tables
               WHERE table_schema = current_schema() AND table_type = 'BASE TABLE' ORDER BY 1""").fetchall()]
        tables = [
            {"table": t, "role": TABLES.get(t, "Autre"),
             "lignes": _un(db, f'SELECT count(*) AS n FROM "{t}"')["n"],
             "taille": _un(db, "SELECT pg_total_relation_size(%s::regclass) AS o", [t])["o"]}
            for t in noms
        ]
        comptes = _un(db, """SELECT count(*) AS total, count(*) FILTER (WHERE biographie <> '') AS bios,
                                    count(*) FILTER (WHERE lien_externe IS NOT NULL) AS liens,
                                    count(*) FILTER (WHERE verifie) AS verifies,
                                    count(*) FILTER (WHERE professionnel) AS pros,
                                    count(DISTINCT categorie) AS categories
                             FROM comptes_instagram""")
        profils = _un(db, """SELECT count(*) AS lignes, count(*) - count(DISTINCT compte_id) AS changements
                             FROM historique_profils""")
        abonnes = _un(db, """SELECT count(*) AS instantanes, min(releve_le) AS depuis,
                                    count(DISTINCT (compte_id, (releve_le AT TIME ZONE %s)::date)) AS jours_comptes
                             FROM instantanes_comptes""", [nom_fuseau()])
        pubs = _un(db, """SELECT count(*) AS total,
                                 count(*) FILTER (WHERE type = 'reel') AS reels,
                                 count(*) FILTER (WHERE type = 'video') AS videos,
                                 count(*) FILTER (WHERE type = 'carrousel') AS carrousels,
                                 count(*) FILTER (WHERE type = 'photo') AS photos,
                                 count(*) FILTER (WHERE coalesce(legende, '') <> '') AS legendes,
                                 coalesce(sum(longueur_legende), 0)::bigint AS caracteres,
                                 round(avg(longueur_legende))::int AS longueur_moyenne,
                                 count(*) FILTER (WHERE cardinality(hashtags) > 0) AS avec_hashtags,
                                 count(*) FILTER (WHERE cardinality(mentions) > 0) AS avec_mentions,
                                 count(*) FILTER (WHERE lieu IS NOT NULL) AS avec_lieu,
                                 count(*) FILTER (WHERE cardinality(identifies) > 0) AS avec_identifies,
                                 count(*) FILTER (WHERE cardinality(coauteurs) > 0) AS collaborations,
                                 count(*) FILTER (WHERE musique IS NOT NULL) AS avec_musique,
                                 count(*) FILTER (WHERE son_original) AS son_original,
                                 count(*) FILTER (WHERE partenariat) AS partenariats,
                                 count(*) FILTER (WHERE texte_alternatif IS NOT NULL) AS texte_alternatif,
                                 count(*) FILTER (WHERE brut IS NOT NULL) AS brut,
                                 round(avg(duree_video)::numeric, 1)::float AS duree_moyenne,
                                 round(avg(nb_medias) FILTER (WHERE type = 'carrousel'), 1)::float AS medias_carrousel,
                                 coalesce(sum(vues), 0)::bigint AS vues, coalesce(sum(likes), 0)::bigint AS likes,
                                 coalesce(sum(commentaires), 0)::bigint AS commentaires,
                                 min(publie_le) AS plus_ancienne
                          FROM publications""")
        legendes = _un(db, "SELECT count(*) AS n, count(DISTINCT pk) AS publications FROM historique_legendes")
        inst_pubs = _un(db, """SELECT count(*) AS n, count(DISTINCT pk) AS publications,
                                      round(count(*)::numeric / nullif(count(DISTINCT pk), 0), 1)::float AS par_publication
                               FROM instantanes_publications""")
        hashtags = _un(db, """SELECT count(*) AS utilisations, count(DISTINCT h) AS uniques
                              FROM publications, unnest(hashtags) h""")
        combinaisons = _un(db, """SELECT count(*) AS n, count(DISTINCT (a, b)) AS uniques
                                  FROM publications, unnest(hashtags) a, unnest(hashtags) b WHERE a < b""")
        top_hashtags = db.execute("""SELECT h AS nom, count(*) AS n FROM publications, unnest(hashtags) h
                                     GROUP BY h ORDER BY n DESC, h LIMIT 12""").fetchall()
        top_combinaisons = db.execute("""SELECT a || ' + ' || b AS nom, count(*) AS n
                                         FROM publications, unnest(hashtags) a, unnest(hashtags) b WHERE a < b
                                         GROUP BY a, b HAVING count(*) > 1 ORDER BY n DESC, 1 LIMIT 12""").fetchall()
        mentions = _un(db, "SELECT count(*) AS utilisations, count(DISTINCT m) AS uniques FROM publications, unnest(mentions) m")
        top_mentions = db.execute("""SELECT m AS nom, count(*) AS n FROM publications, unnest(mentions) m
                                     GROUP BY m ORDER BY n DESC, m LIMIT 12""").fetchall()
        top_musiques = db.execute("""SELECT musique AS nom, count(*) AS n FROM publications WHERE musique IS NOT NULL
                                     GROUP BY musique ORDER BY n DESC, 1 LIMIT 8""").fetchall()
        top_lieux = db.execute("""SELECT lieu AS nom, count(*) AS n FROM publications WHERE lieu IS NOT NULL
                                  GROUP BY lieu ORDER BY n DESC, 1 LIMIT 8""").fetchall()
        top_categories = db.execute("""SELECT categorie AS nom, count(*) AS n FROM comptes_instagram
                                       WHERE categorie IS NOT NULL GROUP BY categorie ORDER BY n DESC, 1 LIMIT 8""").fetchall()
        collecte = _un(db, """SELECT count(*) AS releves, count(*) FILTER (WHERE ok) AS reussis,
                                     (SELECT count(*) FROM historique_releves) AS tournees FROM journal_releves""")
        images = _un(db, "SELECT count(*) AS n, coalesce(sum(length(contenu)), 0)::bigint AS octets FROM images")
        par_jour = db.execute("""SELECT (releve_le AT TIME ZONE %s)::date AS jour, count(*) AS n FROM instantanes_comptes
                                 WHERE releve_le > now() - interval '14 days' GROUP BY 1 ORDER BY 1""", [nom_fuseau()]).fetchall()
    return {
        "taille": taille["t"], "octets": taille["o"],
        "comptes": comptes, "profils": profils, "abonnes": abonnes,
        "publications": pubs, "legendes": legendes, "instantanes_publications": inst_pubs,
        "hashtags": hashtags, "combinaisons": combinaisons, "mentions": mentions,
        "tops": {"hashtags": top_hashtags, "combinaisons": top_combinaisons, "mentions": top_mentions,
                 "musiques": top_musiques, "lieux": top_lieux, "categories": top_categories},
        "collecte": collecte, "images": images, "instantanes_par_jour": par_jour,
        "tables": sorted(tables, key=lambda t: -t["taille"]),
    }
