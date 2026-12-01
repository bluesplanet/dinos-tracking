# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_audit.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Vérifie les corrections d'AUDIT.md (points 1 à 14).
import json
import os
import sys
import threading
import types
from datetime import datetime, timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from fastapi.testclient import TestClient
from instagrapi.exceptions import FeedbackRequired

import main
from Api import releves, serveurs
from Api import routes_gestion as rg
from Core import instagram
from Services import alertes, chiffrement, collecte, discord, images, menage, relecteurs, suivi
from Services.temps import fuseau, maintenant

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'A1') RETURNING id").fetchone()["id"]
    s2 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('2', 'A2') RETURNING id").fetchone()["id"]
    u = {n: db.execute("INSERT INTO utilisateurs (discord_id, username, nom) VALUES (%s, %s, %s) RETURNING id",
                       [d, n, n.title()]).fetchone()["id"] for n, d in (("admin1", "301"), ("va1", "302"), ("admin2", "303"))}
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["admin1"], s1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id) VALUES (%s, %s)", [u["va1"], s1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["admin2"], s2])
    c = {n: db.execute("INSERT INTO comptes_instagram (username) VALUES (%s) RETURNING id", [n]).fetchone()["id"]
         for n in ("mon.compte", "secret.autre")}
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, c["mon.compte"], u["va1"]])
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [s2, c["secret.autre"]])
    p = db.execute("INSERT INTO proxys (nom, hote, port, ip, pays) VALUES ('P1', 'h', 1, '1.2.3.4', 'FR') RETURNING id").fetchone()["id"]
    r1 = db.execute("INSERT INTO relecteurs (username, proxy_id, mot_de_passe) VALUES ('relecteur.secret', %s, %s) RETURNING id",
                    [p, chiffrement.chiffrer("mdp")]).fetchone()["id"]
    t = db.execute("""INSERT INTO historique_releves (debut, fin, lance_par, lance_par_id, total)
                      VALUES (now() - interval '5 min', now(), 'Admin2', %s, 2) RETURNING id""", [u["admin2"]]).fetchone()["id"]
    for cid, ok_ in ((c["mon.compte"], True), (c["secret.autre"], False)):
        db.execute("""INSERT INTO journal_releves (compte_id, relecteur_id, tournee_id, debut, fin, ok, erreur)
                      VALUES (%s, %s, %s, now() - interval '2 min', now() - interval '1 min', %s, %s)""",
                   [cid, r1, t, ok_, None if ok_ else "Erreur"])
    db.execute("INSERT INTO file_releves (compte_id, priorite) VALUES (%s, 0), (%s, 0)", [c["mon.compte"], c["secret.autre"]])

moi = lambda uid, sv, role: {"id": uid, "developpeur": False, "nom": "x", "username": "x", "fuseau": "Europe/Paris",
                             "serveurs": [{"id": sv, "role": role, "groupe_id": None, "groupe_nom": None, "nom": "S", "guild_id": "1"}]}
a1 = moi(u["admin1"], s1, "admin")
dev = {**a1, "developpeur": True, "serveurs": [{**a1["serveurs"][0]}, {"id": s2, "role": "admin", "groupe_id": None, "groupe_nom": None, "nom": "S2", "guild_id": "2"}]}

# --- 1. Moniteur ----------------------------------------------------------------------
m = rg.moniteur(a1)
texte = json.dumps(m, default=str)
ok("1 Moniteur admin : comptes des autres serveurs masqués", "secret.autre" not in texte and "mon.compte" in texte)
ok("1 Moniteur admin : relecteurs anonymes, pas de proxy/IP", "relecteur.secret" not in texte and "1.2.3.4" not in texte and m["proxys"] == [])
ok("1 Moniteur admin : lanceur d'une autre personne masqué", all(x["lance_par"] != "Admin2" for x in m["par_tournee"]))
d = rg.moniteur_direct(a1)
texte = json.dumps(d, default=str)
ok("1 Direct admin : ni relecteur, ni proxy, ni IP", "relecteur.secret" not in texte and "1.2.3.4" not in texte and d["rotations"] == [])
ok("1 Moniteur dev : tout visible", "secret.autre" in json.dumps(rg.moniteur(dev), default=str))

# --- 2. Contrôle ------------------------------------------------------------------------
ctrl = rg.controle((a1, serveurs.contexte(a1, [])))
texte = json.dumps(ctrl, default=str)
ok("2 Contrôle admin : relecteurs anonymes, lanceur masqué", "relecteur.secret" not in texte and "Admin2" not in texte, texte[:300])
ok("2 Contrôle dev : tout visible", "relecteur.secret" in json.dumps(rg.controle((dev, serveurs.contexte(dev, []))), default=str))

