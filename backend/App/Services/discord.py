"""Intégrations Discord, SERVEUR PAR SERVEUR (Administration > Intégrations).

Chaque serveur du site a deux salons possibles, chacun avec son webhook :
- admins       : le salon des admins du serveur
- utilisateurs : le salon de tout le monde (les VA)

Isolation :
- un webhook n'est accepté que s'il appartient au serveur Discord de CE serveur (guild_id vérifié) ;
- l'adresse est chiffrée en base et ne repart jamais vers le navigateur ;
- un message ne parle que des comptes suivis sur ce serveur, et ne mentionne que des membres de ce serveur ;
- chaque message de la file porte son serveur : il ne peut partir que vers les salons de ce serveur.

Ce qui part (discord_routage, réglé par serveur) : résumé du soir, top de la semaine, publication hors norme,
et chaque alerte (alerte:<id>). Pour chaque message, on choisit qui est mentionné (notifié) : le propriétaire du
compte (le VA), son TL, les admins du serveur, et des rôles Discord ajoutés à la main. Un même problème n'est envoyé qu'une fois
(discord_envoyes) : il repart seulement s'il se règle puis revient.
"""

import re
import threading
import time
from datetime import timedelta

import requests
from psycopg.types.json import Jsonb

from database import connexion_db
from Services import analyse
from Services.chiffrement import chiffrer, dechiffrer
from Services.liens import lien_compte, lien_publication
from Services.suivi import Contexte
from Services.temps import fuseau, lire_heure, maintenant

SALONS = ("admins", "utilisateurs")
CLES_FIXES = ("resume", "semaine", "hors_norme", "pub_suivie")
# Résumés : @everyone par défaut (décochable dans Intégrations). Pour les pubs suivies : seulement le bilan.
EVERYONE_PAR_DEFAUT = ("resume", "semaine", "pub_suivie")
# Alertes « état » (un problème qui dure) : envoyées une seule fois tant que le problème dure
TYPES_UNE_FOIS = ("sans_pub", "vues_baisse", "releve_rate", "prive", "va_min", "sans_story")
URL_WEBHOOK = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api(?:/v\d+)?/webhooks/(\d{5,25})/([\w-]{20,200})/?$")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
VERT, VIOLET = 0x1D9E75, 0x7F77DD
DEFAUTS = {"resume": {"heure": "22:00"}, "semaine": {"jour": 0, "heure": "10:00"}, "hors_norme": {"ratio": 3}, "pub_suivie": {}}
ORANGE, BLEU = 0xBA7517, 0x378ADD


# --- Petits outils --------------------------------------------------------------------
def _compact(n: float | int | None) -> str:
    n = n or 0
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.1f} M".replace(".", ",").replace(",0 ", " ")
    if abs(n) >= 10_000:
        return f"{round(n / 1000)} k"
    if abs(n) >= 1000:
        return f"{n / 1000:.1f} k".replace(".", ",").replace(",0 ", " ")
    return str(round(n))


def _signe(n: float | int | None) -> str:
    n = round(n or 0)
    return f"+{n:,}".replace(",", " ") if n > 0 else f"{n:,}".replace(",", " ")


def _couleur(hexa: str | None) -> int:
    try:
        return int((hexa or "#888780").lstrip("#"), 16)
    except ValueError:
        return 0x888780


def _ctx(serveur_id: int) -> Contexte:
    """Tous les comptes suivis sur CE serveur seulement."""
    return Contexte(utilisateur_id=0, serveurs=[serveur_id], developpeur=True)


def _mention(db, serveur_id: int, utilisateur_id: int | None) -> str | None:
    """L'identifiant Discord de la personne, seulement si elle est membre de ce serveur."""
    if not utilisateur_id:
        return None
    r = db.execute(
        """SELECT u.discord_id FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
           WHERE m.serveur_id = %s AND m.utilisateur_id = %s AND m.present AND m.actif""",
        [serveur_id, utilisateur_id],
    ).fetchone()
    return r["discord_id"] if r and r["discord_id"] and r["discord_id"].isdigit() else None


# --- Salons (webhooks) -------------------------------------------------------------------
def _verifier_webhook(url: str, guild_id: str) -> dict:
    """Le webhook existe et appartient bien au serveur Discord de ce serveur."""
    url = url.strip()
    if not URL_WEBHOOK.match(url):
        raise ValueError("Ce n'est pas une adresse de webhook Discord (https://discord.com/api/webhooks/...)")
    try:
        r = requests.get(url, timeout=10)
    except requests.RequestException:
        raise ValueError("Discord ne répond pas, réessaie dans un moment") from None
    if r.status_code in (401, 404):
        raise ValueError("Webhook introuvable : il a peut-être été supprimé sur Discord")
    if not r.ok:
        raise ValueError(f"Discord a refusé le webhook ({r.status_code})")
    infos = r.json()
    if str(infos.get("guild_id")) != str(guild_id):
        raise ValueError("Ce webhook est sur un autre serveur Discord que celui-ci")
    return infos


def enregistrer_salon(serveur_id: int, salon: str, url: str) -> dict:
    if salon not in SALONS:
        raise ValueError("Salon inconnu")
    with connexion_db() as db:
        sv = db.execute("SELECT guild_id FROM serveurs WHERE id = %s", [serveur_id]).fetchone()
    if sv is None:
        raise LookupError("Serveur introuvable")
    infos = _verifier_webhook(url, sv["guild_id"])
    url = url.strip().rstrip("/")
    with connexion_db() as db:
        db.execute(
            """INSERT INTO discord_salons (serveur_id, salon, url, fin, nom, salon_id)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (serveur_id, salon) DO UPDATE SET url = EXCLUDED.url, fin = EXCLUDED.fin, nom = EXCLUDED.nom,
                 salon_id = EXCLUDED.salon_id, derniere_erreur = NULL, erreur_le = NULL, cree_le = now()""",
            [serveur_id, salon, chiffrer(url), url[-4:], infos.get("name"), str(infos.get("channel_id") or "")],
        )
        # Les messages en attente pour l'ancien webhook partent vers le nouveau (même serveur, même salon)
        _reprendre(db)
    _tourner_bientot()
    return etat(serveur_id)


