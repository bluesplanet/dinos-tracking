# Audit du 1er décembre 2026 : jeton Discord d'une autre application refusé, jetons inventés freinés,
# quotas de l'API publique tenus même en parallèle. Sans réseau (Discord simulé), sans Instagram.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "App"))
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "App", ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

from fastapi import HTTPException

from Api import auth
from Api.config import DISCORD_CLIENT_ID
from Services import api_publique

echecs = 0


def ok(nom, condition, detail=""):
    global echecs
    print(("OK    " if condition else "ECHEC ") + nom + ("" if condition else f"  ({detail})"))
    if not condition:
        echecs += 1


class Reponse:
    def __init__(self, statut, donnees):
        self.status_code, self._d = statut, donnees
        self.ok = 200 <= statut < 300
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._d


appels = []


def faux_discord(application_id, scopes=("identify", "guilds")):
    def get(url, headers=None, timeout=None):
        appels.append(url)
        if url.endswith("/oauth2/@me"):
            return Reponse(200, {"application": {"id": application_id}, "scopes": list(scopes),
                                 "user": {"id": "42", "username": "zoe", "global_name": "Zoé", "avatar": None}})
        if url.endswith("/users/@me/guilds"):
            return Reponse(200, [{"id": "1", "name": "Serveur"}])
        return Reponse(404, {})
    return get


def refuse(jeton):
    try:
        auth._infos_discord(jeton)
        return None
    except HTTPException as e:
        return e.status_code


J = "a" * 30

# S1 : jeton d'une autre application refusé, le sien accepté
auth.requests.get = faux_discord("999999999999999999")
ok("S1 jeton donné à une autre application : refusé", refuse(J) == 401)
auth._refuses.clear()
auth._cache_tokens.clear()
auth.requests.get = faux_discord(str(DISCORD_CLIENT_ID))
infos, fraiches = auth._infos_discord("b" * 30)
ok("S1 jeton de ce site : accepté", infos["discord"]["id"] == "42" and fraiches)
auth.requests.get = faux_discord(str(DISCORD_CLIENT_ID), scopes=("identify",))
ok("S1 sans l'accès « serveurs » : refusé", refuse("c" * 30) == 401)

# S2 : forme du jeton vérifiée sans appeler Discord ; refus gardé en mémoire
appels.clear()
ok("S2 jeton mal formé : refusé sans appeler Discord", refuse("pas un jeton !") == 401 and not appels)
auth.requests.get = faux_discord("999999999999999999")
auth._refuses.clear()
refuse("d" * 30)
n = len(appels)
refuse("d" * 30)
ok("S2 même jeton refusé : Discord pas rappelé pendant 60 s", len(appels) == n, appels)
ip = "203.0.113.9"
for _ in range(auth.ECHECS_MAX):
    auth.noter_echec(ip)
try:
    auth.verifier_ip(ip)
    ok("S2 trop d'échecs depuis une IP : 429", False, "pas de refus")
except HTTPException as e:
    ok("S2 trop d'échecs depuis une IP : 429", e.status_code == 429, e.status_code)

# S7 : quantités réservées pendant l'appel
from database import connexion_db

with connexion_db() as db:
    sv = db.execute("SELECT id FROM serveurs ORDER BY id LIMIT 1").fetchone()
    if sv is None:
        sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('900000000000000001', 'Test audit3') RETURNING id").fetchone()
cle = api_publique.creer_cle(sv["id"], "test-audit3", ["lecture"], None)
try:
    r1 = api_publique.verifier_quantite(cle["id"], "/test-audit3", 6, 10, 1, "essais")
    try:
        api_publique.verifier_quantite(cle["id"], "/test-audit3", 6, 10, 1, "essais")
        ok("S7 deux appels en même temps ne dépassent pas la limite", False, "accepté")
    except api_publique.LimiteAtteinte:
        ok("S7 deux appels en même temps ne dépassent pas la limite", True)
    api_publique.liberer_quantite(r1)
    r2 = api_publique.verifier_quantite(cle["id"], "/test-audit3", 6, 10, 1, "essais")
    ok("S7 réserve libérée : de nouveau possible", r2 is not None)
    api_publique.liberer_quantite(r2)
finally:
    with connexion_db() as db:
        db.execute("DELETE FROM api_cles WHERE id = %s", [cle["id"]])

# A18 : passage à l'heure d'été (29 mars 2026, Paris : 02:00 -> 03:00), aucune minute sautée ni en double
from datetime import datetime
from zoneinfo import ZoneInfo

from Api import releves

paris = ZoneInfo("Europe/Paris")
avant = datetime(2026, 3, 29, 1, 58, tzinfo=paris)
apres = datetime(2026, 3, 29, 3, 1, tzinfo=paris)
minutes = releves._minutes_depuis(avant, apres)
ok("A18 heure d'été : 3 minutes réelles (01:59, 03:00, 03:01)",
   [m.strftime("%H:%M") for m in minutes] == ["01:59", "03:00", "03:01"], [m.strftime("%H:%M") for m in minutes])

# A9 : seuls des types d'image connus sont gardés et servis
from Services import images

ok("A9 types d'image : HTML refusé, JPEG accepté", "text/html" not in images.TYPES_IMAGES and "image/jpeg" in images.TYPES_IMAGES)

print("TOUT EST OK" if not echecs else f"{echecs} ECHEC(S)")
sys.exit(1 if echecs else 0)
