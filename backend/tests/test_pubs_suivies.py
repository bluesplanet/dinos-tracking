# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_pubs_suivies.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test « Pubs suivies » (base de test, faux Discord, faux Instagram) : ajout, doublons, places, âge, droits,
# relevés programmés à 1 h / 3 h / 24 h, « décolle » + relances, fin et bilan, arrêt, messages Discord (lien, état,
# @everyone du bilan seulement), nuage de points, métriques du compte, réglage « relire N jours », file du Moniteur.
import os
import sys
import types
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from Services import discord, metriques, pubs_suivies, reglages
from Services.suivi import Contexte
from Services.temps import fuseau, maintenant

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})" if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


G1 = "100000000000000001"
U1 = "https://discord.com/api/webhooks/111111/" + "a" * 60


class R:
    def __init__(self, code, js=None):
        self.status_code, self._js, self.ok = code, js or {}, 200 <= code < 300
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._js


discord.requests = types.SimpleNamespace(
    get=lambda url, timeout=None: R(200, {"guild_id": G1, "name": "T", "channel_id": "1"}),
    post=lambda url, params=None, json=None, timeout=None: R(200),
    RequestException=Exception, Response=object)
discord._tourner_bientot = lambda: None

database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'A1') RETURNING id", [G1]).fetchone()["id"]
    va = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES ('302', 'sarah', 'Sarah', now()) RETURNING id").fetchone()["id"]
    autre = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES ('303', 'paul', 'Paul', now()) RETURNING id").fetchone()["id"]
    tl = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES ('304', 'sami', 'Sami', now()) RETURNING id").fetchone()["id"]
    g = db.execute("INSERT INTO groupes (serveur_id, nom) VALUES (%s, 'Équipe') RETURNING id", [s1]).fetchone()["id"]
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, groupe_id) VALUES (%s, %s, %s)", [va, s1, g])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id) VALUES (%s, %s)", [autre, s1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role, groupe_id) VALUES (%s, %s, 'tl', %s)", [tl, s1, g])
    cx = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES ('lea.pub', now()) RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, cx, va])
    pub = """INSERT INTO publications (pk, compte_id, code, type, publie_le, legende, likes, commentaires, vues, maj_le,
                                       longueur_legende, hashtags, duree_video)
             VALUES (%s, %s, %s, %s, now() - make_interval(mins => %s), %s, %s, 5, %s, now(), %s, %s, %s)"""
    # Historique : 30 reels « posés » (7 à 60 jours), les jeudis 20 h font 3× plus
    for k in range(30):
        jours = 8 + k * 2
        quand = maintenant() - timedelta(days=jours)
        jeudi = quand.astimezone(fuseau()).weekday() == 3  # jour dans le fuseau du site
        db.execute(pub, [f"h{k}", cx, f"H{k}", "reel", jours * 1440, "Court", 100, 9000 if jeudi else 3000,
                         20, ["a", "b"], 20.0])
    db.execute(pub, ["neuve", cx, "NEUVE", "reel", 30, "Nouveau spot à Lyon\nsuite", 50, 800, 25, [], 18.0])
    db.execute(pub, ["vieille", cx, "VIEILLE", "reel", 8 * 60, "Ancienne", 50, 900, 10, [], 12.0])
    for k in range(4):
        db.execute(pub, [f"n{k}", cx, f"N{k}", "reel", 60 + k, "Autre", 50, 700, 10, [], 12.0])
    db.execute("INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes) VALUES (%s, current_date - 8, now() - interval '8 days', 1000), (%s, current_date, now(), 1100)",
               [cx, cx])

moi_va = {"id": va, "nom": "Sarah", "username": "sarah", "developpeur": False,
          "serveurs": [{"id": s1, "role": "utilisateur", "groupe_id": g}]}
moi_autre = {"id": autre, "nom": "Paul", "username": "paul", "developpeur": False,
             "serveurs": [{"id": s1, "role": "utilisateur", "groupe_id": None}]}
moi_tl = {"id": tl, "nom": "Sami", "username": "sami", "developpeur": False,
          "serveurs": [{"id": s1, "role": "tl", "groupe_id": g}]}
ctx_va = Contexte(utilisateur_id=va, serveurs=[s1], developpeur=False)
ctx_autre = Contexte(utilisateur_id=autre, serveurs=[s1], developpeur=False)
ctx_tl = Contexte(utilisateur_id=tl, serveurs=[s1], developpeur=False)