def couper_salon(serveur_id: int, salon: str) -> None:
    with connexion_db() as db:
        db.execute("DELETE FROM discord_salons WHERE serveur_id = %s AND salon = %s", [serveur_id, salon])
        db.execute("DELETE FROM discord_file WHERE serveur_id = %s AND salon = %s", [serveur_id, salon])


def _poster(url: str, contenu: dict) -> requests.Response:
    return requests.post(url, params={"wait": "true"}, json=contenu, timeout=15)


def tester(serveur_id: int, salon: str, mentionner: str | None = None) -> None:
    """Envoie tout de suite un message de test (erreur claire si ça ne passe pas).
    mentionner : l'identifiant Discord de la personne qui teste, mentionnée pour vérifier qu'elle reçoit bien la notification."""
    with connexion_db() as db:
        s = db.execute("SELECT * FROM discord_salons WHERE serveur_id = %s AND salon = %s", [serveur_id, salon]).fetchone()
        nom = db.execute("SELECT nom FROM serveurs WHERE id = %s", [serveur_id]).fetchone()
    if s is None:
        raise LookupError("Salon pas encore branché")
    texte = "salon des admins" if salon == "admins" else "salon des utilisateurs"
    personne = [mentionner] if mentionner and str(mentionner).isdigit() else []
    contenu = {"embeds": [{
        "title": "Message de test", "color": VERT,
        "description": f"Dinos Tracking est bien branché sur ce {texte} ({(nom or {}).get('nom') or 'serveur'})."
                       + (" Tu dois avoir reçu une notification : les mentions marchent." if personne else ""),
    }], "allowed_mentions": {"parse": [], "users": personne}}
    if personne:
        contenu["content"] = f"<@{personne[0]}> test de mention"
    r = _poster(dechiffrer(s["url"]), contenu)
    _noter_resultat(serveur_id, salon, r)
    if not r.ok:
        raise ValueError(_texte_erreur(r))


def _texte_erreur(r: requests.Response) -> str:
    if r.status_code in (401, 404):
        return "Webhook supprimé sur Discord : rebranche le salon"
    if r.status_code == 429:
        return "Discord demande d'attendre un peu (trop de messages)"
    return f"Discord a refusé le message ({r.status_code})"


def _noter_resultat(serveur_id: int, salon: str, r: requests.Response) -> None:
    with connexion_db() as db:
        if r.ok:
            db.execute("""UPDATE discord_salons SET dernier_envoi = now(), derniere_erreur = NULL, erreur_le = NULL
                          WHERE serveur_id = %s AND salon = %s""", [serveur_id, salon])
        elif r.status_code != 429:
            db.execute("""UPDATE discord_salons SET derniere_erreur = %s, erreur_le = now()
                          WHERE serveur_id = %s AND salon = %s""", [_texte_erreur(r), serveur_id, salon])


# --- Réglages du serveur ---------------------------------------------------------------------
def etat(serveur_id: int) -> dict:
    """Ce que la page Intégrations affiche pour un serveur (jamais l'adresse du webhook)."""
    from Services import alertes

    with connexion_db() as db:
        salons = db.execute(
            """SELECT salon, fin, nom, dernier_envoi, derniere_erreur, erreur_le, cree_le
               FROM discord_salons WHERE serveur_id = %s""", [serveur_id]).fetchall()
        routage = db.execute("SELECT * FROM discord_routage WHERE serveur_id = %s", [serveur_id]).fetchall()
        attente = db.execute("SELECT salon, count(*) AS n FROM discord_file WHERE serveur_id = %s GROUP BY salon",
                             [serveur_id]).fetchall()
        sans_discord = db.execute(
            """SELECT count(*) AS n FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
               WHERE m.serveur_id = %s AND m.present AND m.actif AND u.derniere_connexion IS NULL""", [serveur_id]).fetchone()["n"]
        roles = db.execute("SELECT role_id, nom FROM discord_roles WHERE serveur_id = %s ORDER BY lower(nom)", [serveur_id]).fetchall()
    par_cle = {r["cle"]: r for r in routage}
    lignes = {}
    for cle in CLES_FIXES:
        r = par_cle.get(cle)
        lignes[cle] = {"admins": bool(r and r["admins"]), "utilisateurs": bool(r and r["utilisateurs"]),
                       "mentions": _mentions_de(r, cle), "params": {**DEFAUTS[cle], **((r or {}).get("params") or {})}}
    liste_alertes = []
    for a in alertes.lister([serveur_id]):
        r = par_cle.get(f"alerte:{a['id']}")
        liste_alertes.append({
            "id": a["id"], "nom": a["nom"], "type": a["type"], "couleur": a["couleur"], "params": a["params"],
            "actif": a["actif"], "tous_serveurs": a["serveur_id"] is None,
            "admins": bool(r and r["admins"]), "utilisateurs": bool(r and r["utilisateurs"]), "mentions": _mentions_de(r),
            "mention": _mentions_de(r)["proprietaire"],
        })
    en_attente = {x["salon"]: x["n"] for x in attente}
    return {
        "salons": {s["salon"]: {**s, "en_attente": en_attente.get(s["salon"], 0)} for s in salons},
        "routage": lignes,
        "alertes": liste_alertes,
        "membres_jamais_connectes": sans_discord,
        "roles": roles,
    }