# --- 6. Alertes dans Paramètres ------------------------------------------------------------
alertes.creer({"nom": "Alerte du serveur 2", "type": "prive", "roles": ["va", "admin"], "serveur_id": s2})
alertes.creer({"nom": "Alerte globale", "type": "prive", "roles": ["va"]})
noms = [x["nom"] for x in rg.mes_alertes(moi(u["va1"], s1, "utilisateur"))]
ok("6 VA : pas les alertes d'un autre serveur", noms == ["Alerte globale"], noms)

# --- 7. Images ---------------------------------------------------------------------------------
with database.connexion_db() as db:
    db.execute("INSERT INTO images (cle, type, contenu) VALUES ('profil-%s', 'image/png', '\\x00')" % c["mon.compte"])
    db.execute("UPDATE comptes_instagram SET photo = %s WHERE id = %s", [f"profil-{c['mon.compte']}", c["mon.compte"]])
n = images.signer_anciennes()
with database.connexion_db() as db:
    photo = db.execute("SELECT photo FROM comptes_instagram WHERE id = %s", [c["mon.compte"]]).fetchone()["photo"]
cl = TestClient(main.app)
ok("7 images : anciennes clés signées, liens suivis", n == 1 and images.SIGNEE.search(photo) is not None, photo)
ok("7 images : la clé signée marche", cl.get(f"/api/images/{photo}").status_code == 200)
ok("7 images : la clé devinable ne marche plus", cl.get(f"/api/images/profil-{c['mon.compte']}").status_code == 404)
ok("7 images : signature stable", images.cle_signee(f"profil-{c['mon.compte']}") == photo)

# --- 3. Freiné par Instagram -------------------------------------------------------------------------
class Freine:
    def user_info_by_username(self, *a, **k):
        raise FeedbackRequired("feedback_required")
    user_info = user_info_by_username


try:
    collecte.relever_compte(Freine(), "mon.compte")
except FeedbackRequired:
    pass
with database.connexion_db() as db:
    err = db.execute("SELECT derniere_erreur FROM comptes_instagram WHERE id = %s", [c["mon.compte"]]).fetchone()["derniere_erreur"]
ok("3 freiné : le compte n'est pas noté « Relevé raté »", err is None, err)

# --- 4. Pas de pub : compte jamais relevé ------------------------------------------------------------------
with database.connexion_db() as db:
    db.execute("DELETE FROM alertes")
a_pub = alertes.creer({"nom": "Pas de pub", "type": "sans_pub", "params": {"jours": 1}, "roles": ["admin"]})
alertes.evaluer()
with database.connexion_db() as db:
    n0 = db.execute("SELECT count(*) AS n FROM notifications").fetchone()["n"]
    db.execute("UPDATE comptes_instagram SET dernier_releve = now()")
alertes.evaluer()
with database.connexion_db() as db:
    n1 = db.execute("SELECT count(*) AS n FROM notifications").fetchone()["n"]
ok("4 jamais relevé : pas « Pas de pub »", n0 == 0, n0)
ok("4 relevé sans pub : « Pas de pub »", n1 == 2, n1)

# --- 5. Serveur désactivé ---------------------------------------------------------------------------------
with database.connexion_db() as db:
    db.execute("UPDATE serveurs SET actif = FALSE WHERE id = %s", [s2])
    db.execute("UPDATE comptes_instagram SET demo = FALSE")
ok("5 serveur coupé : ses comptes ne sont plus relevés", suivi.comptes_a_relever(None) == ["mon.compte"], suivi.comptes_a_relever(None))
alertes.evaluer()
with database.connexion_db() as db:
    vises = [r["compte_id"] for r in db.execute("SELECT compte_id FROM notifications").fetchall()]
    db.execute("INSERT INTO discord_salons (serveur_id, salon, url) VALUES (%s, 'admins', 'x')", [s2])
    salons = discord._salons_actifs(db)
ok("5 serveur coupé : plus d'alerte sur ses comptes", vises == [c["mon.compte"]], vises)
ok("5 serveur coupé : ses salons Discord ne reçoivent plus rien", s2 not in salons, salons)
with database.connexion_db() as db:
    db.execute("UPDATE serveurs SET actif = TRUE WHERE id = %s", [s2])

# --- 8. Sessions chiffrées, effacées avec le relecteur -----------------------------------------------------
instagram.DOSSIER_SESSIONS.mkdir(exist_ok=True)
chiffre, clair = instagram.fichiers_session("test.audit")
clair.write_text(json.dumps({"authorization_data": {"sessionid": "S3CR3T"}}), encoding="utf-8")
lu = instagram._lire_session("test.audit")
ok("8 ancienne session en clair : lue puis chiffrée", lu["authorization_data"]["sessionid"] == "S3CR3T" and not clair.exists()
   and chiffre.exists() and b"S3CR3T" not in chiffre.read_bytes())
relecteurs.effacer_fichiers("test.audit")
ok("8 suppression du relecteur : session effacée", not chiffre.exists())
try:
    relecteurs.ajouter("../evil", "mdp", None, None, False, None)
    ok("8 nom de relecteur dangereux refusé", False)
