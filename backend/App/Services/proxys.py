"""Proxys des comptes relecteurs (page Administration > Proxys).

- Chaque relecteur passe par un proxy (ou par la connexion du PC s'il n'en a pas).
- Attribution automatique : un relecteur « auto » va sur le proxy le moins chargé qui a de la
  place (max_comptes) et qui marche.
- Tester : demande à ipinfo.io, À TRAVERS le proxy, l'IP et le pays vus de l'extérieur.
- Changer d'IP : appelle le lien de rotation du fournisseur (proxy 4G), attend, re-teste.
  Pendant ce temps le proxy est en état « rotation » : ses relecteurs attendent.
- Le mot de passe et le lien de rotation sont chiffrés en base et jamais renvoyés au site.
"""

import time

import httpx

from database import connexion_db
from Services import evenements
from Services.chiffrement import chiffrer, dechiffrer
from Services.temps import maintenant

URL_TEST_IP = "https://ipinfo.io/json"
ATTENTE_ROTATION = 15  # secondes laissées au modem pour prendre sa nouvelle IP


def _public(p: dict) -> dict:
    """Un proxy sans ses secrets."""
    return {
        "id": p["id"], "nom": p["nom"], "hote": p["hote"], "port": p["port"], "identifiant": p["identifiant"],
        "type": p["type"], "a_mot_de_passe": bool(p["mot_de_passe"]), "a_rotation": bool(p["lien_rotation"]),
        "max_comptes": p["max_comptes"], "ip": p["ip"], "pays": p["pays"], "operateur": p["operateur"],
        "ip_le": p["ip_le"], "etat": p["etat"], "derniere_erreur": p["derniere_erreur"],
    }


def lister() -> list[dict]:
    with connexion_db() as db:
        proxys = db.execute("SELECT * FROM proxys ORDER BY lower(nom)").fetchall()
        comptes = db.execute("SELECT id, username, proxy_id FROM relecteurs WHERE proxy_id IS NOT NULL ORDER BY username").fetchall()
    resultat = []
    for p in proxys:
        x = _public(p)
        x["comptes"] = [c["username"] for c in comptes if c["proxy_id"] == p["id"]]
        resultat.append(x)
    return resultat


def _lire(db, proxy_id: int) -> dict:
    p = db.execute("SELECT * FROM proxys WHERE id = %s", [proxy_id]).fetchone()
    if p is None:
        raise LookupError("Proxy introuvable")
    return p


def config(proxy_id: int | None) -> dict | None:
    """Le proxy au format Playwright ({server, username, password}), secrets déchiffrés."""
    if proxy_id is None:
        return None
    with connexion_db() as db:
        p = _lire(db, proxy_id)
    conf = {"server": f"{p['type']}://{p['hote']}:{p['port']}"}
    if p["identifiant"]:
        conf["username"] = p["identifiant"]
        conf["password"] = dechiffrer(p["mot_de_passe"]) or ""
    return conf


def _url(conf: dict) -> str:
    from Core.instagram import url_proxy

    return url_proxy(conf)