def _mentions_de(route: dict | None, cle: str | None = None) -> dict:
    """Qui est mentionné pour ce message (anciens réglages « mentionner le VA » compris).
    everyone : seulement pour les résumés (et le bilan des pubs suivies), coché par défaut."""
    cle = cle or (route or {}).get("cle")
    m = dict((route or {}).get("mentions") or {})
    if not m and route and route.get("mention"):
        m = {"proprietaire": True}
    if cle == "pub_suivie" and not route:  # pas encore réglé : le VA et son TL
        m = {"proprietaire": True, "tl": True}
    return {"proprietaire": bool(m.get("proprietaire")), "tl": bool(m.get("tl")), "admins": bool(m.get("admins")),
            "roles": [str(x) for x in (m.get("roles") or [])],
            "everyone": bool(m.get("everyone", cle in EVERYONE_PAR_DEFAUT)) if cle in EVERYONE_PAR_DEFAUT else False}


ROLE_ID = re.compile(r"^\d{15,25}$")


def ajouter_role(serveur_id: int, nom: str, role_id: str) -> dict:
    nom, role_id = (nom or "").strip().lstrip("@")[:40], (role_id or "").strip()
    if not nom or not ROLE_ID.match(role_id):
        raise ValueError("Il faut un nom et l'identifiant du rôle (que des chiffres)")
    with connexion_db() as db:
        db.execute("""INSERT INTO discord_roles (serveur_id, role_id, nom) VALUES (%s, %s, %s)
                      ON CONFLICT (serveur_id, role_id) DO UPDATE SET nom = EXCLUDED.nom""", [serveur_id, role_id, nom])
    return etat(serveur_id)


def retirer_role(serveur_id: int, role_id: str) -> dict:
    with connexion_db() as db:
        db.execute("DELETE FROM discord_roles WHERE serveur_id = %s AND role_id = %s", [serveur_id, role_id])
        # Il n'est plus mentionné nulle part sur ce serveur
        db.execute("""UPDATE discord_routage SET mentions = jsonb_set(mentions, '{roles}',
                          coalesce((SELECT jsonb_agg(x) FROM jsonb_array_elements_text(mentions -> 'roles') x WHERE x <> %s), '[]'))
                      WHERE serveur_id = %s AND mentions ? 'roles'""", [role_id, serveur_id])
    return etat(serveur_id)


def regler(serveur_id: int, cle: str, admins: bool, utilisateurs: bool, mention: bool, params: dict | None,
           mentions: dict | None = None) -> dict:
    """mentions=None (ex. depuis Contrôle) : seul « propriétaire » suit `mention`, le reste ne bouge pas."""
    from Services import alertes

    if cle.startswith("alerte:"):
        try:
            a = alertes.lire(int(cle.split(":", 1)[1]))
        except (ValueError, LookupError):
            raise LookupError("Alerte introuvable") from None
        if a["serveur_id"] not in (None, serveur_id):
            raise PermissionError("Cette alerte appartient à un autre serveur")
        params = {}
    elif cle in CLES_FIXES:
        p = {**DEFAUTS[cle], **(params or {})}
        if "heure" in p:
            p["heure"] = lire_heure(str(p["heure"])).strftime("%H:%M")
        if cle == "semaine":
            p["jour"] = int(p["jour"])
            if not 0 <= p["jour"] <= 6:
                raise ValueError("Jour inconnu")
        if cle == "hors_norme":
            p["ratio"] = float(p["ratio"])
            if not 1.5 <= p["ratio"] <= 20:
                raise ValueError("Le seuil doit être entre 1,5 et 20 fois l'habitude")
        params = {k: p[k] for k in DEFAUTS[cle]}
    else:
        raise ValueError("Message inconnu")
    with connexion_db() as db:
        actuel = db.execute("SELECT * FROM discord_routage WHERE serveur_id = %s AND cle = %s", [serveur_id, cle]).fetchone()
        m = _mentions_de(actuel, cle)
        if mentions is None:
            m["proprietaire"] = bool(mention)
        else:
            connus = {r["role_id"] for r in db.execute("SELECT role_id FROM discord_roles WHERE serveur_id = %s", [serveur_id]).fetchall()}
            roles = [str(x) for x in (mentions.get("roles") or [])]
            if set(roles) - connus:
                raise ValueError("Rôle Discord inconnu sur ce serveur : ajoute-le d'abord")
            m = {"proprietaire": bool(mentions.get("proprietaire")), "tl": bool(mentions.get("tl")),
                 "admins": bool(mentions.get("admins")), "roles": list(dict.fromkeys(roles)),
                 "everyone": bool(mentions.get("everyone")) and cle in EVERYONE_PAR_DEFAUT}
        db.execute(
            """INSERT INTO discord_routage (serveur_id, cle, admins, utilisateurs, mention, params, mentions)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (serveur_id, cle) DO UPDATE SET admins = EXCLUDED.admins, utilisateurs = EXCLUDED.utilisateurs,
                 mention = EXCLUDED.mention, params = EXCLUDED.params, mentions = EXCLUDED.mentions""",
            [serveur_id, cle, admins, utilisateurs, m["proprietaire"], Jsonb(params), Jsonb(m)],
        )
        if cle.startswith("alerte:") and (admins or utilisateurs):
            _reprendre(db, int(cle.split(":", 1)[1]))
    _tourner_bientot()
    return etat(serveur_id)


