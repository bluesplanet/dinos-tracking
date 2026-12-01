"""Données de démonstration, pour tester le site sans vrais comptes.

À lancer depuis backend/App :
    python demo.py ajouter                      sur le 1er serveur accepté
    python demo.py ajouter --serveur <ID>       sur un serveur précis (ID Discord)
    python demo.py supprimer                    efface TOUTES les données de démo

Crée 2 groupes, 2 TL, 8 utilisateurs (faux comptes Discord) et ~22 comptes Instagram
fictifs avec 60 jours d'abonnés et des publications. Tout est marqué "demo" :
le relevé ne les envoie jamais à Instagram, et `supprimer` les retire d'un coup
(sans toucher aux vraies données).
"""

import argparse
import random
import sys
from datetime import timedelta

from database import connexion_db
from Services.temps import aujourdhui, fuseau, maintenant

JOURS = 60

GROUPES = ["Équipe Alpha (démo)", "Équipe Bravo (démo)"]
# (nom, rôle, index du groupe ou None)
PERSONNES = [
    ("Léa (démo)", "tl", 0), ("Inès (démo)", "utilisateur", 0), ("Yanis (démo)", "utilisateur", 0),
    ("Sarah (démo)", "utilisateur", 0), ("Noah (démo)", "utilisateur", 0),
    ("Hugo (démo)", "tl", 1), ("Camille (démo)", "utilisateur", 1), ("Adam (démo)", "utilisateur", 1),
    ("Jade (démo)", "utilisateur", 1), ("Malik (démo)", "utilisateur", None),
]
THEMES = ["fitness", "food", "voyage", "mode", "beaute", "gaming", "tech", "musique", "deco", "auto", "photo"]


def _serveur(db, guild_id: str | None) -> dict:
    if guild_id:
        sv = db.execute("SELECT * FROM serveurs WHERE guild_id = %s", [guild_id]).fetchone()
    else:
        sv = db.execute("SELECT * FROM serveurs WHERE actif ORDER BY id LIMIT 1").fetchone()
    if sv is None:
        raise ValueError("Aucun serveur trouvé : ajoute d'abord un serveur depuis le site (page Serveurs)")
    return sv


