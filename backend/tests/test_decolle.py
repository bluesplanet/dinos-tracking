# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_decolle.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test « Pub qui décolle » (base de test, faux Discord) : détection, une fois, relances, file des relevés, isolation.
import os
import sys
import types

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from Api import releves
from Services import alertes, discord

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})" if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


G1, G2 = "100000000000000001", "100000000000000002"
U1 = "https://discord.com/api/webhooks/111111/" + "a" * 60
envoyes = []


class R:
    def __init__(self, code, js=None):
        self.status_code, self._js, self.ok = code, js or {}, 200 <= code < 300
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._js


discord.requests = types.SimpleNamespace(
    get=lambda url, timeout=None: R(200, {"guild_id": G1, "name": "T", "channel_id": "1"}),
    post=lambda url, params=None, json=None, timeout=None: (envoyes.append((url, json)), R(200))[1],
    RequestException=Exception, Response=object)
discord._tourner_bientot = lambda: None

database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'A1') RETURNING id", [G1]).fetchone()["id"]
    s2 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'A2') RETURNING id", [G2]).fetchone()["id"]
    va = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES ('302', 'sarah', 'Sarah', now()) RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id) VALUES (%s, %s)", [va, s1])
    cx = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES ('demo.voyage', now()) RETURNING id").fetchone()["id"]
    cy = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES ('autre.serveur', now()) RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, cx, va])
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [s2, cy])
    pub = """INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
             VALUES (%s, %s, %s, %s, now() - make_interval(mins => %s), 10, 1, %s, now())"""
    db.execute(pub, ["rapide", cx, "RAPIDE", "reel", 70, 12000])    # 12 k vues en 70 min : décolle
    db.execute(pub, ["lente", cx, "LENTE", "reel", 400, 20000])     # 20 k vues mais en 6 h 40 : non
    db.execute(pub, ["photo", cx, "PHOTO", "carrousel", 60, 50000])  # pas un reel : non
    db.execute(pub, ["ailleurs", cy, "AILL", "reel", 60, 30000])     # suivi sur l'autre serveur : non (alerte du serveur 1)
    ins = "INSERT INTO instantanes_publications (pk, releve_le, age_minutes, likes, commentaires, vues) VALUES (%s, now() - make_interval(mins => %s), %s, 1, 1, %s)"
    db.execute(ins, ["rapide", 20, 50, 10500])  # seuil passé à 50 min
    db.execute(ins, ["lente", 60, 340, 15000])

try:
    alertes.creer({"nom": "X", "type": "decolle", "params": {"vues": 50, "heures": 3}, "roles": ["admin"], "serveur_id": s1})
    ok("réglage hors bornes refusé", False)
except ValueError:
    ok("réglage hors bornes refusé", True)
a = alertes.creer({"nom": "Pub qui décolle", "type": "decolle", "couleur": "#1D9E75", "roles": ["dev", "admin", "va"], "serveur_id": s1,
                   "params": {"vues": 10000, "heures": 3, "delai": 5, "intervalle": 5, "relances": 2}})
discord.enregistrer_salon(s1, "admins", U1)
discord.regler(s1, f"alerte:{a['id']}", True, False, True, None)

alertes.evaluer()
alertes.evaluer()
with database.connexion_db() as db:
    notifs = db.execute("SELECT message, pk FROM notifications").fetchall()
    rel = db.execute("SELECT * FROM relances_releves").fetchall()
ok("une seule notification, pour la pub rapide", [(n["pk"]) for n in notifs] == ["rapide"], notifs)
ok("message : seuil et durée", notifs and notifs[0]["message"] == "@demo.voyage a fait 10 000 vues en 50 min", notifs)
ok("relances programmées (2, dans 5 min)", len(rel) == 1 and rel[0]["total"] == 2 and rel[0]["faites"] == 0 and rel[0]["prochain"] is not None, rel)
ok("pas encore dû", alertes.relances_dues() == [])

# Relances dues
with database.connexion_db() as db:
    db.execute("UPDATE relances_releves SET prochain = now() - interval '1 minute'")
ids = alertes.relances_dues()
ok("1re relance due : le compte", ids == [cx], ids)
ok("lancer() met le compte en file, priorité 8", releves.lancer(None, None, "Pub qui décolle (relance)", None, automatique=True, compte_ids=ids, priorite=8))
with database.connexion_db() as db:
    f = db.execute("SELECT compte_id, priorite FROM file_releves").fetchall()
    r1 = db.execute("SELECT faites, prochain > now() AS plus_tard FROM relances_releves").fetchone()
ok("file des relevés", f == [{"compte_id": cx, "priorite": 8}], f)
ok("prochaine relance dans 5 min", r1["faites"] == 1 and r1["plus_tard"], r1)
with database.connexion_db() as db:
    db.execute("UPDATE relances_releves SET prochain = now() - interval '1 minute'")
alertes.relances_dues()
with database.connexion_db() as db:
    r2 = db.execute("SELECT faites, prochain FROM relances_releves").fetchone()
ok("2e relance : terminé", r2["faites"] == 2 and r2["prochain"] is None, r2)
ok("plus rien de dû", alertes.relances_dues() == [])

# Contrôle : liste, isolée par serveur
ok("liste « en cours » du serveur 1", [x["pk"] for x in alertes.relances([s1])] == ["rapide"])
ok("rien pour le serveur 2", alertes.relances([s2]) == [])

# Discord
discord.tourner()
while discord._envoyer_suivant():
    pass
emb = [e for _, m in envoyes for e in m["embeds"]]
ok("Discord : titre, lien du reel, relances", len(emb) == 1 and emb[0]["title"] == "Pub qui décolle · @demo.voyage"
   and emb[0]["url"].endswith("/reel/RAPIDE/") and "toutes les 5 min" in emb[0]["description"], emb)
ok("Discord : VA mentionné", envoyes and envoyes[0][1]["allowed_mentions"]["users"] == ["302"], envoyes[:1])

# Alerte coupée : les relances s'arrêtent
with database.connexion_db() as db:
    db.execute("UPDATE relances_releves SET prochain = now() - interval '1 minute', faites = 0")
alertes.modifier(a["id"], {"actif": False})
ok("alerte coupée : plus de relance", alertes.relances_dues() == [])

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
