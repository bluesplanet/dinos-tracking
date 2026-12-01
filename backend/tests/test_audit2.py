# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_audit2.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Vérifie les corrections d'AUDIT.md (points 15 à 27).
import base64
import os
import socket
import sys
import time
import types

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from fastapi import HTTPException
from fastapi.testclient import TestClient

import main
from Api import releves
from Api import routes as rt
from Core import pont_socks
from Services import alertes, collecte, donnees, imports, reglages, stats
from Services.liens import lien_publication

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'A1') RETURNING id").fetchone()["id"]
    va = db.execute("INSERT INTO utilisateurs (discord_id, username, nom) VALUES ('302', 'va', 'Va') RETURNING id").fetchone()["id"]
    c1 = db.execute("INSERT INTO comptes_instagram (username, user_id, dernier_releve) VALUES ('ancien.nom', '111', now()) RETURNING id").fetchone()["id"]
    c2 = db.execute("INSERT INTO comptes_instagram (username, user_id) VALUES ('nom.pris', '999') RETURNING id").fetchone()["id"]
    for cid in (c1, c2):
        db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, cid, va])
moi_va = {"id": va, "developpeur": False, "nom": "Va", "username": "va", "serveurs": [{"id": s1, "role": "utilisateur", "groupe_id": None}]}
cl = TestClient(main.app)

# --- 15. Limite sur « Relever » -------------------------------------------------------------------
codes = []
for _ in range(5):
    try:
        rt._limiter_relever(moi_va, complet=True)
        codes.append(200)
    except HTTPException as e:
        codes.append(e.status_code)
ok("15 VA : 4 tournées complètes par heure, la 5e refusée", codes == [200, 200, 200, 200, 429], codes)
dev = {**moi_va, "id": 9999, "developpeur": True}
ok("15 dev : pas de limite", all(rt._limiter_relever(dev, True) is None for _ in range(10)))

# --- 16. Imports : seul celui qui l'a lancé voit l'état ; les vieux sont oubliés -----------------------
imports._imports["abc"] = {"id": "abc", "par_id": 12345, "fini": True, "fini_le": time.monotonic()}
try:
    rt.suivre_import("abc", moi_va)
    ok("16 import d'un autre : invisible", False)
except HTTPException as e:
    ok("16 import d'un autre : invisible", e.status_code == 404)
ok("16 import : visible par son lanceur", rt.suivre_import("abc", {**moi_va, "id": 12345})["id"] == "abc")
imports._imports["vieux"] = {"id": "vieux", "par_id": 1, "fini": True, "fini_le": time.monotonic() - 4000}
imports._oublier_vieux()
ok("16 imports finis depuis plus d'1 h : oubliés", "vieux" not in imports._imports and "abc" in imports._imports)

# --- 17. Pas de doc publique des routes internes --------------------------------------------------------
r = cl.get("/docs")
ok("17 /docs interne : plus de Swagger", "swagger" not in r.text.lower(), r.status_code)
r = cl.get("/openapi.json")
ok("17 /openapi.json interne : plus servi", r.status_code == 404 or "openapi" not in r.text[:200], r.text[:100])
ok("17 doc de l'API V1 : toujours là", cl.get("/dinos-tracking-v1/docs").status_code == 200)

# --- 18. Relais SOCKS protégé par mot de passe ----------------------------------------------------------
tentatives = []
vrai_socket = pont_socks.socks.socksocket


class FauxSocks(vrai_socket):
    def connect(self, adresse):
        tentatives.append(adresse)
        raise OSError("proxy SOCKS de test injoignable")


pont_socks.socks = types.SimpleNamespace(socksocket=FauxSocks, SOCKS5=2)
p = pont_socks.relais("127.0.0.1", 1, "client", "motdepasse")
port = int(p["server"].rsplit(":", 1)[1])


def connect_brut(entete: str) -> str:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(entete.encode())
    rep = s.recv(200).decode()
    s.close()
    return rep.split("\r\n")[0]


ok("18 relais sans mot de passe : 407", "407" in connect_brut("CONNECT instagram.com:443 HTTP/1.1\r\n\r\n"))
mauvais = base64.b64encode(b"relais:faux").decode()
ok("18 relais mauvais mot de passe : 407", "407" in connect_brut(f"CONNECT instagram.com:443 HTTP/1.1\r\nProxy-Authorization: Basic {mauvais}\r\n\r\n"))
bon = base64.b64encode(f"relais:{p['password']}".encode()).decode()
ok("18 relais bon mot de passe : passe au proxy SOCKS", "502" in connect_brut(f"CONNECT instagram.com:443 HTTP/1.1\r\nProxy-Authorization: Basic {bon}\r\n\r\n")
   and tentatives[-1] == ("instagram.com", 443))
