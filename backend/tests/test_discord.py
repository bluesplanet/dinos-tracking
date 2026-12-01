# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_discord.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test des intégrations Discord (base de test, faux Discord) : isolation des serveurs, mentions, une seule fois.
import os
import sys
import types
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from fastapi import HTTPException
from Api import routes_gestion as rg
from Services import alertes, discord
from Services.temps import fuseau, maintenant

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})" if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


# --- Faux Discord ------------------------------------------------------------
G1, G2 = "100000000000000001", "100000000000000002"
U1 = "https://discord.com/api/webhooks/111111/" + "a" * 60
U2 = "https://discord.com/api/webhooks/222222/" + "b" * 60
U3 = "https://discord.com/api/webhooks/333333/" + "c" * 60
HOOKS = {U1: G1, U2: G2, U3: G2}
envoyes: list[tuple[str, dict]] = []


class R:
    def __init__(self, code, js=None):
        self.status_code, self._js, self.ok = code, js or {}, 200 <= code < 300
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._js


def faux_get(url, timeout=None):
    g = HOOKS.get(url.rstrip("/"))
    return R(200, {"guild_id": g, "name": "Tracking", "channel_id": "999"}) if g else R(404)


def faux_post(url, params=None, json=None, timeout=None):
    envoyes.append((url, json))
    return R(200, {})


discord.requests = types.SimpleNamespace(get=faux_get, post=faux_post, RequestException=Exception, Response=object)


def vider_file():
    while discord._envoyer_suivant():
        pass


def tour():
    alertes.evaluer()
    discord.tourner()
    vider_file()


def messages(url):
    return [m for u, m in envoyes if u == url]


def titres(url):
    return [e["title"] for m in messages(url) for e in m["embeds"]]


def mentions(url):
    return {x for m in messages(url) for x in m["allowed_mentions"]["users"]}