def _reprendre(db, alerte_id: int | None = None) -> None:
    """Les problèmes en cours (et les événements des dernières 24 h) repassent par Discord :
    utile quand on vient de cocher une alerte ou de brancher un salon. discord_envoyes évite les doublons."""
    db.execute(
        """UPDATE notifications n SET discord_traite = FALSE FROM alertes a
           WHERE a.id = n.alerte_id AND n.discord_traite AND (%s::int IS NULL OR a.id = %s)
             AND (a.type = ANY(%s) OR n.cree_le > now() - interval '1 day')""",
        [alerte_id, alerte_id, list(TYPES_UNE_FOIS)],
    )


def _tourner_bientot() -> None:
    """Prépare les messages tout de suite, sans attendre la boucle des alertes (2 minutes)."""
    threading.Thread(target=tourner, daemon=True, name="discord-maintenant").start()


# --- Mise en file -------------------------------------------------------------------------------
def _salons_actifs(db) -> dict[int, set[str]]:
    res: dict[int, set[str]] = {}
    # Serveur désactivé : ses salons ne reçoivent plus rien
    for s in db.execute("""SELECT d.serveur_id, d.salon FROM discord_salons d
                           JOIN serveurs sv ON sv.id = d.serveur_id AND sv.actif""").fetchall():
        res.setdefault(s["serveur_id"], set()).add(s["salon"])
    return res


def _routage(db) -> dict[tuple[int, str], dict]:
    return {(r["serveur_id"], r["cle"]): r for r in db.execute("SELECT * FROM discord_routage").fetchall()}


def _deja(db, serveur_id: int, cle: str) -> bool:
    """Marque comme envoyé ; True si c'était déjà fait."""
    return db.execute(
        "INSERT INTO discord_envoyes (serveur_id, cle) VALUES (%s, %s) ON CONFLICT DO NOTHING", [serveur_id, cle]
    ).rowcount == 0


Qui = tuple[list[str], list[str]]  # (identifiants Discord des personnes, identifiants des rôles)


def _qui(db, serveur_id: int, route: dict, va_ids: list[int | None]) -> Qui:
    """Qui mentionner pour une carte : le(s) VA concerné(s), leur TL, les admins, des rôles Discord.
    Seulement des membres de CE serveur, et seulement des rôles ajoutés pour ce serveur."""
    m = _mentions_de(route)
    vas = [v for v in va_ids if v]
    personnes: list[str | None] = []
    if m["proprietaire"]:
        personnes += [_mention(db, serveur_id, v) for v in vas]
    if m["tl"] and vas:
        personnes += [r["discord_id"] for r in db.execute(
            """SELECT DISTINCT u.discord_id FROM membres va
               JOIN membres t ON t.serveur_id = va.serveur_id AND t.groupe_id = va.groupe_id AND t.role = 'tl' AND t.present AND t.actif
               JOIN utilisateurs u ON u.id = t.utilisateur_id
               WHERE va.serveur_id = %s AND va.utilisateur_id = ANY(%s) AND va.groupe_id IS NOT NULL""", [serveur_id, vas]).fetchall()]
    if m["admins"]:
        personnes += [r["discord_id"] for r in db.execute(
            """SELECT u.discord_id FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
               WHERE m.serveur_id = %s AND m.role = 'admin' AND m.present AND m.actif""", [serveur_id]).fetchall()]
    roles = []
    if m["roles"]:
        connus = {r["role_id"] for r in db.execute("SELECT role_id FROM discord_roles WHERE serveur_id = %s", [serveur_id]).fetchall()}
        roles = [r for r in m["roles"] if r in connus]
    return [p for p in dict.fromkeys(personnes) if p and p.isdigit()], roles


def _mettre_en_file(db, serveur_id: int, salon: str, embeds: list[dict], mentions: list[Qui], everyone: bool = False) -> None:
    """Un ou plusieurs messages (10 cartes au plus par message), vers UN salon de UN serveur.
    `mentions` : une par carte (même ordre), ou une seule pour toutes (résumés).
    everyone : @everyone sur le 1er message (résumés et bilans seulement, réglé dans Intégrations)."""
    for i in range(0, len(embeds), 10):
        bloc = embeds[i:i + 10]
        qui = mentions[i:i + 10] if len(mentions) == len(embeds) else (mentions if i == 0 else [])
        personnes = list(dict.fromkeys(p for q in qui for p in q[0]))[:100]
        roles = list(dict.fromkeys(r for q in qui for r in q[1]))[:100]
        # Seuls ces personnes et ces rôles peuvent être notifiés ; @everyone seulement si demandé (jamais @here)
        tous = everyone and i == 0
        contenu = {"embeds": bloc, "allowed_mentions": {"parse": ["everyone"] if tous else [], "users": personnes, "roles": roles}}
        if personnes or roles or tous:
            contenu["content"] = " ".join((["@everyone"] if tous else []) + [f"<@&{r}>" for r in roles] + [f"<@{p}>" for p in personnes])
        db.execute("INSERT INTO discord_file (serveur_id, salon, contenu) VALUES (%s, %s, %s)",
                   [serveur_id, salon, Jsonb(contenu)])


def _cibles(route: dict | None, salons: set[str]) -> list[str]:
    if not route:
        return []
    return [s for s in SALONS if route[s] and s in salons]


