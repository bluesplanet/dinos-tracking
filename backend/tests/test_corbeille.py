# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_corbeille.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# « Ne plus suivre » avec motif obligatoire, données gardées, Corbeille (admins et devs).
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from fastapi import HTTPException
from fastapi.testclient import TestClient
from instagrapi.types import User

import main
from Api import releves
from Api import routes as rt
from Api import routes_gestion as rg
from Api import serveurs
from Services import api_publique, suivi, vues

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
    c = {n: db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES (%s, now()) RETURNING id", [n]).fetchone()["id"]
         for n in ("compte.a", "compte.b", "compte.s2")}
    sid = {}
    for n, sv in (("compte.a", s1), ("compte.b", s1), ("compte.s2", s2)):
        sid[n] = db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s) RETURNING id",
                            [sv, c[n], u["va1"] if sv == s1 else None]).fetchone()["id"]
    db.execute("INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes) VALUES (%s, current_date, now(), 12400)", [c["compte.a"]])
    db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                  VALUES ('p1', %s, 'C1', 'reel', now() - interval '3 days', 10, 1, 8000, now())""", [c["compte.a"]])


def moi(nom, sv, role, dev=False):
    return {"id": u[nom], "developpeur": dev, "nom": nom.title(), "username": nom, "fuseau": "Europe/Paris",
            "serveurs": [{"id": sv, "role": role, "groupe_id": None, "groupe_nom": None, "nom": "S", "guild_id": str(sv)}]}


va1, a1, a2 = moi("va1", s1, "utilisateur"), moi("admin1", s1, "admin"), moi("admin2", s2, "admin")
dev = {**a1, "developpeur": True}
mc = lambda m: (m, serveurs.contexte(m, []))

# --- Motif obligatoire ----------------------------------------------------------------------
try:
    rt.retirer_suivi(sid["compte.a"], mc=mc(va1))
    ok("sans motif : refusé", False)
except ValueError:
    ok("sans motif : refusé", True)
try:
    rt.retirer_suivi(sid["compte.a"], motif="nimporte", mc=mc(va1))
    ok("motif inconnu : refusé", False)
except ValueError:
    ok("motif inconnu : refusé", True)
try:
    rt.retirer_suivi(sid["compte.a"], motif="banni", supprimer=True, mc=mc(va1))
    ok("effacer pour de bon : refusé à un VA", False)
except HTTPException as e:
    ok("effacer pour de bon : refusé à un VA", e.status_code == 403)
rt.retirer_suivi(sid["compte.a"], motif="performance", detail="0 vue depuis 3 semaines", mc=mc(va1))
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM suivis WHERE id = %s", [sid["compte.a"]]).fetchone()
    garde = db.execute("SELECT count(*) AS n FROM publications WHERE compte_id = %s", [c["compte.a"]]).fetchone()["n"]
ok("le VA retire avec un motif : retiré, qui, quand, pourquoi", not s["actif"] and s["motif"] == "performance" and s["retire_par"] == u["va1"]
   and s["retire_par_nom"] == "Va1" and s["retire_le"] is not None and s["motif_detail"] == "0 vue depuis 3 semaines", s)
ok("les données sont gardées", garde == 1)
liste = [x["username"] for x in vues.liste_comptes(serveurs.contexte(va1, []), 30)]
ok("le compte disparaît de la liste", "compte.a" not in liste and "compte.b" in liste, liste)

# --- Qui voit le compte retiré ----------------------------------------------------------------
try:
    vues.fiche("compte.a", serveurs.contexte(va1, []))
    ok("VA : ne voit plus la fiche du compte retiré", False)
except ValueError:
    ok("VA : ne voit plus la fiche du compte retiré", True)
f = vues.fiche("compte.a", serveurs.contexte(a1, []))
ok("admin du serveur : voit la fiche (lecture seule)", f["suivis"][0]["motif"] == "performance" and not f["suivis"][0]["actif"])
try:
    vues.fiche("compte.a", serveurs.contexte(a2, []))
    ok("admin d'un autre serveur : ne voit pas", False)
except ValueError:
    ok("admin d'un autre serveur : ne voit pas", True)

# --- Corbeille ---------------------------------------------------------------------------------
rt.retirer_suivi(sid["compte.s2"], motif="banni", mc=mc({**a2}))
cb1 = rg.corbeille(a1)
ok("Corbeille admin S1 : seulement ses comptes", [x["username"] for x in cb1["comptes"]] == ["compte.a"], cb1["comptes"])
x = cb1["comptes"][0]
ok("Corbeille : chiffres au moment du retrait", x["abonnes"] == 12400 and x["vues_30j"] == 8000 and x["publications"] == 1 and x["va"] == "Va1", x)
ok("Corbeille : comptes par motif", cb1["par_motif"]["performance"] == 1 and cb1["par_motif"]["banni"] == 0)
ok("Corbeille dev : tout", sorted(x["username"] for x in rg.corbeille(dev)["comptes"]) == ["compte.a", "compte.s2"])
# La route est gardée par admin_ou_dev (testé plus bas) ; même sans cette garde, un VA n'obtiendrait rien
ok("Corbeille : un VA n'obtient aucun compte", rg.corbeille(va1)["comptes"] == [])
try:
    rg.corbeille_remettre(sid["compte.s2"], a1)
    ok("Remettre un compte d'un autre serveur : refusé", False)
except HTTPException as e:
    ok("Remettre un compte d'un autre serveur : refusé", e.status_code == 404)
rg.corbeille_remettre(sid["compte.a"], a1)
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM suivis WHERE id = %s", [sid["compte.a"]]).fetchone()
ok("Remettre : de nouveau suivi, retrait oublié", s["actif"] and s["motif"] is None and s["retire_le"] is None)
cl = TestClient(main.app)
try:
    rg.admin_ou_dev(va1)
    ok("seuls admins et devs passent la garde", False)
except HTTPException:
    ok("seuls admins et devs passent la garde", True)
rg.corbeille_effacer(sid["compte.s2"], dev)
with database.connexion_db() as db:
    reste = db.execute("SELECT count(*) AS n FROM comptes_instagram WHERE id = %s", [c["compte.s2"]]).fetchone()["n"]
ok("Dev : effacer pour de bon (le compte et ses chiffres)", reste == 0)

# --- Réajouter un compte retiré efface le retrait ---------------------------------------------------------
rt.retirer_suivi(sid["compte.b"], motif="abandonne", mc=mc(va1))


class Faux:
    def user_info_by_username(self, nom, use_cache=False):
        return User(pk="5", username=nom, full_name="B", is_private=False, profile_pic_url="https://x/p.jpg",
                    media_count=1, follower_count=1, following_count=1, is_business=False, is_verified=False)


suivi.copier_image = lambda db, cle, url: None
suivi.ajouter_suivi(Faux(), "compte.b", s1, u["va1"])
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM suivis WHERE id = %s", [sid["compte.b"]]).fetchone()
ok("réajouté : retrait effacé", s["actif"] and s["motif"] is None and s["retire_par"] is None)

# --- API REST : motif obligatoire --------------------------------------------------------------------------
cle = api_publique.creer_cle(s1, "n8n", ["lecture", "comptes"], None)["cle"]
r = cl.delete("/dinos-tracking-v1/comptes/compte.b", headers={"X-Api-Cle": cle})
ok("API : sans motif, 422", r.status_code == 422, r.text)
r = cl.delete("/dinos-tracking-v1/comptes/compte.b?motif=banni&detail=disparu", headers={"X-Api-Cle": cle})
with database.connexion_db() as db:
    s = db.execute("SELECT * FROM suivis WHERE id = %s", [sid["compte.b"]]).fetchone()
ok("API : retiré avec motif, « API · clé » noté", r.status_code == 200 and s["motif"] == "banni" and s["retire_par_nom"] == "API · n8n", (r.text, s))

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
