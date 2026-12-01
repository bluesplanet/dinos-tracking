"""Bot Discord (facultatif) : coupe l'accès au site à l'instant où quelqu'un est banni d'un serveur partenaire.

Sans bot, le site revérifie les serveurs Discord de chaque personne connectée toutes les 10 min par défaut
(réglable, Api/auth.py) : un bannissement coupe donc l'accès en 10 min au plus. Avec le bot, c'est immédiat.

Mise en route : Administration > Intégrations > Bot Discord (développeurs). Le jeton du bot est collé là,
vérifié auprès de Discord, puis gardé CHIFFRÉ en base (table secrets) et jamais renvoyé au site.
Le bot est ensuite invité sur chaque serveur partenaire (lien donné sur la page), sans permission particulière.
Option « départs et expulsions » : demande « Server Members Intent » activé dans le portail Discord.

Le bot ne lit aucun message et n'écrit rien sur Discord : il écoute seulement GUILD_BAN_ADD
(et GUILD_MEMBER_REMOVE si l'option est activée) par la passerelle (gateway) de Discord.
"""

import json
import os
import random
import threading
import time

import requests

from database import connexion_db

PASSERELLE = "wss://gateway.discord.gg/?v=10&encoding=json"
DISCORD_API = "https://discord.com/api/v10"
INTENT_MODERATION = 1 << 2   # bannissements (rien à activer dans le portail)
INTENT_MEMBRES = 1 << 1      # départs / expulsions (« Server Members Intent » à activer dans le portail)

_verrou = threading.Lock()
_generation = 0  # change à chaque (re)démarrage : l'ancienne boucle s'arrête d'elle-même
_etat = {"actif": False, "connecte": False, "derniere_erreur": None, "nom": None, "id": None}


# --- Jeton gardé chiffré en base -------------------------------------------------------------
def _lire_config() -> dict:
    from Services.chiffrement import dechiffrer

    with connexion_db() as db:
        r = db.execute("SELECT valeur FROM secrets WHERE cle = 'bot_discord'").fetchone()
    if not r:
        return {}
    try:
        conf = json.loads(r["valeur"])
        conf["jeton"] = dechiffrer(conf.get("jeton"))
    except Exception as e:  # clé de chiffrement changée : jeton illisible, à recoller dans le site
        from Services import journal

        journal.noter("erreur", "connexion", f"Jeton du bot Discord illisible ({type(e).__name__}) : le recoller dans le site")
        return {}
    return conf


def _ecrire_config(conf: dict | None) -> None:
    from Services.chiffrement import chiffrer

    with connexion_db() as db:
        if conf is None:
            db.execute("DELETE FROM secrets WHERE cle = 'bot_discord'")
            return
        valeur = json.dumps({**conf, "jeton": chiffrer(conf["jeton"])})
        db.execute("""INSERT INTO secrets (cle, valeur) VALUES ('bot_discord', %s)
                      ON CONFLICT (cle) DO UPDATE SET valeur = EXCLUDED.valeur, maj_le = now()""", [valeur])


def _config_active() -> tuple[str | None, bool, str | None]:
    """(jeton, membres, source) : le site d'abord, sinon DISCORD_BOT_TOKEN du .env."""
    conf = _lire_config()
    if conf.get("jeton"):
        return conf["jeton"], bool(conf.get("membres")), "site"
    jeton = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if jeton:
        return jeton, os.getenv("DISCORD_BOT_MEMBRES", "").strip() == "1", "env"
    return None, False, None


def etat() -> dict:
    """Pour la page : jamais le jeton lui-même."""
    _, membres, source = _config_active()
    e = dict(_etat)
    lien = (f"https://discord.com/oauth2/authorize?client_id={e['id']}&scope=bot&permissions=0" if e["id"] else None)
    from Services import reglages

    return {**e, "source": source, "membres": membres, "lien_invitation": lien,
            "verif_acces_secondes": reglages.lire("verif_acces_secondes"),
            "verif_acces_etalement": reglages.lire("verif_acces_etalement")}


def _verifier_jeton(jeton: str) -> dict:
    """Demande à Discord à quel bot appartient ce jeton (refus clair sinon)."""
    try:
        r = requests.get(f"{DISCORD_API}/users/@me", headers={"Authorization": f"Bot {jeton}"}, timeout=15)
    except requests.RequestException:
        raise ValueError("Discord ne répond pas, réessaie dans un instant") from None
    if r.status_code == 401:
        raise ValueError("Jeton refusé par Discord : copie le token de l'onglet Bot (Reset Token), pas le Client Secret")
    if not r.ok:
        raise ValueError(f"Discord a répondu {r.status_code}")
    u = r.json()
    if not u.get("bot"):
        raise ValueError("Ce jeton n'est pas celui d'un bot")
    return u


def enregistrer(jeton: str | None, membres: bool | None) -> dict:
    """Page Administration : nouveau jeton (vérifié) et/ou option départs ; relance le bot."""
    conf = _lire_config()
    verifie = None
    if jeton:
        jeton = jeton.strip().removeprefix("Bot ").strip()
        verifie = _verifier_jeton(jeton)
        conf["jeton"] = jeton
    if not conf.get("jeton"):
        raise ValueError("Colle d'abord le jeton du bot dans le site (l'option ne s'applique pas au jeton du .env)")
    if membres is not None:
        conf["membres"] = bool(membres)
    _ecrire_config(conf)
    demarrer(deja_verifie=verifie)
    from Services import journal

    journal.noter("info", "connexion", "Bot Discord réglé depuis le site")
    return etat()