reglages.ecrire({"pubs_suivies": {**pubs_suivies.reglage(), "places_va": 2, "seuil_vues": 1000, "seuil_heures": 3,
                                  "relance_heures": 3, "relances_max": 2}})
discord.enregistrer_salon(s1, "admins", U1)
discord.regler(s1, "pub_suivie", True, False, True, None,
               {"proprietaire": True, "tl": True, "admins": False, "roles": [], "everyone": True})

# --- Ajout, droits, doublons, âge, places
r1 = pubs_suivies.ajouter(moi_va, ctx_va, pk="neuve")
ok("suivi lancé par le VA", r1.get("id"))
try:
    pubs_suivies.ajouter(moi_va, ctx_va, pk="neuve")
    ok("doublon refusé", False)
except ValueError as e:
    ok("doublon refusé", "déjà suivie" in str(e), str(e))
try:
    pubs_suivies.ajouter(moi_autre, ctx_autre, pk="n0")
    ok("un autre VA ne suit pas les pubs d'un compte qui n'est pas à lui", False)
except PermissionError:
    ok("un autre VA ne suit pas les pubs d'un compte qui n'est pas à lui", True)
try:
    pubs_suivies.ajouter(moi_va, ctx_va, pk="vieille")
    ok("pub de plus de 6 h refusée", False)
except ValueError as e:
    ok("pub de plus de 6 h refusée", "trop tard" in str(e), str(e))
pubs_suivies.ajouter(moi_va, ctx_va, pk="n0")
try:
    pubs_suivies.ajouter(moi_va, ctx_va, pk="n1")
    ok("places du VA respectées (2)", False)
except ValueError as e:
    ok("places du VA respectées (2)", "places sont prises" in str(e), str(e))
r_tl = pubs_suivies.ajouter(moi_tl, ctx_tl, pk="n1")
ok("le TL peut suivre une pub d'un compte de son équipe", r_tl.get("id"))
with database.connexion_db() as db:
    db.execute("UPDATE publications SET code = 'CxN2abcdEF1' WHERE pk = 'n2'")
try:
    pubs_suivies.ajouter(moi_va, ctx_va, lien="https://www.instagram.com/reel/CxN2abcdEF1/")
    ok("lien d'une pub connue reconnu (puis places pleines)", False)
except ValueError as e:
    ok("lien d'une pub connue reconnu (puis places pleines)", "places" in str(e), str(e))
ok("code tiré d'un lien", pubs_suivies.code_du_lien("https://www.instagram.com/lea.pub/reel/ABC_def-12/?igsh=x") == "ABC_def-12")
ok("lien non Instagram refusé", pubs_suivies.code_du_lien("https://exemple.fr/x y") is None)

# --- Relevés programmés : départ tout de suite, puis 1 h, 3 h, 24 h
ok("une pub est due tout de suite (relevé de départ)", pubs_suivies.dues())
p = pubs_suivies.prendre(7)
while p and p["pk"] != "neuve":
    pubs_suivies.rendre(p)
    with database.connexion_db() as db:
        db.execute("UPDATE pubs_suivies SET prochain = now() + interval '1 hour' WHERE id = %s", [p["id"]])
    p = pubs_suivies.prendre(7)
ok("réservée par le relecteur 7", p and p["reserve_par"] == 7 and p["username"] == "lea.pub")
ok("pas deux relecteurs sur la même pub", pubs_suivies.prendre(8) is None or pubs_suivies.prendre(8)["pk"] != "neuve")
pubs_suivies.apres_releve(p, {"vues": 800, "likes": 50, "commentaires": 5, "age_minutes": 30})
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'neuve'").fetchone()
ok("prochain relevé calé sur 1 h après la publication", s["prochain_type"] == "point"
   and abs((s["prochain"] - (s["publie_le"] + timedelta(minutes=60))).total_seconds()) < 2, s["prochain"])
ok("pas encore « décolle »", s["decolle_le"] is None)

# 1 h : 1 500 vues >= seuil 1 000 en moins de 3 h -> décolle, relance prévue, message « continue »
s = {**s, "reserve_par": 7}
pubs_suivies.apres_releve(s, {"vues": 1500, "likes": 80, "commentaires": 9, "age_minutes": 62})
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'neuve'").fetchone()
    msgs = db.execute("SELECT contenu FROM discord_file ORDER BY id").fetchall()