# --- Données ------------------------------------------------------------------
database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'Agence 1') RETURNING id", [G1]).fetchone()["id"]
    s2 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'Agence 2') RETURNING id", [G2]).fetchone()["id"]
    u = {}
    for nom, did in (("admin1", "301"), ("va1", "302"), ("va2", "303"), ("admin2", "304"), ("va3", "305")):
        u[nom] = db.execute("INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion) VALUES (%s, %s, %s, now()) RETURNING id",
                            [did, nom, nom.upper()]).fetchone()["id"]
    for nom, sv, role in (("admin1", s1, "admin"), ("va1", s1, "utilisateur"), ("admin2", s2, "admin"), ("va2", s2, "utilisateur"),
                          ("va3", s2, "utilisateur")):
        db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, %s)", [u[nom], sv, role])
    c = {}
    for nom in ("compte.x", "compte.y", "lea.fit", "dinos.mia"):
        c[nom] = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES (%s, now()) RETURNING id", [nom]).fetchone()["id"]
    for compte, sv, va in (("compte.x", s1, "va1"), ("compte.x", s2, "va2"), ("compte.y", s2, "va2"), ("lea.fit", s1, "va1"),
                           ("dinos.mia", s1, "va1")):
        db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [sv, c[compte], u[va]])
    db.execute("UPDATE comptes_instagram SET derniere_erreur = 'bloqué' WHERE username = 'compte.x'")
    # Une publication ancienne pour tout le monde (les comptes « sans pub » restent sans pub récente)
    for nom, cid in c.items():
        db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                      VALUES (%s, %s, %s, 'reel', now() - interval '10 days', 10, 1, 100, now())""", [f"vieux{cid}", cid, f"C{cid}"])

alertes.creer_alertes_de_base()  # « Pas de pub » etc. pour tous les serveurs
with database.connexion_db() as db:
    db.execute("DELETE FROM alertes")
a_glob = alertes.creer({"nom": "Pas de pub", "type": "sans_pub", "params": {"jours": 3}, "roles": ["dev", "admin", "va"]})
a_s1 = alertes.creer({"nom": "Relevé raté", "type": "releve_rate", "roles": ["dev", "admin"], "serveur_id": s1})
a_min = alertes.creer({"nom": "Comptes minimum", "type": "va_min", "params": {"minimum": 3}, "roles": ["dev", "admin", "va"], "serveur_id": s2})
with database.connexion_db() as db:  # l'alerte « texte » est créée avant l'ajout du compte lea.fit
    db.execute("UPDATE suivis SET ajoute_le = now() + interval '1 second' WHERE compte_id = ANY(%s)", [[c["lea.fit"], c["dinos.mia"]]])
a_txt = alertes.creer({"nom": "Texte requis", "type": "texte_requis", "roles": ["dev", "admin"], "serveur_id": s1,
                       "params": {"textes": ["Dinos", ".agency"], "mode": "un", "champs": ["username", "biographie"]}})

# --- Salons : isolation -------------------------------------------------------------
try:
    discord.enregistrer_salon(s1, "admins", U2)
    ok("webhook d'un autre serveur Discord refusé", False)
except ValueError as e:
    ok("webhook d'un autre serveur Discord refusé", "autre serveur" in str(e))
try:
    discord.enregistrer_salon(s1, "admins", "https://evil.example/api/webhooks/1/" + "x" * 30)
    ok("adresse qui n'est pas Discord refusée", False)
except ValueError:
    ok("adresse qui n'est pas Discord refusée", True)
e1 = discord.enregistrer_salon(s1, "admins", U1)
discord.enregistrer_salon(s2, "admins", U2)
e2 = discord.enregistrer_salon(s2, "utilisateurs", U3)
ok("adresse jamais renvoyée", "url" not in str(e1["salons"]["admins"]) and U1 not in str(e1) and e1["salons"]["admins"]["fin"] == U1[-4:])
with database.connexion_db() as db:
    brut = db.execute("SELECT url FROM discord_salons WHERE serveur_id = %s", [s1]).fetchone()["url"]
ok("adresse chiffrée en base", brut != U1 and "discord.com" not in brut)

# Droits : un admin de S1 ne touche pas S2
moi_a1 = {"id": u["admin1"], "developpeur": False, "nom": "A1", "username": "admin1", "serveurs": [{"id": s1, "role": "admin", "groupe_id": None, "nom": "Agence 1", "guild_id": G1}]}
try:
    rg.integrations_serveur(s2, moi_a1)
    ok("admin de S1 refusé sur S2", False)
except HTTPException as e:
    ok("admin de S1 refusé sur S2", e.status_code == 403)
ok("admin de S1 voit S1", "salons" in rg.integrations_serveur(s1, moi_a1))
ok("liste des serveurs de l'admin S1", [x["id"] for x in rg.integrations(moi_a1)] == [s1])
try:
    discord.regler(s2, f"alerte:{a_s1['id']}", True, False, False, None)
    ok("alerte de S1 non réglable sur S2", False)
except PermissionError:
    ok("alerte de S1 non réglable sur S2", True)

# Routage
discord.regler(s1, f"alerte:{a_glob['id']}", True, False, True, None)
discord.regler(s1, f"alerte:{a_s1['id']}", True, False, False, None)
discord.regler(s1, f"alerte:{a_txt['id']}", True, False, False, None)
discord.regler(s2, f"alerte:{a_glob['id']}", False, True, True, None)
discord.regler(s2, f"alerte:{a_min['id']}", True, False, True, None)
# Même l'alerte de S1 « Relevé raté » touche compte.x, suivi aussi sur S2 : S2 ne doit rien en recevoir

# --- 1er tour ------------------------------------------------------------------------
tour()
t1, t2, t3 = titres(U1), titres(U2), titres(U3)
print("S1 admins :", t1)
print("S2 admins :", t2)
print("S2 utilisateurs :", t3)
ok("S1 : pas de pub des comptes de S1", sum("Pas de pub" in x for x in t1) == 3 and not any("compte.y" in x for x in t1))
ok("S1 : relevé raté de compte.x", any("Relevé raté · @compte.x" in x for x in t1))
ok("S1 : lea.fit sans le texte requis", any("Texte requis · @lea.fit" in x for x in t1) and not any("dinos.mia" in x and "Texte" in x for x in t1))
ok("S1 : rien de S2 (comptes minimum)", not any("minimum" in x.lower() for x in t1))
ok("S1 : mention seulement du VA de S1", mentions(U1) == {"302"}, mentions(U1))
ok("S2 admins : comptes minimum de va2 et va3", sorted(x for x in t2 if "minimum" in x) == ["Comptes minimum · VA2", "Comptes minimum · VA3"], t2)
ok("S2 admins : pas de relevé raté (alerte de S1)", not any("Relevé raté" in x for x in t2 + t3))
ok("S2 utilisateurs : pas de pub x et y", sorted(t3) == ["Pas de pub · @compte.x", "Pas de pub · @compte.y"], t3)
ok("S2 utilisateurs : mention seulement de va2", mentions(U3) == {"303"}, mentions(U3))
ok("aucune mention @everyone / rôle", all(m["allowed_mentions"]["parse"] == [] for _, m in envoyes))
ok("VA de compte.x sur S2 = VA2 (pied de carte)", any(e.get("footer", {}).get("text") == "VA : VA2" for m in messages(U3) for e in m["embeds"]))

# --- Une seule fois -------------------------------------------------------------------
n = len(envoyes)
with database.connexion_db() as db:
    db.execute("UPDATE notifications SET discord_traite = FALSE")
tour()
ok("pas de doublon au tour suivant", len(envoyes) == n, len(envoyes) - n)

# Salon admins de S2 coché plus tard pour « Pas de pub » : les problèmes en cours y partent, une fois
import time
n = len(envoyes)
discord.regler(s2, f"alerte:{a_glob['id']}", True, True, True, None)
time.sleep(1.5)
tour()
time.sleep(0.5)
vider_file()
nouveaux = sorted((u_, e["title"]) for u_, m in envoyes[n:] for e in m["embeds"])
ok("coché plus tard : problèmes en cours envoyés au nouveau salon seulement",
   nouveaux == [(U2, "Pas de pub · @compte.x"), (U2, "Pas de pub · @compte.y")], nouveaux)

# Réglé puis revient : repart
with database.connexion_db() as db:
    db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                  VALUES ('neuf', %s, 'NEUF', 'reel', now() - interval '1 hour', 10, 1, 100, now())""", [c["compte.y"]])