p2 = pont_socks.relais("127.0.0.1", 1, "client", "nouveau-mdp")
time.sleep(1.5)  # l'ancien relais s'arrête en moins d'une seconde
try:
    socket.create_connection(("127.0.0.1", port), timeout=2).close()
    ancien_ferme = False
except OSError:
    ancien_ferme = True
ok("18 mot de passe du proxy changé : ancien relais fermé, nouveau relais", ancien_ferme and p2["server"] != p["server"])

# Chrome (Playwright) avec ce relais : il doit s'authentifier tout seul
from playwright.sync_api import sync_playwright

tentatives.clear()
with sync_playwright() as pw:
    navigateur = None
    for canal in ("chrome", "msedge", None):
        try:
            navigateur = pw.chromium.launch(channel=canal, headless=True, proxy=p2)
            break
        except Exception:
            continue
    page = navigateur.new_page()
    try:
        page.goto("https://www.instagram.com/", timeout=8000)
    except Exception:
        pass  # le proxy SOCKS de test est injoignable : la page échoue, c'est normal
    navigateur.close()
ok("18 Chrome passe la protection du relais (identifiant donné par le site)", ("www.instagram.com", 443) in tentatives, tentatives)

# --- 19. Une tâche déjà en file garde sa tournée --------------------------------------------------------
with database.connexion_db() as db:
    db.execute("UPDATE comptes_instagram SET demo = FALSE")
releves.lancer(None, None, "Tournée A", None, automatique=True, compte_ids=[c1])
with database.connexion_db() as db:
    ta = db.execute("SELECT tournee_id FROM file_releves WHERE compte_id = %s", [c1]).fetchone()["tournee_id"]
releves.lancer(None, None, "Tournée B", None, automatique=True, compte_ids=[c1, c2])
with database.connexion_db() as db:
    f = {r["compte_id"]: r["tournee_id"] for r in db.execute("SELECT compte_id, tournee_id FROM file_releves").fetchall()}
ok("19 compte déjà en file : reste dans sa tournée", f[c1] == ta and f[c2] != ta, f)

# --- 20. Compte renommé vers un nom déjà en base ----------------------------------------------------------------
with database.connexion_db() as db:
    compte = db.execute("SELECT * FROM comptes_instagram WHERE id = %s", [c1]).fetchone()
    nom = collecte._nom_libre(db, compte, types.SimpleNamespace(username="nom.pris", pk="111"))
    autre = db.execute("SELECT username FROM comptes_instagram WHERE id = %s", [c2]).fetchone()["username"]
ok("20 renommé vers le nom d'un autre compte : l'autre devient nom~id", nom == "nom.pris" and autre == f"nom.pris~{c2}", (nom, autre))
with database.connexion_db() as db:
    db.execute("UPDATE comptes_instagram SET user_id = '111', username = 'doublon' WHERE id = %s", [c2])
    nom = collecte._nom_libre(db, compte, types.SimpleNamespace(username="doublon", pk="111"))
ok("20 même compte Instagram en double : on garde l'ancien nom", nom == "ancien.nom", nom)

# --- 22, 23, 24, 26 -----------------------------------------------------------------------------------------------
ok("22 réglages inutiles retirés", "jours_inactif" not in reglages.DEFAUTS and "perte_urgente" not in reglages.DEFAUTS)
with database.connexion_db() as db:
    db.execute("DELETE FROM alertes")
alertes.creer_alertes_de_base()
with database.connexion_db() as db:
    pas_de_pub = db.execute("SELECT params FROM alertes WHERE type = 'sans_pub'").fetchone()["params"]
ok("22 alertes de base toujours créées", pas_de_pub == {"jours": 7}, pas_de_pub)
try:
    stats.resume("ancien.nom", 0)
    ok("23 résumé sur 0 jour : plus de division par zéro", True)
except ZeroDivisionError:
    ok("23 résumé sur 0 jour : plus de division par zéro", False)
except Exception:
    ok("23 résumé sur 0 jour : plus de division par zéro", True)  # autre refus éventuel, pas un plantage
ok("23 routes mortes retirées", all(r.path not in ("/api/comptes/{username}/resume", "/api/administration", "/api/suivis/{suivi_id}/proprietaire")
                                    for r in main.app.routes if hasattr(r, "path")))
inv = donnees.inventaire()
roles = {t["table"]: t["role"] for t in inv["tables"]}
ok("24 Data : toutes les tables (dont API et Discord)", roles.get("api_cles", "").startswith("API") and "discord_salons" in roles and "relances_releves" in roles)
ok("26 un seul lien : reel en /reel/, le reste en /p/", lien_publication("A", "reel").endswith("/reel/A/") and lien_publication("B", "photo").endswith("/p/B/"))

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