def supprimer() -> dict:
    _ecrire_config(None)
    demarrer()  # sans jeton (ou avec celui du .env) : l'ancienne boucle s'arrête
    from Services import journal

    journal.noter("avertissement", "connexion", "Bot Discord retiré : vérification régulière des accès seulement")
    return etat()


# --- Ce que fait le bot ---------------------------------------------------------------------
def retirer_acces(guild_id: str, discord_id: str, raison: str) -> bool:
    """La personne n'est plus sur ce serveur Discord : plus d'accès par lui, tout de suite."""
    from Api import auth
    from Services import evenements, journal

    with connexion_db() as db:
        n = db.execute(
            """UPDATE membres m SET present = FALSE
               FROM utilisateurs u, serveurs sv
               WHERE m.utilisateur_id = u.id AND m.serveur_id = sv.id
                 AND u.discord_id = %s AND sv.guild_id = %s AND m.present""",
            [str(discord_id), str(guild_id)],
        ).rowcount
    auth.oublier_discord(str(discord_id))  # la prochaine requête redemande à Discord
    if n:
        journal.noter("avertissement", "connexion", f"Discord {discord_id} {raison} du serveur {guild_id} : accès retiré")
        evenements.publier("acces")  # les pages ouvertes revérifient l'accès tout de suite
    return bool(n)


def _boucle(generation: int, jeton: str, intents: int, verifier: bool = True) -> None:
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

    from Services import journal

    if verifier:  # nom et id du bot (lien d'invitation), sans retarder le démarrage du site
        try:
            u = _verifier_jeton(jeton)
            if generation == _generation:
                _etat.update(nom=u.get("username"), id=u.get("id"))
        except ValueError as e:
            if generation == _generation:
                _etat["derniere_erreur"] = str(e)

    attente = 5
    while generation == _generation:
        try:
            with connect(PASSERELLE, open_timeout=20, max_size=2**22) as ws:
                bonjour = json.loads(ws.recv(timeout=30))
                intervalle = bonjour["d"]["heartbeat_interval"] / 1000
                ws.send(json.dumps({"op": 2, "d": {"token": jeton, "intents": intents,
                                                   "properties": {"os": "linux", "browser": "dinos-tracking",
                                                                  "device": "dinos-tracking"}}}))
                sequence = None
                prochain_battement = time.monotonic() + intervalle * random.random()
                while generation == _generation:
                    if time.monotonic() >= prochain_battement:
                        ws.send(json.dumps({"op": 1, "d": sequence}))
                        prochain_battement = time.monotonic() + intervalle
                    try:
                        brut = ws.recv(timeout=min(2.0, max(0.2, prochain_battement - time.monotonic())))
                    except TimeoutError:
                        continue
                    msg = json.loads(brut)
                    if msg.get("s") is not None:
                        sequence = msg["s"]
                    op, t, d = msg.get("op"), msg.get("t"), msg.get("d") or {}
                    if op == 1:  # Discord demande un battement tout de suite
                        prochain_battement = 0
                    elif op in (7, 9):  # reconnexion demandée / session invalide
                        break
                    elif t == "READY":
                        moi = d.get("user") or {}
                        _etat.update(connecte=True, derniere_erreur=None, nom=moi.get("username") or _etat["nom"],
                                     id=moi.get("id") or _etat["id"])
                        attente = 5
                        journal.noter("info", "connexion", "Bot Discord connecté : bannissements suivis en direct")
                    elif t == "GUILD_BAN_ADD":
                        retirer_acces(d.get("guild_id"), (d.get("user") or {}).get("id"), "banni")
                    elif t == "GUILD_MEMBER_REMOVE":
                        retirer_acces(d.get("guild_id"), (d.get("user") or {}).get("id"), "parti ou expulsé")
        except ConnectionClosed as e:
            code = e.rcvd.code if getattr(e, "rcvd", None) else None
            if code in (4004, 4013, 4014):  # jeton faux / intents refusés : inutile d'insister
                messages = {4004: "jeton du bot refusé", 4013: "intents invalides",
                            4014: "« Server Members Intent » non activé dans le portail Discord"}
                if generation == _generation:
                    _etat.update(connecte=False, derniere_erreur=messages[code])
                    journal.noter("erreur", "connexion", f"Bot Discord arrêté : {messages[code]}")
                return
            if generation == _generation:
                _etat.update(connecte=False, derniere_erreur=f"connexion fermée ({code})")
        except Exception as e:
            if generation == _generation:
                _etat.update(connecte=False, derniere_erreur=type(e).__name__)
        if generation != _generation:
            return
        _etat["connecte"] = False
        time.sleep(attente)
        attente = min(attente * 2, 300)


def demarrer(deja_verifie: dict | None = None) -> None:
    """(Re)lance le bot s'il y a un jeton (site, sinon .env). Sans jeton : la vérification régulière suffit."""
    global _generation
    jeton, membres, _ = _config_active()
    with _verrou:
        _generation += 1
        generation = _generation
    _etat.update(actif=bool(jeton), connecte=False, derniere_erreur=None)
    if not jeton:
        _etat.update(nom=None, id=None)
        return
    if deja_verifie:  # jeton vérifié à l'instant par enregistrer() : pas une 2e fois
        _etat.update(nom=deja_verifie.get("username"), id=deja_verifie.get("id"))
    intents = INTENT_MODERATION | (INTENT_MEMBRES if membres else 0)
    threading.Thread(target=_boucle, args=(generation, jeton, intents, not deja_verifie), daemon=True, name="bot-discord").start()
