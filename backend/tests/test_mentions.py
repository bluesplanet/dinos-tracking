# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_mentions.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Mentions Discord : propriétaire du compte, son TL, les admins, des rôles Discord ; jamais d'un autre serveur.
import os
import sys
import types

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from Services import alertes, discord

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


G1, G2 = "100000000000000001", "100000000000000002"
U1 = "https://discord.com/api/webhooks/111111/" + "a" * 60
U2 = "https://discord.com/api/webhooks/222222/" + "b" * 60
envoyes = []


class R:
    def __init__(self, code, js=None):
        self.status_code, self._js, self.ok = code, js or {}, 200 <= code < 300
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._js


HOOKS = {U1: G1, U2: G2}
discord.requests = types.SimpleNamespace(
    get=lambda url, timeout=None: R(200, {"guild_id": HOOKS[url], "name": "T", "channel_id": "1"}),
    post=lambda url, params=None, json=None, timeout=None: (envoyes.append((url, json)), R(200))[1],
    RequestException=Exception, Response=object)
discord._tourner_bientot = lambda: None

database.vider_base()
with database.connexion_db() as db:
    s1 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'A1') RETURNING id", [G1]).fetchone()["id"]
    s2 = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, 'A2') RETURNING id", [G2]).fetchone()["id"]
    g = db.execute("INSERT INTO groupes (serveur_id, nom) VALUES (%s, 'Nord') RETURNING id", [s1]).fetchone()["id"]
    u = {n: db.execute("INSERT INTO utilisateurs (discord_id, username, nom) VALUES (%s, %s, %s) RETURNING id",
                       [d, n, n.title()]).fetchone()["id"]
         for n, d in (("va", "401"), ("tl", "402"), ("admin", "403"), ("autre_admin", "404"), ("tl_autre_equipe", "405"))}
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role, groupe_id) VALUES (%s, %s, 'utilisateur', %s)", [u["va"], s1, g])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role, groupe_id) VALUES (%s, %s, 'tl', %s)", [u["tl"], s1, g])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["admin"], s1])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["autre_admin"], s2])
    db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'tl')", [u["tl_autre_equipe"], s1])
    c = db.execute("INSERT INTO comptes_instagram (username, dernier_releve) VALUES ('compte.x', now()) RETURNING id").fetchone()["id"]
    db.execute("INSERT INTO suivis (serveur_id, compte_id, proprietaire_id) VALUES (%s, %s, %s)", [s1, c, u["va"]])
    db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [s2, c])
    db.execute("""INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
                  VALUES ('vieux', %s, 'V', 'reel', now() - interval '20 days', 1, 1, 10, now())""", [c])

a = alertes.creer({"nom": "Pas de pub", "type": "sans_pub", "params": {"jours": 7}, "roles": ["admin"]})
discord.enregistrer_salon(s1, "utilisateurs", U1)
discord.enregistrer_salon(s2, "admins", U2)

# Rôles Discord
try:
    discord.ajouter_role(s1, "Manager", "pas-un-id")
    ok("rôle : identifiant invalide refusé", False)
except ValueError:
    ok("rôle : identifiant invalide refusé", True)
e = discord.ajouter_role(s1, "@Manager", "112233445566778899")
ok("rôle ajouté (sans @)", e["roles"] == [{"role_id": "112233445566778899", "nom": "Manager"}], e["roles"])
try:
    discord.regler(s2, f"alerte:{a['id']}", True, False, False, None, {"roles": ["112233445566778899"]})
    ok("rôle d'un autre serveur : refusé", False)
except ValueError:
    ok("rôle d'un autre serveur : refusé", True)

discord.regler(s1, f"alerte:{a['id']}", False, True, False, None,
               {"proprietaire": True, "tl": True, "admins": True, "roles": ["112233445566778899"]})
discord.regler(s2, f"alerte:{a['id']}", True, False, False, None, {"proprietaire": True, "tl": True, "admins": True, "roles": []})
alertes.evaluer()
discord.tourner()
while discord._envoyer_suivant():
    pass
m1 = [m for url, m in envoyes if url == U1]
m2 = [m for url, m in envoyes if url == U2]
ok("S1 : un message", len(m1) == 1, m1)
am = m1[0]["allowed_mentions"] if m1 else {}
ok("S1 : propriétaire, son TL, les admins de S1", sorted(am.get("users", [])) == ["401", "402", "403"], am)
ok("S1 : pas le TL d'une autre équipe ni l'admin de S2", "405" not in am.get("users", []) and "404" not in am.get("users", []))
ok("S1 : le rôle @Manager", am.get("roles") == ["112233445566778899"] and "<@&112233445566778899>" in m1[0]["content"], m1)
ok("jamais @everyone", all(m["allowed_mentions"]["parse"] == [] for _, m in envoyes))
am2 = m2[0]["allowed_mentions"] if m2 else {}
ok("S2 : seulement l'admin de S2 (pas de VA ni de TL là-bas)", am2.get("users") == ["404"] and am2.get("roles") == [], am2)

# Depuis Contrôle (mentions=None) : seul « propriétaire » change, le reste est gardé
discord.regler(s1, f"alerte:{a['id']}", False, True, False, None)
m = discord.etat(s1)["alertes"][0]["mentions"]
ok("Contrôle : le propriétaire décoché, TL/admins/rôle gardés", m == {"proprietaire": False, "tl": True, "admins": True, "roles": ["112233445566778899"], "everyone": False}, m)
discord.retirer_role(s1, "112233445566778899")
m = discord.etat(s1)["alertes"][0]["mentions"]
ok("rôle retiré : il disparaît des messages", m["roles"] == [] and discord.etat(s1)["roles"] == [], m)

# Anciens réglages « mentionner le VA »
with database.connexion_db() as db:
    db.execute("UPDATE discord_routage SET mentions = '{}', mention = TRUE WHERE serveur_id = %s", [s1])
ok("ancien réglage « mentionner le VA » = propriétaire", discord.etat(s1)["alertes"][0]["mentions"]["proprietaire"] is True)

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