ok("« décolle » noté", s["decolle_le"] is not None)
ok("après décolle : point 3 h avant la relance (le plus proche d'abord)", s["prochain_type"] in ("point", "relance"))
ok("un message « décolle »", len(msgs) == 1, len(msgs))
m = msgs[0]["contenu"] if msgs else {}
e = (m.get("embeds") or [{}])[0]
ok("le nom du compte est le lien de la pub", e.get("url", "").endswith("/reel/NEUVE/") and e.get("title", "").startswith("@lea.pub"), e)
ok("le message dit que le suivi continue", "continue" in e.get("description", ""), e.get("description"))
ok("VA et TL mentionnés", set(m.get("allowed_mentions", {}).get("users", [])) == {"302", "304"}, m.get("allowed_mentions"))
ok("pas de @everyone sur « décolle »", "everyone" not in m.get("allowed_mentions", {}).get("parse", []))

# Un 2e passage ne renvoie pas « décolle »
pubs_suivies.apres_releve({**s, "reserve_par": 7}, {"vues": 2500, "likes": 90, "commentaires": 9, "age_minutes": 182})
with database.connexion_db() as db:
    n_decolle = db.execute("SELECT count(*) AS n FROM discord_file").fetchone()["n"]
ok("« décolle » envoyé une seule fois", n_decolle == 1, n_decolle)

# Fin : plus rien de prévu avant la fin du suivi -> bilan avec @everyone
with database.connexion_db() as db:
    db.execute("UPDATE pubs_suivies SET fin_prevue = now() + interval '1 minute', relances_faites = 2 WHERE pk = 'neuve'")
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'neuve'").fetchone()
pubs_suivies.apres_releve({**s, "prochain_type": "point"}, {"vues": 3000, "likes": 99, "commentaires": 9, "age_minutes": 200})
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'neuve'").fetchone()
    dernier = db.execute("SELECT contenu FROM discord_file ORDER BY id DESC LIMIT 1").fetchone()["contenu"]
ok("suivi terminé", s["etat"] == "termine" and s["prochain"] is None)
ok("bilan : « Suivi terminé » avec le lien", (dernier["embeds"][0]["title"]).startswith("Suivi terminé")
   and dernier["embeds"][0]["url"].endswith("/reel/NEUVE/"))
ok("bilan : @everyone (coché pour ce message)", dernier.get("content", "").startswith("@everyone")
   and "everyone" in dernier["allowed_mentions"]["parse"], dernier.get("content"))

# Place libérée -> un nouveau suivi est possible
ok("place libérée après la fin", pubs_suivies.ajouter(moi_va, ctx_va, pk="n2").get("id"))

# Arrêt à la main : message « arrêté » sans mention, place libérée
with database.connexion_db() as db:
    id_n2 = db.execute("SELECT id FROM pubs_suivies WHERE pk = 'n2' AND etat = 'actif'").fetchone()["id"]
try:
    pubs_suivies.arreter(id_n2, moi_autre, ctx_autre)
    ok("un autre VA ne peut pas arrêter le suivi", False)
except PermissionError:
    ok("un autre VA ne peut pas arrêter le suivi", True)
pubs_suivies.arreter(id_n2, moi_tl, ctx_tl)
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE id = %s", [id_n2]).fetchone()
    dernier = db.execute("SELECT contenu FROM discord_file ORDER BY id DESC LIMIT 1").fetchone()["contenu"]
ok("arrêt par le TL noté", s["etat"] == "arrete" and s["arrete_par"] == "Sami")
ok("message « arrêté » avec qui", dernier["embeds"][0]["title"].startswith("Suivi arrêté") and "Sami" in dernier["embeds"][0]["description"])
ok("pas de mention sur un arrêt", not dernier["allowed_mentions"]["users"] and "content" not in dernier)

# Pub introuvable (supprimée) : suivi terminé tout de suite
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'n0' AND etat = 'actif'").fetchone()
pubs_suivies.apres_releve(s, None, "publication introuvable", introuvable=True)
with database.connexion_db() as db:
    s = db.execute("SELECT etat, arrete_par FROM pubs_suivies WHERE pk = 'n0'").fetchone()
ok("pub supprimée : suivi terminé", s["etat"] == "termine" and "supprimée" in s["arrete_par"], s)

# Erreurs passagères : nouvel essai, puis abandon après 3
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'n1' AND etat = 'actif'").fetchone()
for k in range(3):
    pubs_suivies.apres_releve(s, None, "Timeout")
    with database.connexion_db() as db:
        s = db.execute("SELECT * FROM pubs_suivies WHERE pk = 'n1' ORDER BY id DESC LIMIT 1").fetchone()
