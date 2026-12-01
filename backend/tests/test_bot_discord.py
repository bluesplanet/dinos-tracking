# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_bot_discord.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Test du bot Discord avec une FAUSSE passerelle locale (port 8765) : rien n'est envoyé à Discord.
import json, os, sys, threading, time
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
database.vider_base()
from Api import auth, serveurs
from Services import bot_discord, evenements
from websockets.sync.server import serve

GA = "900000000000000001"
with database.connexion_db() as db:
    db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'Test Bot')", [GA])
moi = serveurs.enregistrer_connexion({"id": "222", "username": "alex", "global_name": "Alex"}, [{"id": GA, "name": "Test Bot"}])
assert moi["serveurs"], "alex doit avoir accès avant le bannissement"
auth._cache_tokens["jeton-alex"] = ({"discord": {"id": "222"}, "guilds": [{"id": GA}]}, time.monotonic() + 30)

recu = {}
def passerelle(ws):
    ws.send(json.dumps({"op": 10, "d": {"heartbeat_interval": 1000}}))
    recu["identify"] = json.loads(ws.recv())
    ws.send(json.dumps({"op": 0, "t": "READY", "s": 1, "d": {}}))
    time.sleep(0.3)
    ws.send(json.dumps({"op": 0, "t": "GUILD_BAN_ADD", "s": 2, "d": {"guild_id": GA, "user": {"id": "222"}}}))
    time.sleep(15)  # reste ouverte pendant les vérifications

serveur = serve(passerelle, "127.0.0.1", 8765)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
bot_discord.PASSERELLE = "ws://127.0.0.1:8765"
bot_discord._verifier_jeton = lambda j: {"id": "999", "username": "TrackingBot", "bot": True}
e = bot_discord.enregistrer("Bot faux-jeton", None)  # comme la page : le préfixe « Bot » est enlevé
time.sleep(3)

ok = True
def verif(nom, cond):
    global ok
    ok &= bool(cond)
    print("OK   " if cond else "ECHEC", nom)

verif("identify envoyé avec le jeton et l'intent bannissements", recu.get("identify", {}).get("d", {}).get("token") == "faux-jeton"
      and recu["identify"]["d"]["intents"] == 4)
verif("bot connecté (READY)", bot_discord.etat()["connecte"])
verif("alex n'a plus accès au serveur", not serveurs.par_discord_id("222")["serveurs"])
verif("le cache Discord d'alex est oublié", "jeton-alex" not in auth._cache_tokens)
verif("signal « acces » envoyé aux pages", "acces" in evenements._en_attente)
with database.connexion_db() as db:
    brut = db.execute("SELECT valeur FROM secrets WHERE cle = 'bot_discord'").fetchone()["valeur"]
verif("jeton gardé chiffré en base", "faux-jeton" not in brut)
verif("la page ne reçoit jamais le jeton", "faux-jeton" not in str(bot_discord.etat()))
verif("lien d'invitation donné", bot_discord.etat()["lien_invitation"].endswith("client_id=999&scope=bot&permissions=0"))
bot_discord.supprimer()
verif("bot retiré : plus actif", not bot_discord.etat()["actif"])
print("TOUT EST OK" if ok else "IL Y A DES ECHECS")