def ajouter(guild_id: str | None) -> str:
    hasard = random.Random(42)
    instant = maintenant()
    with connexion_db() as db:
        sv = _serveur(db, guild_id)
        if db.execute("SELECT 1 FROM groupes WHERE serveur_id = %s AND demo", [sv["id"]]).fetchone():
            raise ValueError(f"Il y a déjà des données de démo sur {sv['nom']} : supprime-les d'abord")

        groupes = [
            db.execute("INSERT INTO groupes (serveur_id, nom, demo) VALUES (%s, %s, TRUE) RETURNING id",
                       [sv["id"], nom]).fetchone()["id"]
            for nom in GROUPES
        ]
        personnes = []
        for i, (nom, role, g) in enumerate(PERSONNES, start=1):
            u = db.execute(
                """INSERT INTO utilisateurs (discord_id, username, nom, demo, derniere_connexion)
                   VALUES (%s, %s, %s, TRUE, %s) RETURNING id""",
                [f"demo-{sv['id']}-{i:02d}", nom.split()[0].lower() + "_demo", nom,
                 instant - timedelta(hours=hasard.randint(1, 200))],
            ).fetchone()["id"]
            db.execute(
                "INSERT INTO membres (utilisateur_id, serveur_id, role, groupe_id) VALUES (%s, %s, %s, %s)",
                [u, sv["id"], role, groupes[g] if g is not None else None],
            )
            personnes.append(u)

        cur = db.cursor()
        nb_comptes = nb_posts = 0
        for p_index, proprietaire in enumerate(personnes):
            for _ in range(hasard.choice([1, 2, 2, 3])):
                theme = hasard.choice(THEMES)
                username = f"demo.{theme}.{hasard.randint(100, 999)}"
                compte = db.execute(
                    """INSERT INTO comptes_instagram (username, user_id, nom, prive, dernier_releve, demo)
                       VALUES (%s, NULL, %s, FALSE, %s, TRUE) ON CONFLICT (username) DO NOTHING RETURNING id""",
                    [username, f"{theme.capitalize()} {hasard.choice(['Club', 'Daily', 'Studio', 'Vibes', 'Lab'])} (démo)", instant],
                ).fetchone()
                if compte is None:
                    continue
                cid = compte["id"]
                db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)",
                           [sv["id"], cid, proprietaire])
                nb_comptes += 1

                # Abonnés : une tendance par compte (certains perdent), avec du bruit
                abonnes = hasard.choice([1_200, 4_500, 12_000, 38_000, 95_000, 240_000]) * hasard.uniform(0.7, 1.3)
                tendance = hasard.choice([-0.004, -0.0015, 0.001, 0.003, 0.006, 0.01])
                inactif = hasard.random() < 0.15  # ne poste plus depuis ~2 semaines
                rythme = hasard.choice([0.3, 0.6, 1.0, 1.5])  # posts par jour
                taux_engagement = hasard.uniform(0.01, 0.07)
                serie = []
                for j in range(JOURS, -1, -1):
                    jour = aujourdhui() - timedelta(days=j)
                    abonnes *= 1 + tendance + hasard.uniform(-0.003, 0.003)
                    serie.append((jour, int(abonnes)))
                total_posts = int(rythme * JOURS * 3)
                cur.executemany(
                    """INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes, abonnements, publications)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    [(cid, jour, instant, n, hasard.randint(80, 900), total_posts + k // 2) for k, (jour, n) in enumerate(serie)],
                )

                # Publications : surtout entre 11h-14h et 18h-23h (heure de Paris)
                posts, pubs_jour = [], []
                for j in range(JOURS, -1, -1):
                    if inactif and j < 15:
                        continue
                    for _ in range(int(rythme) + (1 if hasard.random() < rythme % 1 else 0)):
                        heure = hasard.choice([8, 11, 12, 13, 17, 18, 19, 20, 21, 22, 23])
                        quand = (instant.astimezone(fuseau()) - timedelta(days=j)).replace(
                            hour=heure, minute=hasard.randint(0, 59), second=0, microsecond=0)
                        if quand > instant:
                            continue
                        type_ = hasard.choices(["reel", "photo", "carrousel"], weights=[5, 3, 2])[0]
                        base = serie[-1][1]
                        likes = int(base * taux_engagement * hasard.uniform(0.4, 1.8) * (1.4 if type_ == "reel" else 1))
                        coms = int(likes * hasard.uniform(0.01, 0.05))
                        vues = int(base * hasard.uniform(0.4, 3.5)) if type_ == "reel" else None
                        pk = f"demo{cid}{len(posts):04d}"
                        code = f"DEMO{cid}x{len(posts)}"
                        posts.append((pk, cid, code, type_, quand, f"Publication de démo n°{len(posts) + 1} ✨ #{theme} #instagood #dinos @dinos.agency",
                                      likes, coms, vues, instant))
                        pubs_jour.append((pk, aujourdhui(), likes, coms, vues))
                cur.executemany(
                    """INSERT INTO publications (pk, compte_id, code, type, publie_le, legende, likes, commentaires, vues, maj_le)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    posts,
                )
                cur.executemany(
                    "INSERT INTO releves_publications (pk, jour, likes, commentaires, vues) VALUES (%s, %s, %s, %s, %s)",
                    pubs_jour,
                )
                nb_posts += len(posts)
    message = (f"Démo ajoutée sur « {sv['nom']} » : {len(GROUPES)} groupes, {len(PERSONNES)} personnes, "
               f"{nb_comptes} comptes Instagram, {nb_posts} publications.")
    print(message)
    return message


def supprimer() -> str:
    with connexion_db() as db:
        n_comptes = db.execute("DELETE FROM comptes_instagram WHERE demo").rowcount
        n_gens = db.execute("DELETE FROM utilisateurs WHERE demo").rowcount
        n_groupes = db.execute("DELETE FROM groupes WHERE demo").rowcount
    message = f"Démo supprimée : {n_comptes} comptes Instagram, {n_gens} personnes, {n_groupes} groupes."
    print(message)
    return message


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Données de démonstration")
    sub = parser.add_subparsers(dest="commande", required=True)
    p = sub.add_parser("ajouter", help="ajouter les données de démo")
    p.add_argument("--serveur", help="ID Discord du serveur (par défaut : le 1er serveur accepté)")
    sub.add_parser("supprimer", help="supprimer toutes les données de démo")
    a = parser.parse_args()
    try:
        ajouter(a.serveur) if a.commande == "ajouter" else supprimer()
    except ValueError as e:
        sys.exit(str(e))