ok("3 relevés ratés : suivi arrêté", s["etat"] == "termine" and s["erreurs"] == 3, s["etat"])

# Relecteur arrêté : sa pub est rendue
r3 = pubs_suivies.ajouter(moi_va, ctx_va, pk="n3")
p3 = pubs_suivies.prendre(9)
pubs_suivies.liberer_orphelines([1, 2])
with database.connexion_db() as db:
    ok("pub d'un relecteur arrêté rendue à la file", db.execute("SELECT reserve_par FROM pubs_suivies WHERE id = %s",
                                                                 [r3["id"]]).fetchone()["reserve_par"] is None)

# --- Points mesurés / estimés, nuage, métriques
with database.connexion_db() as db:
    ins = "INSERT INTO instantanes_publications (pk, releve_le, age_minutes, likes, commentaires, vues) VALUES ('neuve', now() - make_interval(mins => %s), %s, 1, 1, %s)"
    db.execute(ins, [5, 61, 1500])
    db.execute(ins, [4, 182, 2500])
    m_ = pubs_suivies.mesures(db, "neuve", None)
ok("point 1 h mesuré", m_["60"]["mesure"] and m_["60"]["vues"] == 1500, m_)
ok("point 24 h absent (pas encore relevé)", m_["1440"]["vues"] is None, m_)

met = metriques.calculer("lea.pub", ctx_va)
ok("métriques : habitude d'un reel calculée", met["habitude"] and 2500 <= met["habitude"] <= 9000, met["habitude"])
ok("métriques : nuage = seulement les reels suivis", {x["pk"] for x in met["nuage"]} <= {"neuve", "n0", "n1", "n2", "n3"}
   and any(x["pk"] == "neuve" for x in met["nuage"]))
point = next(x for x in met["nuage"] if x["pk"] == "neuve")
ok("métriques : chaque point a son lien, son jour et son heure", point["lien"].endswith("/reel/NEUVE/") and 0 <= point["jour"] <= 6)
a = met["analyse"]
ok("analyse dès l'ajout (30 reels posés)", a and a["pubs_analysees"] >= 25, a and a["pubs_analysees"])
jeudi = next(j for j in a["jours"] if j["jour"] == "Jeu")
ok("jour prometteur : jeudi au-dessus de l'habitude", jeudi["ratio"] and jeudi["ratio"] > 1.5, jeudi)
ok("pas de chiffre sans assez de pubs", all(j["ratio"] is None for j in a["jours"] if j["n"] < 3))
ok("abonnés gagnés sur 7 jours", met["tendance"]["abonnes_7j"] == 100, met["tendance"])
ok("meilleures pubs : jour, semaine, mois (4 au plus)", all(len(met["meilleures"][k]) <= 4 for k in ("jour", "semaine", "mois"))
   and met["meilleures"]["semaine"])
court = metriques.calculer("lea.pub", ctx_va, court=True)
ok("mode court (fiche) : seulement les chiffres du haut", set(court) == {"username", "habitude", "tendance"} and court["tendance"]["abonnes_7j"] == 100)
ok("à faire : liste", isinstance(met["a_faire"], list))

# --- Réglage « relire N jours » et plafond par relecteur présents
ok("réglage relire_jours (14 par défaut)", reglages.DEFAUTS["relire_jours"] == 14)
ok("réglage releves_max_jour (300 par défaut)", reglages.DEFAUTS["releves_max_jour"] == 300)

# --- Moniteur > File : les pubs prévues apparaissent heure par heure
from fastapi.testclient import TestClient  # noqa: E402
from Api import auth  # noqa: E402
from Api.config import DISCORD_DEVELOPPEURS  # noqa: E402
import main  # noqa: E402

DISCORD_DEVELOPPEURS.add("999")
auth._infos_discord = lambda tok, ip=None: ({"discord": {"id": "999", "username": "dev", "global_name": "Dev"},
                                    "guilds": [{"id": G1, "name": "A1"}]}, True)
client = TestClient(main.app)
rep = client.get("/api/moniteur/file", headers={"Authorization": "Bearer x"})
ok("Moniteur > File répond", rep.status_code == 200, rep.text[:200])
d = rep.json()
ok("File : 25 heures et les pubs prévues comptées", len(d["heures"]) == 25 and sum(h["pubs"] for h in d["heures"]) >= 1,
   sum(h["pubs"] for h in d["heures"]))