# --- Notifications des alertes -------------------------------------------------------------------
def _traiter_notifications(db) -> None:
    salons = _salons_actifs(db)
    routage = _routage(db)
    notifs = db.execute(
        """SELECT n.*, a.nom AS alerte_nom, a.couleur, a.type, a.serveur_id AS alerte_serveur, a.params AS alerte_params,
                  c.username, coalesce(u.nom, u.username) AS personne, p.code, p.type AS type_pub
           FROM notifications n JOIN alertes a ON a.id = n.alerte_id
           LEFT JOIN comptes_instagram c ON c.id = n.compte_id
           LEFT JOIN publications p ON p.pk = n.pk
           LEFT JOIN utilisateurs u ON u.id = n.utilisateur_id
           WHERE NOT n.discord_traite ORDER BY n.id LIMIT 500"""
    ).fetchall()
    if not notifs:
        return
    lots: dict[tuple[int, str], tuple[list, list]] = {}
    for n in notifs:
        if n["serveur_id"]:
            serveurs = [n["serveur_id"]]
        else:
            serveurs = [r["serveur_id"] for r in db.execute(
                "SELECT serveur_id FROM suivis WHERE compte_id = %s AND actif", [n["compte_id"]]).fetchall()]
        if n["alerte_serveur"]:
            serveurs = [s for s in serveurs if s == n["alerte_serveur"]]  # alerte d'un serveur : ce serveur seulement
        for sv in serveurs:
            route = routage.get((sv, f"alerte:{n['alerte_id']}"))
            cibles = _cibles(route, salons.get(sv, set()))
            if not cibles:
                continue
            if n["type"] in TYPES_UNE_FOIS:
                cle = f"a{n['alerte_id']}:" + (f"c{n['compte_id']}" if n["compte_id"] else f"u{n['utilisateur_id']}")
            else:
                cle = f"n{n['id']}"
            # Une seule fois PAR SALON (un salon branché plus tard reçoit quand même les problèmes en cours)
            cibles = [s for s in cibles if not _deja(db, sv, f"{s}:{cle}")]
            if not cibles:
                continue
            # Le VA de ce compte SUR CE serveur (ou la personne de la notification)
            if n["compte_id"]:
                p = db.execute("SELECT s.proprietaire_id, coalesce(u.nom, u.username) AS nom FROM suivis s "
                               "LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id WHERE s.serveur_id = %s AND s.compte_id = %s",
                               [sv, n["compte_id"]]).fetchone() or {}
                va_id, va_nom = p.get("proprietaire_id"), p.get("nom")
            else:
                va_id, va_nom = n["utilisateur_id"], n["personne"]
            titre = f"{n['alerte_nom']} · @{n['username']}" if n["username"] else f"{n['alerte_nom']} · {va_nom or ''}"
            message = n["message"]
            if n["username"] and message.startswith(f"@{n['username']} "):
                message = message[len(n["username"]) + 2:]
                message = message[:1].upper() + message[1:]
            embed = {"title": titre[:250], "description": message[:2000], "color": _couleur(n["couleur"]),
                     "timestamp": n["cree_le"].isoformat()}
            if n["type"] == "decolle":
                pa = n["alerte_params"] or {}
                if int(pa.get("relances", 0)) > 0:
                    embed["description"] += f". Relevé de nouveau dans {pa.get('delai', 30)} min, puis toutes les {pa.get('intervalle', 30)} min."
            if n["code"]:
                embed["url"] = lien_publication(n["code"], n["type_pub"])
            elif n["username"]:
                embed["url"] = lien_compte(n["username"])
            if n["username"]:
                if va_nom:
                    embed["footer"] = {"text": f"VA : {va_nom}"}
            mention = _qui(db, sv, route, [va_id])
            for salon in cibles:
                lot = lots.setdefault((sv, salon), ([], []))
                lot[0].append(embed)
                lot[1].append(mention)
    for (sv, salon), (embeds, mentions) in lots.items():
        _mettre_en_file(db, sv, salon, embeds, mentions)
    db.execute("UPDATE notifications SET discord_traite = TRUE WHERE id = ANY(%s)", [[n["id"] for n in notifs]])


def _nettoyer(db) -> None:
    """Problème réglé (sa notification a disparu) : il pourra repartir s'il revient."""
    actuelles = {(r["alerte_id"], r["compte_id"], r["utilisateur_id"])
                 for r in db.execute("SELECT DISTINCT alerte_id, compte_id, utilisateur_id FROM notifications").fetchall()}
    comptes = {(a, c) for a, c, _ in actuelles if c}
    personnes = {(a, u) for a, c, u in actuelles if not c}
    for r in db.execute("SELECT serveur_id, cle FROM discord_envoyes WHERE cle ~ '^[a-z]+:a[0-9]+:[cu][0-9]+$'").fetchall():
        a, x = r["cle"].split(":", 1)[1][1:].split(":")
        cle = (int(a), int(x[1:]))
        if cle not in (comptes if x[0] == "c" else personnes):
            db.execute("DELETE FROM discord_envoyes WHERE serveur_id = %s AND cle = %s", [r["serveur_id"], r["cle"]])
    db.execute("DELETE FROM discord_envoyes WHERE envoye_le < now() - interval '60 days' AND cle !~ '^[a-z]+:a[0-9]+:'")
    db.execute("DELETE FROM discord_file WHERE cree_le < now() - interval '1 day'")