except ValueError:
    ok("8 nom de relecteur dangereux refusé", True)

# --- 9. Clé de chiffrement perdue ------------------------------------------------------------------------
sauve = os.environ.pop(chiffrement.NOM_CLE)
chiffrement._fernet = None
try:
    chiffrement.verifier_au_demarrage()
    ok("9 clé perdue + secrets en base : refus (pas de nouvelle clé)", False)
except chiffrement.CleAbsente:
    ok("9 clé perdue + secrets en base : refus (pas de nouvelle clé)", True)
os.environ[chiffrement.NOM_CLE] = sauve
chiffrement._fernet = None
ok("9 clé remise : secrets lisibles", relecteurs.secrets_de(relecteurs.lire(r1))[0] == "mdp")

# --- 10. Pool de connexions -----------------------------------------------------------------------------
erreurs = []


def charge():
    try:
        for _ in range(20):
            with database.connexion_db() as db:
                db.execute("SELECT pg_sleep(0.005)")
    except Exception as e:
        erreurs.append(e)


fils = [threading.Thread(target=charge) for _ in range(40)]
[f.start() for f in fils]
[f.join() for f in fils]
with database.connexion_db() as db:
    ouvertes = db.execute("SELECT count(*) AS n FROM pg_stat_activity WHERE datname = current_database()").fetchone()["n"]
ok("10 pool : 40 fils × 20 requêtes sans erreur", not erreurs, erreurs[:2])
ok("10 pool : connexions plafonnées", ouvertes <= 26, ouvertes)

# --- 11. Ménage ----------------------------------------------------------------------------------------------
with database.connexion_db() as db:
    db.execute("INSERT INTO instantanes_comptes (compte_id, releve_le, abonnes) VALUES (%s, now() - interval '200 days', 1)", [c["mon.compte"]])
    db.execute("INSERT INTO images (cle, type, contenu, maj_le) VALUES ('orpheline', 'image/png', '\\x00', now() - interval '2 days')")
r = menage.faire()
with database.connexion_db() as db:
    reste_vieux = db.execute("SELECT count(*) AS n FROM instantanes_comptes WHERE releve_le < now() - interval '190 days'").fetchone()["n"]
    reste_photo = db.execute("SELECT count(*) AS n FROM images WHERE cle = %s", [photo]).fetchone()["n"]
ok("11 ménage : vieux relevés et images orphelines effacés", reste_vieux == 0 and r["Images inutilisées"] == 1, r)
ok("11 ménage : les images utilisées restent", reste_photo == 1)

# --- 12. Nouvelle pub ------------------------------------------------------------------------------------------
with database.connexion_db() as db:
    db.execute("DELETE FROM alertes")
    db.execute("DELETE FROM instantanes_comptes")
    cid = c["mon.compte"]
    db.execute("INSERT INTO instantanes_comptes (compte_id, releve_le, abonnes) VALUES (%s, now() - interval '5 hours', 1)", [cid])
    pub = """INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, maj_le, premier_vu_le)
             VALUES (%s, %s, %s, 'reel', %s, 1, 1, now(), %s)"""
    db.execute(pub, ["vue_au_1er", cid, "A", maintenant() - timedelta(hours=6), maintenant() - timedelta(hours=5)])
    db.execute(pub, ["trouvee_tard", cid, "B", maintenant() - timedelta(hours=20), maintenant() - timedelta(minutes=10)])
    db.execute(pub, ["vieille", cid, "C", maintenant() - timedelta(days=10), maintenant() - timedelta(minutes=10)])
a_np = alertes.creer({"nom": "Nouvelle pub", "type": "nouvelle_pub", "roles": ["admin"]})
with database.connexion_db() as db:
    db.execute("UPDATE alertes SET cree_le = now() - interval '1 day' WHERE id = %s", [a_np["id"]])
alertes.evaluer()
with database.connexion_db() as db:
    cles = sorted(r["cle"].split(":")[-1] for r in db.execute("SELECT cle FROM notifications WHERE alerte_id = %s", [a_np["id"]]).fetchall())
ok("12 nouvelle pub : trouvée tard = signalée ; 1er relevé et vieille = non", cles == ["trouvee_tard"], cles)

# --- 13. Planificateur : aucune minute sautée ----------------------------------------------------------------------
d0 = datetime(2026, 11, 24, 10, 0, tzinfo=fuseau())
mins = [x.strftime("%H:%M") for x in releves._minutes_depuis(d0, d0 + timedelta(minutes=3, seconds=20))]
ok("13 tour lent (3 min) : 3 minutes vérifiées", mins == ["10:01", "10:02", "10:03"], mins)
ok("13 tour rapide : rien de neuf", releves._minutes_depuis(d0, d0 + timedelta(seconds=40)) == [])

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