def ajouter(nom: str, hote: str, port: int, identifiant: str | None, mot_de_passe: str | None,
            lien_rotation: str | None, max_comptes: int) -> dict:
    with connexion_db() as db:
        p = db.execute(
            """INSERT INTO proxys (nom, hote, port, identifiant, mot_de_passe, lien_rotation, max_comptes)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            [nom.strip(), hote.strip(), port, (identifiant or "").strip() or None, chiffrer(mot_de_passe),
             chiffrer((lien_rotation or "").strip() or None), max_comptes],
        ).fetchone()
    return _public(p)


def modifier(proxy_id: int, champs: dict) -> dict:
    """Champs possibles : nom, hote, port, identifiant, mot_de_passe, lien_rotation, max_comptes.
    Un secret vide ("") est effacé ; absent (None), il est gardé."""
    colonnes, valeurs = [], []
    for cle in ("nom", "hote", "port", "identifiant", "max_comptes"):
        if champs.get(cle) is not None:
            colonnes.append(cle)
            valeurs.append(champs[cle].strip() if isinstance(champs[cle], str) else champs[cle])
    for cle in ("mot_de_passe", "lien_rotation"):
        if champs.get(cle) is not None:
            colonnes.append(cle)
            valeurs.append(chiffrer(champs[cle].strip() or None))
    with connexion_db() as db:
        _lire(db, proxy_id)
        if colonnes:
            db.execute(f"UPDATE proxys SET {', '.join(f'{c} = %s' for c in colonnes)} WHERE id = %s", valeurs + [proxy_id])
        return _public(_lire(db, proxy_id))


def supprimer(proxy_id: int) -> None:
    with connexion_db() as db:
        if db.execute("DELETE FROM proxys WHERE id = %s", [proxy_id]).rowcount == 0:
            raise LookupError("Proxy introuvable")


def _noter(proxy_id: int, **champs) -> None:
    with connexion_db() as db:
        db.execute(f"UPDATE proxys SET {', '.join(f'{c} = %s' for c in champs)} WHERE id = %s",
                   list(champs.values()) + [proxy_id])
    evenements.publier("proxys")


def _demander_ip(conf: dict) -> dict:
    with httpx.Client(proxy=_url(conf), timeout=20) as client:
        return client.get(URL_TEST_IP).json()


def tester(proxy_id: int) -> dict:
    """IP, pays et opérateur vus à travers le proxy. Le type (HTTP ou SOCKS5) est détecté tout seul."""
    conf = config(proxy_id)
    _noter(proxy_id, etat="test")
    actuel = conf["server"].split("://")[0]
    essais = [actuel] + [t for t in ("http", "socks5") if t != actuel]
    erreur = None
    for t in essais:
        try:
            infos = _demander_ip({**conf, "server": f"{t}://" + conf["server"].split("://", 1)[1]})
            if t != actuel:
                _noter(proxy_id, type=t)
            break
        except Exception as e:
            erreur = erreur or e
    else:
        _noter(proxy_id, etat="erreur", derniere_erreur=f"{type(erreur).__name__}: {erreur}"[:300])
        from Services import journal

        journal.erreur("proxy", f"Proxy {proxy_id} ne répond pas", erreur)
        raise RuntimeError(f"Le proxy ne répond pas ({type(erreur).__name__})") from None
    with connexion_db() as db:
        ancienne = db.execute("SELECT ip FROM proxys WHERE id = %s", [proxy_id]).fetchone()["ip"]
    champs = {"etat": "ok", "derniere_erreur": None, "ip": infos.get("ip"), "pays": infos.get("country"),
              "operateur": infos.get("org")}
    if infos.get("ip") != ancienne:
        champs["ip_le"] = maintenant()
    _noter(proxy_id, **champs)
    with connexion_db() as db:
        return _public(_lire(db, proxy_id))


def _historique(proxy_id: int, debut: float, de: str | None, a: str | None, ok: bool, cause: str) -> None:
    from datetime import datetime, timezone

    with connexion_db() as db:
        db.execute(
            "INSERT INTO rotations_proxys (proxy_id, debut, fin, de, a, ok, cause) VALUES (%s, %s, now(), %s, %s, %s, %s)",
            [proxy_id, datetime.fromtimestamp(debut, timezone.utc), de, a, ok, cause],
        )
        db.execute("DELETE FROM rotations_proxys WHERE debut < now() - interval '30 days'")
    from Services import evenements

    evenements.publier("proxys", "activite")


_premiere_vue: dict = {}  # proxy jamais tourné : on compte à partir du démarrage du site


def rotations_dues(minutes: int) -> list[int]:
    """Proxys à rotation dont la dernière rotation date de plus de `minutes` (rotation programmée)."""
    from datetime import datetime, timezone

    with connexion_db() as db:
        lignes = db.execute(
            """SELECT p.id, (SELECT max(r.debut) FROM rotations_proxys r WHERE r.proxy_id = p.id) AS derniere
               FROM proxys p WHERE p.lien_rotation IS NOT NULL AND p.etat IS DISTINCT FROM 'rotation'"""
        ).fetchall()
    ici = datetime.now(timezone.utc)
    dues = []
    for ligne in lignes:
        depuis = ligne["derniere"] or _premiere_vue.setdefault(ligne["id"], ici)
        if (ici - depuis).total_seconds() >= minutes * 60:
            dues.append(ligne["id"])
    return dues


def changer_ip(proxy_id: int, cause: str = "manuel") -> dict:
    """Appelle le lien de rotation, attend que le modem change d'IP, puis re-teste.
    cause : manuel (bouton), blocage (Instagram freine), programme (toutes les N minutes)."""
    debut = time.time()
    with connexion_db() as db:
        p = _lire(db, proxy_id)
    lien = dechiffrer(p["lien_rotation"])
    if not lien:
        raise ValueError("Ce proxy n'a pas de lien de rotation")
    from Services import activite

    _noter(proxy_id, etat="rotation", derniere_erreur=None)
    activite.rotation_debut(proxy_id, p["ip"])
    try:
        reponse = httpx.get(lien, timeout=60)
        reponse.raise_for_status()
    except Exception as e:
        activite.rotation_fin(proxy_id, None, ok=False)
        _historique(proxy_id, debut, p["ip"], None, False, cause)
        _noter(proxy_id, etat="erreur", derniere_erreur=f"Rotation refusée : {type(e).__name__}"[:300])
        from Services import journal

        journal.noter("erreur", "proxy", f"Proxy {proxy_id} : le lien de rotation a répondu {type(e).__name__}")
        raise RuntimeError("Le lien de rotation n'a pas répondu correctement") from None
    time.sleep(ATTENTE_ROTATION)
    try:
        resultat = tester(proxy_id)
    except Exception:
        activite.rotation_fin(proxy_id, None, ok=False)
        _historique(proxy_id, debut, p["ip"], None, False, cause)
        raise
    activite.rotation_fin(proxy_id, resultat["ip"])
    _historique(proxy_id, debut, p["ip"], resultat["ip"], True, cause)
    from Services import journal

    journal.noter("info", "proxy", f"Proxy {resultat['nom']} : nouvelle IP {resultat['ip']} ({resultat['pays']})")
    return resultat


def en_rotation(proxy_id: int | None) -> bool:
    if proxy_id is None:
        return False
    with connexion_db() as db:
        p = db.execute("SELECT etat FROM proxys WHERE id = %s", [proxy_id]).fetchone()
    return bool(p) and p["etat"] == "rotation"


def choisir(db, sauf_relecteur: int | None = None) -> int | None:
    """Le proxy le moins chargé qui a encore de la place et qui n'est pas en erreur."""
    row = db.execute(
        """SELECT p.id, count(r.id) AS n, p.max_comptes FROM proxys p
           LEFT JOIN relecteurs r ON r.proxy_id = p.id AND r.id IS DISTINCT FROM %s
           WHERE p.etat <> 'erreur'
           GROUP BY p.id HAVING count(r.id) < p.max_comptes
           ORDER BY count(r.id)::float / p.max_comptes, p.id LIMIT 1""",
        [sauf_relecteur],
    ).fetchone()
    return row["id"] if row else None


def attribuer_auto() -> list[int]:
    """Donne un proxy aux relecteurs « auto » qui n'en ont pas. Renvoie les relecteurs modifiés."""
    changes = []
    with connexion_db() as db:
        for r in db.execute("SELECT id FROM relecteurs WHERE proxy_auto AND proxy_id IS NULL ORDER BY id").fetchall():
            pid = choisir(db, r["id"])
            if pid is None:
                break
            db.execute("UPDATE relecteurs SET proxy_id = %s WHERE id = %s", [pid, r["id"]])
            changes.append(r["id"])
    return changes