# --- Résumé du soir, top de la semaine -------------------------------------------------------------
def _resume(db, sv: int, ici, route: dict) -> tuple[list[dict], list[str]]:
    """`ici` : l'heure PRÉVUE du résumé (envoyé à 00:05 pour 23:55 : c'est bien la journée d'hier qui est résumée)."""
    t = analyse.top(_ctx(sv), 1, fin=ici.date())
    total = t["serveurs"][0]["actuel"] if t["serveurs"] else {"vues": 0, "abonnes": 0}
    minuit = ici.replace(hour=0, minute=0, second=0, microsecond=0)
    nouvelles = db.execute(
        """SELECT count(*) AS n FROM publications p JOIN suivis s ON s.compte_id = p.compte_id AND s.serveur_id = %s AND s.actif
           WHERE p.publie_le >= %s AND p.publie_le < %s""", [sv, minuit, minuit + timedelta(days=1)]).fetchone()["n"]
    vas = sorted((l for l in t["va"] if l["actuel"]["vues"] > 0), key=lambda l: -l["actuel"]["vues"])[:3]
    comptes = sorted(t["comptes"], key=lambda l: -l["actuel"]["vues"])[:1]
    champs = [
        {"name": "Vues gagnées", "value": _compact(total["vues"]), "inline": True},
        {"name": "Abonnés", "value": _signe(total["abonnes"]), "inline": True},
        {"name": "Nouvelles publications", "value": str(nouvelles), "inline": True},
    ]
    if vas:
        champs.append({"name": "Top VA", "value": "\n".join(
            f"{i + 1}. {l['nom']} · {_compact(l['actuel']['vues'])} vues · {_signe(l['actuel']['abonnes'])}" for i, l in enumerate(vas))})
    if comptes and comptes[0]["actuel"]["vues"] > 0:
        c = comptes[0]
        champs.append({"name": "Compte du jour", "value": f"{c['nom']} · {_compact(c['actuel']['vues'])} vues"})
    embed = {"title": f"Résumé du {ici.day} {MOIS[ici.month - 1]}", "color": VERT, "fields": champs}
    return [embed], [_qui(db, sv, route, [l["id"] for l in vas])]


def _semaine(db, sv: int, route: dict) -> tuple[list[dict], list[str]]:
    t = analyse.top(_ctx(sv), 7)
    tot = t["serveurs"][0] if t["serveurs"] else {"actuel": {"vues": 0, "abonnes": 0}, "avant": {"vues": 0}}
    evol = ""
    if tot["avant"]["vues"]:
        evol = f" · {_signe((tot['actuel']['vues'] - tot['avant']['vues']) / abs(tot['avant']['vues']) * 100)} %"
    pubs = db.execute(
        """SELECT count(*) AS n FROM publications p JOIN suivis s ON s.compte_id = p.compte_id AND s.serveur_id = %s AND s.actif
           WHERE p.publie_le >= now() - interval '7 days'""", [sv]).fetchone()["n"]
    sans_pub = db.execute(
        """SELECT count(*) AS n FROM suivis s WHERE s.serveur_id = %s AND s.actif AND NOT EXISTS
             (SELECT 1 FROM publications p WHERE p.compte_id = s.compte_id AND p.publie_le >= now() - interval '3 days')""",
        [sv]).fetchone()["n"]
    champs = [
        {"name": "Vues gagnées", "value": _compact(tot["actuel"]["vues"]) + evol, "inline": True},
        {"name": "Abonnés", "value": _signe(tot["actuel"]["abonnes"]), "inline": True},
        {"name": "Publications", "value": str(pubs), "inline": True},
    ]
    lignes = []
    equipes = sorted(t["equipes"], key=lambda l: -l["actuel"]["vues"])
    if equipes and equipes[0]["actuel"]["vues"] > 0:
        lignes.append(f"Meilleure équipe : {equipes[0]['nom']} · {_compact(equipes[0]['actuel']['vues'])} vues")
    vas = sorted((l for l in t["va"] if l["actuel"]["vues"] > 0), key=lambda l: -l["actuel"]["vues"])[:3]
    if vas:
        lignes.append("Top VA : " + ", ".join(f"{l['nom']} ({_compact(l['actuel']['vues'])})" for l in vas))
    croissance = sorted((l for l in t["comptes"] if l["actuel"]["croissance"] is not None), key=lambda l: -l["actuel"]["croissance"])
    if croissance and croissance[0]["actuel"]["croissance"] > 0:
        c = croissance[0]
        lignes.append(f"Plus forte croissance : {c['nom']} · +{str(c['actuel']['croissance']).replace('.', ',')} %")
    if sans_pub:
        lignes.append(f"À surveiller : {sans_pub} compte{'s' if sans_pub > 1 else ''} sans pub depuis 3 jours")
    if lignes:
        champs.append({"name": "La semaine", "value": "\n".join(lignes)})
    return [{"title": "Top de la semaine", "color": VERT, "fields": champs}], [_qui(db, sv, route, [l["id"] for l in vas])]


def _programmes(db, ici) -> None:
    salons = _salons_actifs(db)
    routage = _routage(db)
    for sv, ses_salons in salons.items():
        for cle in ("resume", "semaine"):
            route = routage.get((sv, cle))
            cibles = _cibles(route, ses_salons)
            if not cibles:
                continue
            p = {**DEFAUTS[cle], **(route["params"] or {})}
            h = lire_heure(p["heure"])
            # L'heure prévue aujourd'hui, ou hier si on est encore dans la fenêtre de 3 h après minuit (ex. prévu à 23:55)
            prevu = next((x for x in (ici.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0) - timedelta(days=d)
                                      for d in (0, 1)) if x <= ici < x + timedelta(hours=3)), None)
            if prevu is None:
                continue
            if cle == "semaine" and prevu.weekday() != int(p["jour"]):
                continue
            iso = prevu.isocalendar()
            cle_envoi = f"resume:{prevu.date()}" if cle == "resume" else f"semaine:{iso[0]}-{iso[1]}"
            cibles = [s for s in cibles if not _deja(db, sv, f"{s}:{cle_envoi}")]
            if not cibles:
                continue
            embeds, mentions = _resume(db, sv, prevu, route) if cle == "resume" else _semaine(db, sv, route)
            for salon in cibles:
                _mettre_en_file(db, sv, salon, embeds, mentions, everyone=_mentions_de(route, cle)["everyone"])


# --- Pubs suivies : décolle (suivi continue), bilan, arrêt ----------------------------------------
def _heure(dt) -> str:
    d = dt.astimezone(fuseau())
    aujourdhui = maintenant().astimezone(fuseau()).date()
    jour = "aujourd'hui" if d.date() == aujourdhui else "demain" if (d.date() - aujourdhui).days == 1 else \
        "hier" if (aujourdhui - d.date()).days == 1 else f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"
    return f"{jour} {d:%H:%M}"


