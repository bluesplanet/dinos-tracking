# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_collecte_details.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test de la collecte enrichie (base de test, faux client qui renvoie de vrais objets instagrapi).
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from instagrapi.types import Media, User
from Services import collecte, images
from Services.temps import maintenant

images.copier_image = collecte.copier_image = lambda db, cle, url: None


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail})" if detail else ""), flush=True)


etat = {"legende": "Match ce soir #Foot #PSG @kylian avec @club.officiel", "bio": "Bio 1", "vues": 1000, "abonnes": 5000}


class Faux:
    def user_info(self, pk, use_cache=False):
        return self.user_info_by_username("compte_test")

    def user_info_by_username(self, nom, use_cache=False):
        return User(pk="42", username="compte_test", full_name="Compte Test", is_private=False, profile_pic_url="https://x/p.jpg",
                    is_verified=True, media_count=10, follower_count=etat["abonnes"], following_count=10, biography=etat["bio"],
                    external_url="https://site.test", is_business=True, category_name="Sport")

    def user_medias(self, pk, n):
        m = {
            "pk": "777", "id": "777_42", "code": "ABC", "taken_at": maintenant() - timedelta(hours=5), "media_type": 2,
            "product_type": "clips", "thumbnail_url": "https://x/t.jpg", "location": {"pk": 1, "name": "Parc des Princes"},
            "user": {"pk": "42", "username": "compte_test"}, "comment_count": 12, "like_count": 300, "play_count": etat["vues"],
            "caption_text": etat["legende"], "usertags": [{"user": {"pk": "9", "username": "Kylian"}, "x": 0.1, "y": 0.2}],
            "coauthor_producers": [{"pk": "8", "username": "club.officiel"}], "video_duration": 23.5, "resources": [],
            "clips_music_attribution_info": {"artist_name": "Artiste", "song_name": "Chanson", "uses_original_audio": False,
                                             "should_mute_audio": False, "should_mute_audio_reason": "", "audio_id": "1"},
            "is_paid_partnership": False, "sponsor_tags": [], "like_and_view_counts_disabled": False, "comments_disabled": False,
            "accessibility_caption": "Un stade", "image_versions2": {}, "video_url": "https://x/v.mp4",
        }
        return [Media(**m)]


database.vider_base()
with database.connexion_db() as db:
    sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'S') RETURNING id").fetchone()["id"]
    c = db.execute("INSERT INTO comptes_instagram (username) VALUES ('compte_test') RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [sv, c])

print(collecte.relever_compte(Faux(), "compte_test"))
etat.update(legende="Match ce soir #Foot #PSG (légende modifiée)", bio="Bio 2", vues=4000, abonnes=5100)
print(collecte.relever_compte(Faux(), "compte_test"))
collecte.relever_compte(Faux(), "compte_test")  # rien ne change : pas de nouvelle ligne de profil

with database.connexion_db() as db:
    p = db.execute("SELECT * FROM publications WHERE pk = '777'").fetchone()
    ok("hashtags", p["hashtags"] == ["foot", "psg"], p["hashtags"])
    ok("lieu, identifiés, coauteurs", p["lieu"] == "Parc des Princes" and p["identifies"] == ["kylian"] and p["coauteurs"] == ["club.officiel"])
    ok("musique, durée, texte alt", p["musique"] == "Artiste - Chanson" and p["duree_video"] == 23.5 and p["son_original"] is False and p["texte_alternatif"] == "Un stade")
    ok("brut sans liens", p["brut"] and "video_url" not in p["brut"] and "image_versions2" not in p["brut"] and p["brut"]["code"] == "ABC")
    n = db.execute("SELECT count(*) AS n FROM instantanes_publications").fetchone()["n"]
    ok("3 instantanés le même jour", n == 3, n)
    n = db.execute("SELECT count(*) AS n FROM releves_publications").fetchone()["n"]
    ok("relevé du jour toujours unique", n == 1, n)
    n = db.execute("SELECT count(*) AS n FROM instantanes_comptes").fetchone()["n"]
    ok("3 instantanés de compte", n == 3, n)
    h = db.execute("SELECT legende FROM historique_legendes").fetchall()
    ok("ancienne légende gardée", len(h) == 1 and "@kylian" in h[0]["legende"], h)
    h = db.execute("SELECT biographie FROM historique_profils ORDER BY id").fetchall()
    ok("historique du profil (2 versions)", [x["biographie"] for x in h] == ["Bio 1", "Bio 2"], h)
    cpt = db.execute("SELECT categorie, verifie, professionnel, lien_externe FROM comptes_instagram").fetchone()
    ok("profil enrichi", cpt["categorie"] == "Sport" and cpt["verifie"] and cpt["professionnel"], cpt)
