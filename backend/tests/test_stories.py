# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_stories.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Stories : relevées à chaque relevé (faux Instagram, vrais objets instagrapi), alerte « Pas de story ».
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from instagrapi.types import Story, User

from Services import alertes, collecte, images, vues
from Services.temps import maintenant

images.copier_image = collecte.copier_image = lambda db, cle, url: None
ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


etat = {"stories": [3], "erreur": False, "base": 1000}  # âge (heures) des stories en ligne


def story(pk, heures):
    return Story(pk=str(pk), id=f"{pk}_42", code=f"S{pk}", taken_at=maintenant() - timedelta(hours=heures), media_type=1,
                 user={"pk": "42", "username": "compte_test"}, mentions=[], links=[], hashtags=[], locations=[],
                 stickers=[], medias=[], sponsor_tags=[], is_paid_partnership=False, thumbnail_url="https://x/t.jpg")


class Faux:
    def user_info(self, pk, use_cache=False):
        return self.user_info_by_username("compte_test")

    def user_info_by_username(self, nom, use_cache=False):
        return User(pk="42", username="compte_test", full_name="Test", is_private=False, profile_pic_url="https://x/p.jpg",
                    media_count=0, follower_count=100, following_count=1, is_business=False, is_verified=False)

    def user_medias(self, pk, n):
        return []

    def user_stories(self, pk, amount=None):
        if etat["erreur"]:
            raise RuntimeError("stories indisponibles")
        return [story(etat["base"] + i, h) for i, h in enumerate(etat["stories"])]


database.vider_base()
with database.connexion_db() as db:
    sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'S') RETURNING id").fetchone()["id"]
    c = db.execute("INSERT INTO comptes_instagram (username) VALUES ('compte_test') RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [sv, c])
a = alertes.creer({"nom": "Pas de story", "type": "sans_story", "params": {"heures": 24}, "roles": ["admin"]})


def notifs():
    with database.connexion_db() as db:
        return [r["message"] for r in db.execute("SELECT message FROM notifications WHERE alerte_id = %s", [a["id"]]).fetchall()]


def compte():
    with database.connexion_db() as db:
        return db.execute("SELECT stories_actives, derniere_story, stories_le FROM comptes_instagram WHERE id = %s", [c]).fetchone()


alertes.evaluer()
ok("stories jamais regardées : pas d'alerte", notifs() == [])

r = collecte.relever_compte(Faux(), "compte_test")
ok("relevé : 1 story en ligne", r["stories"] == 1 and compte()["stories_actives"] == 1, (r, compte()))
alertes.evaluer()
ok("story en ligne : pas d'alerte", notifs() == [])

etat["stories"] = []
collecte.relever_compte(Faux(), "compte_test")
ok("plus de story : 0 en ligne, la dernière est gardée", compte()["stories_actives"] == 0 and compte()["derniere_story"] is not None)
with database.connexion_db() as db:
    db.execute("UPDATE comptes_instagram SET derniere_story = now() - interval '30 hours' WHERE id = %s", [c])
alertes.evaluer()
n = notifs()
ok("plus de 24 h sans story : alerte", len(n) == 1 and "pas mis de story depuis 30 h" in n[0], n)
with database.connexion_db() as db:
    db.execute("UPDATE comptes_instagram SET derniere_story = now() - interval '33 hours' WHERE id = %s", [c])
alertes.evaluer()
ok("le texte de l'alerte suit l'heure (33 h)", "depuis 33 h" in (notifs() or [""])[0], notifs())

etat["erreur"] = True
r = collecte.relever_compte(Faux(), "compte_test")
ok("stories indisponibles : le relevé ne rate pas", r["stories"] is None and r["abonnes"] == 100)
etat["erreur"] = False

etat["stories"], etat["base"] = [1, 5], 2000
collecte.relever_compte(Faux(), "compte_test")
alertes.evaluer()
ok("nouvelle story : l'alerte disparaît", notifs() == [] and compte()["stories_actives"] == 2)
with database.connexion_db() as db:
    n = db.execute("SELECT count(*) AS n FROM stories WHERE compte_id = %s", [c]).fetchone()["n"]
ok("historique des stories gardé (3 vues en tout)", n == 3, n)
f = vues.fiche("compte_test", None)
ok("fiche : stories en ligne", f["stories_actives"] == 2 and f["stories_le"] is not None)

with database.connexion_db() as db:
    db.execute("UPDATE comptes_instagram SET prive = TRUE, derniere_story = now() - interval '40 hours' WHERE id = %s", [c])
alertes.evaluer()
ok("compte privé : pas d'alerte story", notifs() == [])

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