def annoncer_pub_suivie(suivi_id: int, sorte: str) -> None:
    """sorte : decolle (le suivi continue), bilan (suivi terminé), arret (arrêté à la main).
    Le nom du compte et la pub sont le lien ; l'état du suivi est toujours dit. Une seule fois par sorte et par pub."""
    from Services import pubs_suivies

    with connexion_db() as db:
        ps = db.execute(
            """SELECT p.*, c.username, pub.type, pub.legende, pub.vues, pub.likes, s.proprietaire_id,
                      coalesce(u.nom, u.username) AS va_nom
               FROM pubs_suivies p JOIN comptes_instagram c ON c.id = p.compte_id
               LEFT JOIN publications pub ON pub.pk = p.pk
               LEFT JOIN suivis s ON s.compte_id = p.compte_id AND s.serveur_id = p.serveur_id
               LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
               WHERE p.id = %s""", [suivi_id]).fetchone()
        if ps is None:
            return
        sv = ps["serveur_id"]
        route = _routage(db).get((sv, "pub_suivie"))
        cibles = _cibles(route, _salons_actifs(db).get(sv, set()))
        cibles = [s for s in cibles if not _deja(db, sv, f"{s}:pub{suivi_id}:{sorte}")]
        if not cibles:
            return
        points = pubs_suivies.mesures(db, ps["pk"], ps["publie_le"])
        habitude = db.execute(
            """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY vues) AS v FROM publications
               WHERE compte_id = %s AND type IN ('reel', 'video') AND vues IS NOT NULL AND pk <> %s
                 AND publie_le > now() - interval '90 days' AND publie_le < now() - interval '2 days'""",
            [ps["compte_id"], ps["pk"]]).fetchone()["v"]
        legende = (ps["legende"] or "").strip().split("\n")[0][:60]
        nom = f"@{ps['username']}" + (f" · « {legende} »" if legende else "")
        lien = lien_publication(ps["code"], ps["type"])
        vues = ps["vues"]
        fois = f"{vues / habitude:.1f}× un reel normal".replace(".", ",") if vues and habitude else None
        champs = []
        for t, libelle in (("60", "après 1 h"), ("180", "après 3 h"), ("1440", "après 24 h")):
            p = points[t]
            if p["vues"] is not None:
                champs.append({"name": _compact(p["vues"]), "value": libelle + ("" if p["mesure"] else " (estimé)"), "inline": True})
        if sorte == "decolle":
            age_h = max(1, round((maintenant() - ps["publie_le"]).total_seconds() / 3600))
            r = pubs_suivies.reglage()
            suite = (f"Suivi **continue** : prochain relevé {_heure(ps['prochain'])} "
                     f"(relance {ps['relances_faites'] + 1} / {r['relances_max']})") if ps["prochain"] else "Suivi **terminé**"
            embed = {"title": f"{nom} décolle", "url": lien, "color": VERT,
                     "description": f"**{_compact(vues)} vues** en {age_h} h" + (f" · {fois}" if fois else "") + f"\n{suite}",
                     "fields": [{"name": "Publiée", "value": _heure(ps["publie_le"]), "inline": True}]}
            qui = _qui(db, sv, route, [ps["proprietaire_id"]])
            everyone = False
        elif sorte == "bilan":
            cause = f" ({ps['arrete_par']})" if ps["arrete_par"] else ""
            embed = {"title": f"Suivi terminé · {nom}", "url": lien, "color": BLEU,
                     "description": (f"**{_compact(vues)} vues**" + (f" · {fois}" if fois else "") if vues is not None
                                     else f"**{_compact(ps['likes'])} likes**") + cause,
                     "fields": champs}
            qui = _qui(db, sv, route, [ps["proprietaire_id"]])
            everyone = _mentions_de(route, "pub_suivie")["everyone"]
        else:  # arret
            embed = {"title": f"Suivi arrêté · {nom}", "url": lien, "color": ORANGE,
                     "description": f"Arrêté par {ps['arrete_par'] or '?'}" + (f" · {fois}" if fois else ""),
                     "fields": champs}
            qui = ([], [])
            everyone = False
        embed["footer"] = {"text": f"VA : {ps['va_nom'] or '?'}"}
        for salon in cibles:
            _mettre_en_file(db, sv, salon, [embed], [qui], everyone=everyone)


