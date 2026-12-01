# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_api.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test de l'API REST publique « Dinos Tracking V1 » (/dinos-tracking-v1) sur la base de test, sans Instagram.
import os
import sys
from contextlib import contextmanager
from datetime import timedelta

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
from Api import routes_gestion as rg
from Services import api_publique, reglages, suivi
from Services.temps import maintenant

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


# Faux Instagram pour l'ajout de compte
class Faux:
    def user_info_by_username(self, nom, use_cache=False):
        if nom == "nexistepas":
            from instagrapi.exceptions import UserNotFound
            raise UserNotFound("non")
        return User(pk="99", username=nom, full_name="Nouveau", is_private=(nom == "prive.compte"), profile_pic_url="https://x/p.jpg",
                    media_count=1, follower_count=10, following_count=1, is_business=False, is_verified=False)


@contextmanager
def faux_client(attente=15):
    yield Faux()


releves.client_libre = faux_client
suivi.copier_image = lambda db, cle, url: None

database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'Agence 1') RETURNING id").fetchone()["id"]
    s2 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('2', 'Agence 2') RETURNING id").fetchone()["id"]
    u = {}
    for nom, did in (("admin1", "301"), ("sarah", "302"), ("yanis", "303")):
        u[nom] = db.execute("INSERT INTO utilisateurs (discord_id, username, nom) VALUES (%s, %s, %s) RETURNING id", [did, nom, nom.title()]).fetchone()["id"]
    g1 = db.execute("INSERT INTO groupes (serveur_id, nom) VALUES (%s, 'Nord') RETURNING id", [s1]).fetchone()["id"]
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["admin1"], s1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, groupe_id) VALUES (%s, %s, %s)", [u["sarah"], s1, g1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id) VALUES (%s, %s)", [u["yanis"], s2])
    c = {}
    for nom in ("compte.a", "compte.b", "compte.s2"):
        c[nom] = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES (%s, now()) RETURNING id", [nom]).fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, c["compte.a"], u["sarah"]])
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [s1, c["compte.b"]])
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s2, c["compte.s2"], u["yanis"]])
    for j in range(10):
        db.execute("INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes) VALUES (%s, current_date - %s, now(), %s)",
                   [c["compte.a"], j, 1000 - j * 10])
    db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                  VALUES ('p1', %s, 'CODE1', 'reel', now() - interval '2 days', 50, 3, 4000, now())""", [c["compte.a"]])

k_lec = api_publique.creer_cle(s1, "Sheets", ["lecture"], u["admin1"])["cle"]
k_tout = api_publique.creer_cle(s1, "n8n", ["lecture", "comptes", "releves"], u["admin1"])["cle"]
k_s2 = api_publique.creer_cle(s2, "Autre", ["lecture"], None)["cle"]
B = "/dinos-tracking-v1"
cl = TestClient(main.app)


def get(chemin, cle=None, **kw):
    return cl.get(B + chemin, headers={"Authorization": f"Bearer {cle}"} if cle else {}, **kw)


def envoyer(methode, chemin, cle, corps=None):
    return cl.request(methode, B + chemin, headers={"X-Api-Cle": cle}, json=corps)


# --- Accès --------------------------------------------------------------------------
r = get("/")
ok("accueil sans clé", r.status_code == 200 and r.json()["documentation"] == f"{B}/docs", r.text)
r = get("/docs")
ok("Swagger servi", r.status_code == 200 and "swagger" in r.text.lower())
spec = get("/openapi.json").json()
ok("OpenAPI : titre Dinos Tracking V1", spec["info"]["title"] == "Dinos Tracking V1" and "/comptes" in spec["paths"], spec["info"])
ok("ancienne adresse /insta-tracking-v1 : marche toujours", cl.get("/insta-tracking-v1/").json().get("api") == "Dinos Tracking")
ok("OpenAPI : sécurité déclarée", "securitySchemes" in spec.get("components", {}), list(spec.get("components", {})))
r = get("/statut")
ok("sans clé : 401 au bon format", r.status_code == 401 and r.json()["erreur"]["code"] == "cle_invalide", r.text)
r = get("/statut", "it_live_faux")
ok("fausse clé : 401", r.status_code == 401)
r = get("/statut", k_lec)
ok("statut : serveur et permissions de la clé", r.status_code == 200 and r.json()["serveur"]["id"] == s1 and r.json()["cle"]["permissions"] == ["lecture"], r.text)
ok("en-têtes de limites", "X-Limite-Minute-Restante" in r.headers and r.headers.get("X-Api-Version") == api_publique.VERSION, dict(r.headers))
ok("site interne non touché", cl.get("/api/integrations").status_code in (401, 403))

# --- Isolation -----------------------------------------------------------------------
r = get("/comptes", k_lec)
ok("comptes du serveur 1 seulement", sorted(x["username"] for x in r.json()["comptes"]) == ["compte.a", "compte.b"], r.text)
r = get("/comptes", k_s2)
ok("comptes du serveur 2 seulement", [x["username"] for x in r.json()["comptes"]] == ["compte.s2"], r.text)
r = get("/comptes/compte.s2", k_lec)
ok("compte d'un autre serveur : 404", r.status_code == 404 and r.json()["erreur"]["code"] == "compte_inconnu", r.text)
r = get("/comptes?va=302", k_lec)
ok("filtre par VA (Discord)", [x["username"] for x in r.json()["comptes"]] == ["compte.a"], r.text)
r = get("/comptes/@compte.a", k_lec)
ok("fiche + gains", r.status_code == 200 and r.json()["va_nom"] == "Sarah" and r.json()["chiffres"]["abonnes_gagnes_7j"] == 70, r.text)
r = get("/comptes/compte.a/historique?jours=5", k_lec)
ok("historique 5 jours", r.status_code == 200 and len(r.json()["jours"]) == 5, r.text)
r = get("/comptes/compte.a/publications", k_lec)
ok("publications avec lien du reel", r.json()["publications"][0]["lien"].endswith("/reel/CODE1/"), r.text)
for chemin in ("/va", "/equipes", "/stats/top?periode=7&par=va", "/alertes", "/notifications"):
    r = get(chemin, k_lec)
    ok(f"lecture {chemin}", r.status_code == 200, r.text)
ok("VA du serveur 1 seulement", sorted(x["nom"] for x in get("/va", k_lec).json()["va"]) == ["Admin1", "Sarah"])
r = get("/comptes?par_page=500", k_lec)
ok("paramètre invalide : 422 détaillé", r.status_code == 422 and r.json()["erreur"]["code"] == "parametres_invalides", r.text)

# --- Permissions et actions --------------------------------------------------------------
r = envoyer("POST", "/comptes", k_lec, {"username": "nouveau.compte"})
ok("lecture seule : ajout refusé (403)", r.status_code == 403 and r.json()["erreur"]["code"] == "permission_manquante", r.text)
r = envoyer("POST", "/comptes", k_tout, {"username": "nouveau.compte", "va_discord_id": "303"})
ok("VA d'un autre serveur refusé", r.status_code == 422 and r.json()["erreur"]["code"] == "va_inconnu", r.text)
r = envoyer("POST", "/comptes", k_tout, {"username": "@Nouveau.Compte", "va_discord_id": "302"})
ok("ajout d'un compte (201)", r.status_code == 201 and r.json()["username"] == "nouveau.compte" and r.json()["va_nom"] == "Sarah", r.text)
with database.connexion_db() as db:
    en_file = db.execute("SELECT 1 FROM file_releves f JOIN comptes_instagram c ON c.id = f.compte_id WHERE c.username = 'nouveau.compte'").fetchone()
ok("1er relevé mis en file", en_file is not None)
r = envoyer("POST", "/comptes", k_tout, {"username": "prive.compte"})
ok("compte privé refusé", r.status_code == 422 and "privé" in r.json()["erreur"]["message"], r.text)
r = envoyer("POST", "/comptes", k_tout, {"username": "nexistepas"})
ok("compte inexistant : 404", r.status_code == 404 and r.json()["erreur"]["code"] == "inexistant_sur_instagram", r.text)
r = envoyer("PATCH", "/comptes/compte.b", k_tout, {"va_discord_id": "302"})
ok("changer le VA", r.status_code == 200 and r.json()["va_nom"] == "Sarah", r.text)
r = envoyer("PATCH", "/comptes/compte.b", k_tout, {"actif": False})
ok("mettre en pause", r.status_code == 200 and r.json()["actif"] is False, r.text)
ok("en pause : absent de la liste par défaut", "compte.b" not in [x["username"] for x in get("/comptes", k_lec).json()["comptes"]])
r = envoyer("DELETE", "/comptes/compte.s2?motif=abandonne", k_tout)
ok("ne peut pas retirer un compte d'un autre serveur", r.status_code == 404, r.text)

# --- Relevés ------------------------------------------------------------------------------
r = envoyer("POST", "/releves", k_tout, {"comptes": ["compte.a"]})
ok("relevé tout de suite (202, lancé)", r.status_code == 202 and r.json()["etat"] == "lance" and r.json()["comptes"][0]["en_file"], r.text)
quand = (maintenant() + timedelta(hours=2)).isoformat()
r = envoyer("POST", "/releves", k_tout, {"comptes": ["compte.a"], "quand": quand})
rid = r.json().get("id")
ok("relevé programmé", r.status_code == 202 and r.json()["etat"] == "programme", r.text)
ok("lire le relevé", get(f"/releves/{rid}", k_lec).json()["etat"] == "programme")
ok("le relevé n'est pas visible par l'autre serveur", get(f"/releves/{rid}", k_s2).status_code == 404)
r = envoyer("DELETE", f"/releves/{rid}", k_tout)
ok("annuler", r.status_code == 200 and r.json()["etat"] == "annule", r.text)
ok("annuler deux fois : 409", envoyer("DELETE", f"/releves/{rid}", k_tout).status_code == 409)
r = envoyer("POST", "/releves", k_tout, {"comptes": ["compte.s2"]})
ok("relever un compte d'un autre serveur : 404", r.status_code == 404, r.text)
r = envoyer("POST", "/releves", k_tout, {"comptes": ["compte.a"], "quand": "2026-12-01T20:00:00"})
ok("date sans fuseau refusée", r.status_code == 422, r.text)
r = envoyer("POST", "/releves", k_tout, {"comptes": ["compte.a"], "quand": (maintenant() + timedelta(seconds=90)).isoformat()})
with database.connexion_db() as db:
    db.execute("UPDATE releves_programmes SET quand = now() - interval '1 second' WHERE id = %s", [r.json()["id"]])
dus = api_publique.programmes_dus()
ok("programmé arrivé à l'heure : lancé par le planificateur", [d["id"] for d in dus] == [r.json()["id"]] and api_publique.programmes_dus() == [], dus)

# --- Limites ---------------------------------------------------------------------------------
reglages.ecrire({"api_limites": {"par_minute": 60, "par_jour": 10000, "ajouts_par_jour": 1, "releves_par_heure": 30}})
r = envoyer("POST", "/comptes", k_tout, {"username": "encore.un"})
ok("ajouts par jour : 429 + Retry-After", r.status_code == 429 and "Retry-After" in r.headers and r.json()["erreur"]["code"] == "limite_atteinte", r.text)
reglages.ecrire({"api_limites": {"par_minute": 3, "par_jour": 10000, "ajouts_par_jour": 50, "releves_par_heure": 30}})
api_publique._minute.clear()
codes = [get("/statut", k_s2).status_code for _ in range(4)]
ok("par minute : 4e appel refusé", codes == [200, 200, 200, 429], codes)
reglages.ecrire({"api_limites": reglages.DEFAUTS["api_limites"]})
api_publique._minute.clear()

# --- Limites propres à une clé ------------------------------------------------------------------
with database.connexion_db() as db:
    kid_lec = db.execute("SELECT id FROM api_cles WHERE nom = 'Sheets'").fetchone()["id"]
try:
    api_publique.modifier_cle(s1, kid_lec, {"limites": {"par_minute": 100}}, developpeur=False)
    ok("admin : ne dépasse pas le plafond du site", False)
except PermissionError:
    ok("admin : ne dépasse pas le plafond du site", True)
api_publique.modifier_cle(s1, kid_lec, {"limites": {"par_minute": 2}}, developpeur=False)
api_publique._minute.clear()
codes = [get("/statut", k_lec).status_code for _ in range(3)]
ok("limite propre de la clé appliquée (2/min)", codes == [200, 200, 429], codes)
ok("autre clé non touchée", get("/statut", k_tout).status_code == 200)
r = get("/statut", k_tout).json()
ok("statut : limites de la clé", r["limites"]["par_minute"] == 60, r["limites"])
api_publique.modifier_cle(s1, kid_lec, {"limites": {"par_minute": 500}}, developpeur=True)
api_publique._minute.clear()
ok("dev : au-delà du plafond", get("/statut", k_lec).json()["limites"]["par_minute"] == 500)
api_publique.modifier_cle(s1, kid_lec, {"limites": {"par_minute": 50}}, developpeur=False)
reglages.ecrire({"api_limites": {**reglages.DEFAUTS["api_limites"], "par_minute": 40}})
ok("plafond du site baissé : la limite d'admin suit", get("/statut", k_lec).json()["limites"]["par_minute"] == 40)
reglages.ecrire({"api_limites": reglages.DEFAUTS["api_limites"]})
api_publique._minute.clear()
api_publique.modifier_cle(s1, kid_lec, {"limites": {}}, developpeur=False)
ok("retour aux limites du site", get("/statut", k_lec).json()["limites"]["par_minute"] == 60)
api_publique._minute.clear()

# --- Clé coupée, journal, secret ------------------------------------------------------------------
with database.connexion_db() as db:
    kid = db.execute("SELECT id FROM api_cles WHERE nom = 'Autre'").fetchone()["id"]
api_publique.modifier_cle(s2, kid, {"actif": False})
r = get("/statut", k_s2)
ok("clé coupée : 401", r.status_code == 401 and r.json()["erreur"]["code"] == "cle_coupee", r.text)
try:
    api_publique.modifier_cle(s1, kid, {"actif": True})
    ok("un serveur ne touche pas les clés d'un autre", False)
except LookupError:
    ok("un serveur ne touche pas les clés d'un autre", True)
with database.connexion_db() as db:
    routes = {r["route"] for r in db.execute("SELECT DISTINCT route FROM api_appels").fetchall()}
    brut = db.execute("SELECT string_agg(empreinte || fin, '') AS s FROM api_cles").fetchone()["s"]
ok("journal : modèles de route", "/comptes/{username}" in routes and not any("compte.a" in x for x in routes), routes)
ok("la clé n'est jamais gardée en clair", k_tout not in brut and k_lec not in brut)

moi_a1 = {"id": u["admin1"], "developpeur": False, "nom": "A1", "username": "admin1",
          "serveurs": [{"id": s1, "role": "admin", "groupe_id": None, "nom": "Agence 1", "guild_id": "1"}]}
try:
    rg.api_serveur(s2, moi_a1)
    ok("Administration : admin de S1 refusé sur S2", False)
except HTTPException as e:
    ok("Administration : admin de S1 refusé sur S2", e.status_code == 403)
e = rg.api_serveur(s1, moi_a1)
ok("Administration : clés de S1, sans secret", len(e["cles"]) == 2 and all("empreinte" not in x for x in e["cles"]) and e["base"] == B)
ok("admin : ne change pas les limites", e["peut_changer_limites"] is False)

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
