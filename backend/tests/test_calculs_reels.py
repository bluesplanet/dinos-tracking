# Lancer depuis backend/App : ..\..\.venv\Scripts\python.exe -X utf8 ..\tests\test_calculs_reels.py
# Utilise TEST_DATABASE_URL (backend/App/.env) et EFFACE cette base de test. Jamais la vraie base.
# Corrections trouvées par le test en conditions réelles (24/11/2026) :
# - « Perte de vues » ne compare que des posts mûrs (3 à 10 jours) aux semaines d'avant, en médiane, 3 posts mini ;
# - un compte privé ne déclenche ni « Pas de pub » ni « Perte de vues » ;
# - les chiffres d'une période partent du 1er relevé de la période (pas d'un seul relevé par jour).
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv

load_dotenv(os.path.join(os.getcwd(), ".env"))
os.environ["TRACKING_DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
import database
from Services import alertes, analyse
from Services.suivi import Contexte
from Services.temps import aujourdhui, fuseau, maintenant

ECHECS = []


def ok(nom, cond, detail=""):
    print(("OK   " if cond else "ECHEC") + " " + nom + (f"  ({detail!r})"[:400] if not cond else ""), flush=True)
    if not cond:
        ECHECS.append(nom)


database.vider_base()
pub = """INSERT INTO publications (pk, compte_id, code, type, publie_le, likes, commentaires, vues, maj_le)
         VALUES (%s, %s, %s, 'reel', now() - make_interval(hours => %s), 1, 1, %s, now())"""
with database.connexion_db() as db:
    sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES ('1', 'S') RETURNING id").fetchone()["id"]
    c = {n: db.execute("INSERT INTO comptes_instagram (username, dernier_releve, prive) VALUES (%s, now(), %s) RETURNING id",
                       [n, n == "prive"]).fetchone()["id"] for n in ("jeune", "baisse", "stable", "prive")}
    for cid in c.values():
        db.execute("INSERT INTO suivis (serveur_id, compte_id) VALUES (%s, %s)", [sv, cid])
    # « jeune » : des posts d'hier (peu de vues, normal) -> ne doit PAS être une perte de vues
    for i in range(5):
        db.execute(pub, [f"j{i}", c["jeune"], f"J{i}", 20 + i, 1000])
    for i in range(10):
        db.execute(pub, [f"ja{i}", c["jeune"], f"JA{i}", 24 * (15 + i), 50000])
    # « baisse » : posts mûrs (4-8 jours) à 20 k contre 50 k avant -> perte de vues
    for i in range(4):
        db.execute(pub, [f"b{i}", c["baisse"], f"B{i}", 24 * (4 + i), 20000])
    for i in range(10):
        db.execute(pub, [f"ba{i}", c["baisse"], f"BA{i}", 24 * (15 + i), 50000])
    # « stable » : un seul post mûr très bas (pas assez de posts pour conclure)
    db.execute(pub, ["s0", c["stable"], "S0", 24 * 5, 100])
    for i in range(10):
        db.execute(pub, [f"sa{i}", c["stable"], f"SA{i}", 24 * (15 + i), 50000])
    # Abonnés : relevés du jour à 1000 puis 1100 ; un seul relevé gardé par jour dans releves_comptes
    minuit = maintenant().astimezone(fuseau()).replace(hour=0, minute=0, second=1, microsecond=0)  # 1er relevé du jour, déjà passé
    db.execute("INSERT INTO instantanes_comptes (compte_id, releve_le, abonnes) VALUES (%s, %s, 1000), (%s, now(), 1100)",
               [c["stable"], minuit, c["stable"]])
    db.execute("INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes) VALUES (%s, %s, now(), 1100)", [c["stable"], aujourdhui()])

alertes._oublier()
d = alertes._donnees()
pv = {"type": "vues_baisse", "params": {"pct": 40}}
ok("posts trop jeunes : pas de « perte de vues »", alertes._verifier_etat(pv, d["comptes"][c["jeune"]]) is None)
ok("vraie baisse sur des posts mûrs : signalée", (alertes._verifier_etat(pv, d["comptes"][c["baisse"]]) or "").startswith("perd 60 %"),
   alertes._verifier_etat(pv, d["comptes"][c["baisse"]]))
ok("un seul post mûr : pas assez pour conclure", alertes._verifier_etat(pv, d["comptes"][c["stable"]]) is None)
sp = {"type": "sans_pub", "params": {"jours": 1}}
ok("compte privé : pas de « Pas de pub »", alertes._verifier_etat(sp, d["comptes"][c["prive"]]) is None)
ok("compte public sans pub récente : « Pas de pub »", alertes._verifier_etat(sp, d["comptes"][c["stable"]]) is not None)

t = analyse.top(Contexte(utilisateur_id=0, serveurs=[sv], developpeur=True), 1)
ligne = next(l for l in t["comptes"] if l["nom"] == "@stable")
ok("Top du jour : abonnés gagnés depuis le 1er relevé du jour (+100)", ligne["actuel"]["abonnes"] == 100, ligne["actuel"])

print("\n" + ("TOUT EST OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S) : {ECHECS}"))