rep = client.get("/api/comptes/lea.pub/metriques", headers={"Authorization": "Bearer x"})
ok("route des métriques", rep.status_code == 200 and rep.json()["username"] == "lea.pub", rep.status_code)
rep = client.post("/api/pubs-suivies", json={}, headers={"Authorization": "Bearer x"})
ok("suivi sans pub : refus clair", rep.status_code == 422)
rep = client.put("/api/controle/pubs-suivies", json={**pubs_suivies.reglage(), "places_va": 0},
                 headers={"Authorization": "Bearer x"})
ok("réglage hors bornes refusé", rep.status_code == 422)

# --- Moniteur > File / Programmés / Auto, et retirer un élément
with database.connexion_db() as db:
    db.execute("INSERT INTO file_releves (compte_id, priorite) VALUES (%s, 0) ON CONFLICT DO NOTHING", [cx])
    alerte_id = db.execute("""INSERT INTO alertes (nom, type, params, couleur, roles, cible, actif, serveur_id)
                              VALUES ('Décolle', 'decolle', '{}', '#1D9E75', '{admin}', '{"type": "tous"}', TRUE, %s) RETURNING id""",
                           [s1]).fetchone()["id"]
    rel_id = db.execute("""INSERT INTO relances_releves (alerte_id, pk, compte_id, vues_depart, minutes_depart, prochain, total, intervalle)
                           VALUES (%s, 'n3', %s, 100, 60, now() + interval '30 minutes', 6, 30) RETURNING id""", [alerte_id, cx]).fetchone()["id"]
    prog_id = db.execute("""INSERT INTO releves_programmes (serveur_id, compte_ids, quand) VALUES (%s, %s, now() + interval '2 hours')
                            RETURNING id""", [s1, [cx]]).fetchone()["id"]
rep = client.get("/api/moniteur/listes", headers={"Authorization": "Bearer x"})
L = rep.json()
ok("listes : le compte en file, avec son VA", rep.status_code == 200 and any(x["username"] == "lea.pub" and x["va"] and x["va"]["nom"] == "Sarah" for x in L["file"]), L.get("file"))
ok("listes : relevé programmé (API) visible", any(a["id"] == prog_id for a in L["programmes"]["api"]))
ok("listes : relance et pubs suivies dans « Auto »", any(r["id"] == rel_id for r in L["auto"]["relances"]) and isinstance(L["auto"]["pubs"], list))
ok("retirer de la file", client.delete(f"/api/moniteur/file/{cx}", headers={"Authorization": "Bearer x"}).status_code == 200)
ok("retirer 2 fois : refus clair", client.delete(f"/api/moniteur/file/{cx}", headers={"Authorization": "Bearer x"}).status_code == 409)
ok("arrêter une relance", client.delete(f"/api/moniteur/relances/{rel_id}", headers={"Authorization": "Bearer x"}).status_code == 200)
ok("annuler un relevé programmé", client.delete(f"/api/moniteur/programmes/{prog_id}", headers={"Authorization": "Bearer x"}).status_code == 200)
with database.connexion_db() as db:
    ok("relance arrêtée et programme annulé en base",
       db.execute("SELECT prochain FROM relances_releves WHERE id = %s", [rel_id]).fetchone()["prochain"] is None
       and db.execute("SELECT etat FROM releves_programmes WHERE id = %s", [prog_id]).fetchone()["etat"] == "annule")
    db.execute("INSERT INTO file_releves (compte_id, priorite) VALUES (%s, 0) ON CONFLICT DO NOTHING", [cx])
    autre_sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('100000000000000009', 'Autre') RETURNING id").fetchone()["id"]
    ad = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES ('305', 'zoe', 'Zoé', now()) RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [ad, autre_sv])
auth._infos_discord = lambda tok, ip=None: ({"discord": {"id": "305", "username": "zoe", "global_name": "Zoé"},
                                    "guilds": [{"id": "100000000000000009", "name": "Autre"}]}, True)
auth._cache_tokens.clear()
rep = client.get("/api/moniteur/listes", headers={"Authorization": "Bearer y"})
ok("admin d'un autre serveur : ne voit pas le compte en détail", rep.status_code == 200 and not rep.json()["file"] and rep.json()["file_autres"] >= 1, rep.text[:200])
ok("admin d'un autre serveur : ne peut pas le retirer", client.delete(f"/api/moniteur/file/{cx}", headers={"Authorization": "Bearer y"}).status_code == 403)

print("TOUT EST OK" if not ECHECS else f"IL Y A DES ECHECS : {len(ECHECS)}")
