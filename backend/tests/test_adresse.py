# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_adresse.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Adresse publique du site (doc et exemples de l'API REST) : réglage, sinon TRACKING_URL_PUBLIQUE, sinon rien.
import os
import sys

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from fastapi import HTTPException

from Api import routes_gestion as rg
from Services import api_publique

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:300] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


database.vider_base()
os.environ.pop("TRACKING_URL_PUBLIQUE", None)
ok("rien de réglé : vide (la page utilise son adresse)", api_publique.url_publique() == "")
os.environ["TRACKING_URL_PUBLIQUE"] = "https://depuis-le-env.fr/"
ok("TRACKING_URL_PUBLIQUE du .env, sans / final", api_publique.url_publique() == "https://depuis-le-env.fr")
for mauvaise in ("tracking.fr", "https://x.fr/chemin", "javascript:alert(1)", "https://a b.fr"):
    try:
        api_publique.changer_url_publique(mauvaise)
        ok(f"adresse refusée : {mauvaise}", False)
    except ValueError:
        ok(f"adresse refusée : {mauvaise}", True)
api_publique.changer_url_publique("https://tracking.mon-domaine.fr/")
ok("réglage du site : prioritaire sur le .env", api_publique.url_publique() == "https://tracking.mon-domaine.fr")
r = rg.changer_url_api(rg.UrlPubliqueIn(url="http://127.0.0.1:8020"))
ok("adresse avec port acceptée", r["url_publique"] == "http://127.0.0.1:8020")
try:
    rg.changer_url_api(rg.UrlPubliqueIn(url="pas une adresse"))
    ok("route : 422 si invalide", False)
except HTTPException as e:
    ok("route : 422 si invalide", e.status_code == 422)
api_publique.changer_url_publique("")
ok("vidée : retour au .env", api_publique.url_publique() == "https://depuis-le-env.fr")
os.environ.pop("TRACKING_URL_PUBLIQUE", None)

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