tour()
with database.connexion_db() as db:
    db.execute("DELETE FROM publications WHERE pk = 'neuf'")
n = len(envoyes)
tour()
nouveaux = [e["title"] for u_, m in envoyes[n:] for e in m["embeds"]]
ok("réglé puis revenu : envoyé de nouveau, une fois par salon", sorted(nouveaux) == ["Pas de pub · @compte.y"] * 2, nouveaux)

# --- Cloche : notifications sur une personne, par serveur -----------------------------------
moi_va2 = {"id": u["va2"], "developpeur": False, "serveurs": [{"id": s2, "role": "utilisateur", "groupe_id": None}]}
moi_a1b = {"id": u["admin1"], "developpeur": False, "serveurs": [{"id": s1, "role": "admin", "groupe_id": None}]}
n_va2 = [x["message"] for x in alertes.notifications(moi_va2)]
n_a1 = [x["message"] for x in alertes.notifications(moi_a1b)]
ok("cloche VA2 : sa notification comptes minimum", any("VA2 a 2 comptes" in x for x in n_va2), n_va2)
ok("cloche VA2 : pas celle de VA3", not any("VA3" in x for x in n_va2))
ok("cloche admin S1 : rien de S2", not any("minimum" in x for x in n_a1) and not any("compte.y" in x for x in n_a1), n_a1)
ok("cloche admin S1 : texte requis", any("lea.fit" in x and "dinos" in x for x in n_a1), n_a1)

# --- Résumé du soir -----------------------------------------------------------------------
ici = maintenant().astimezone(fuseau())
discord.regler(s1, "resume", True, False, True, {"heure": (ici - timedelta(minutes=5)).strftime("%H:%M")})
n = len(envoyes)
discord.tourner()
vider_file()
discord.tourner()
vider_file()
res = [(u_, m) for u_, m in envoyes[n:]]
ok("résumé envoyé une fois, seulement dans S1", len(res) == 1 and res[0][0] == U1 and res[0][1]["embeds"][0]["title"].startswith("Résumé du"), res)

# --- Hors norme ---------------------------------------------------------------------------------
discord.regler(s2, "hors_norme", False, True, True, {"ratio": 3})
with database.connexion_db() as db:
    for i in range(4):
        db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                      VALUES (%s, %s, %s, 'reel', now() - interval '20 days', 10, 1, 1000, now())""", [f"h{i}", c["compte.y"], f"H{i}"])
    db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                  VALUES ('top', %s, 'TOP', 'reel', now() - interval '5 hours', 10, 1, 9000, now())""", [c["compte.y"]])
n = len(envoyes)
discord.tourner()
vider_file()
discord.tourner()
vider_file()
hn = [(u_, e) for u_, m in envoyes[n:] for e in m["embeds"]]
ok("hors norme : une fois, salon utilisateurs de S2, avec lien", len(hn) == 1 and hn[0][0] == U3 and hn[0][1]["url"].endswith("/reel/TOP/")
   and "9 000" not in hn[0][1]["description"], hn)

# --- Salon supprimé sur Discord -----------------------------------------------------------------
HOOKS.pop(U3)
discord.requests.post = lambda url, params=None, json=None, timeout=None: R(404) if url == U3 else faux_post(url, params, json, timeout)
with database.connexion_db() as db:
    db.execute("INSERT INTO discord_file (serveur_id, salon, contenu) VALUES (%s, 'utilisateurs', '{\"embeds\": []}')", [s2])
vider_file()
e2 = discord.etat(s2)
ok("webhook supprimé : erreur claire, file vidée", "supprimé" in (e2["salons"]["utilisateurs"]["derniere_erreur"] or "")
   and e2["salons"]["utilisateurs"]["en_attente"] == 0)

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