# --- Publications hors norme --------------------------------------------------------------------
def _hors_norme(db) -> None:
    salons = _salons_actifs(db)
    routage = _routage(db)
    for sv, ses_salons in salons.items():
        route = routage.get((sv, "hors_norme"))
        cibles = _cibles(route, ses_salons)
        if not cibles:
            continue
        seuil = float({**DEFAUTS["hors_norme"], **(route["params"] or {})}["ratio"])
        recentes = db.execute(
            """SELECT p.pk, p.code, p.compte_id, p.type, p.vues, p.likes, p.publie_le, c.username,
                      s.proprietaire_id, coalesce(u.nom, u.username) AS va, g.nom AS equipe
               FROM publications p JOIN suivis s ON s.compte_id = p.compte_id AND s.serveur_id = %s AND s.actif
               JOIN comptes_instagram c ON c.id = p.compte_id
               LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
               LEFT JOIN membres m ON m.utilisateur_id = s.proprietaire_id AND m.serveur_id = s.serveur_id
               LEFT JOIN groupes g ON g.id = m.groupe_id
               WHERE p.publie_le >= now() - interval '48 hours'""", [sv]).fetchall()
        embeds, mentions = [], []
        if not recentes:
            continue
        # En une fois (pas une requête par publication) : déjà signalées, et l'habitude de chaque compte
        deja = {r["cle"] for r in db.execute(
            "SELECT cle FROM discord_envoyes WHERE serveur_id = %s AND cle = ANY(%s)",
            [sv, [f"hn:{p['pk']}" for p in recentes]]).fetchall()}
        habitudes = {r["compte_id"]: r for r in db.execute(
            """SELECT compte_id,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY vues) FILTER (WHERE type IN ('reel', 'video') AND vues > 0) AS vues,
                      count(*) FILTER (WHERE type IN ('reel', 'video') AND vues > 0) AS n_vues,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY likes) FILTER (WHERE likes > 0) AS likes,
                      count(*) FILTER (WHERE likes > 0) AS n_likes
               FROM publications WHERE compte_id = ANY(%s)
                 AND publie_le >= now() - interval '90 days' AND publie_le < now() - interval '48 hours'
               GROUP BY compte_id""", [sorted({p["compte_id"] for p in recentes})]).fetchall()}
        for p in recentes:
            sorte = "vues" if p["type"] in ("reel", "video") and p["vues"] else "likes"
            valeur = p[sorte] or 0
            if valeur <= 0 or f"hn:{p['pk']}" in deja:  # déjà signalée sur ce serveur
                continue
            h = habitudes.get(p["compte_id"])
            if h is None or (h[f"n_{sorte}"] or 0) < 3:
                continue
            habitude = float(h[sorte] or 0)
            if not habitude or valeur < seuil * habitude:
                continue
            if _deja(db, sv, f"hn:{p['pk']}"):  # garde atomique (deux tours en même temps)
                continue
            heures = max(1, round((maintenant() - p["publie_le"]).total_seconds() / 3600))
            quoi = "Reel" if p["type"] == "reel" else "Vidéo" if p["type"] == "video" else "Publication"
            ratio = str(round(valeur / habitude, 1)).replace(".", ",")
            pied = " · ".join(x for x in (f"VA : {p['va']}" if p["va"] else None, f"Équipe {p['equipe']}" if p["equipe"] else None) if x)
            embed = {"title": f"{quoi} hors norme · @{p['username']}", "color": VIOLET,
                     "url": lien_publication(p["code"], p["type"]),
                     "description": f"{_compact(valeur)} {sorte} en {heures} h, soit {ratio} × l'habitude du compte."}
            if pied:
                embed["footer"] = {"text": pied}
            embeds.append(embed)
            mentions.append(_qui(db, sv, route, [p["proprietaire_id"]]))
        for salon in cibles:
            if embeds:
                _mettre_en_file(db, sv, salon, embeds, mentions)


# --- Boucle -----------------------------------------------------------------------------------
_verrou_tour = threading.Lock()


def tourner() -> None:
    """Appelé après chaque évaluation des alertes (toutes les 2 minutes), ou tout de suite après un réglage.
    Un seul tour à la fois : deux tours en même temps pourraient se marcher dessus."""
    from Services import journal

    with _verrou_tour:
        ici = maintenant().astimezone(fuseau())
        for etape in (_traiter_notifications, lambda db: _programmes(db, ici), _hors_norme, _nettoyer):
            try:
                with connexion_db() as db:
                    etape(db)
            except Exception as e:
                journal.erreur("discord", "Préparation des messages Discord", e)


def _envoyer_suivant() -> bool:
    """Envoie le plus ancien message prêt. True s'il y en avait un."""
    with connexion_db() as db:
        m = db.execute("SELECT * FROM discord_file WHERE prochain_essai <= now() ORDER BY id LIMIT 1").fetchone()
        if m is None:
            return False
        s = db.execute("SELECT url FROM discord_salons WHERE serveur_id = %s AND salon = %s",
                       [m["serveur_id"], m["salon"]]).fetchone()
        if s is None:  # salon coupé entre-temps
            db.execute("DELETE FROM discord_file WHERE id = %s", [m["id"]])
            return True
    try:
        r = _poster(dechiffrer(s["url"]), m["contenu"])
    except requests.RequestException:
        r = None
    with connexion_db() as db:
        if r is not None and r.ok:
            db.execute("DELETE FROM discord_file WHERE id = %s", [m["id"]])
        elif r is not None and r.status_code == 429:
            try:
                attente = float((r.json() or {}).get("retry_after", 2))
            except (ValueError, TypeError, AttributeError):  # réponse 429 sans JSON lisible
                attente = 2.0
            db.execute("UPDATE discord_file SET prochain_essai = now() + make_interval(secs => %s) WHERE id = %s",
                       [min(attente, 300) + 0.5, m["id"]])
        elif r is not None and r.status_code in (401, 404):  # webhook supprimé : on n'insiste pas
            db.execute("DELETE FROM discord_file WHERE serveur_id = %s AND salon = %s", [m["serveur_id"], m["salon"]])
        elif m["essais"] >= 4 or (r is not None and r.status_code == 400):
            db.execute("DELETE FROM discord_file WHERE id = %s", [m["id"]])
        else:
            db.execute("""UPDATE discord_file SET essais = essais + 1,
                          prochain_essai = now() + make_interval(secs => 30 * (essais + 1)) WHERE id = %s""", [m["id"]])
    if r is not None:
        _noter_resultat(m["serveur_id"], m["salon"], r)
    return True


def _envoyeur() -> None:
    from Services import journal

    while True:
        try:
            if _envoyer_suivant():
                time.sleep(0.6)  # Discord : quelques messages par seconde au plus
                continue
        except Exception as e:
            journal.erreur("discord", "Envoi vers Discord", e)
        time.sleep(3)


def demarrer() -> None:
    threading.Thread(target=_envoyeur, daemon=True, name="discord").start()
