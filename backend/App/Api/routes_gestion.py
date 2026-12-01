"""Routes des pages de gestion (menu de la personne connectée).

- /api/controle/...        page Contrôle : admins (d'au moins un serveur) et développeurs
- /api/administration/...  page Administration : développeurs seulement
"""

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from Api import releves
from Api.masquage import masque_pour
from Api.auth import contexte_requete, developpeur_requis, utilisateur_connecte
from database import connexion_db
from Services import alertes, discord, journal, proxys, reglages, relecteurs, vues
from Services.temps import fuseaux_valides, lire_heure, nom_fuseau

router = APIRouter(prefix="/api")


def _serveurs_admin(moi: dict) -> list[int]:
    """Les serveurs où la personne est admin (pour un développeur : tous ceux dont il est membre sur Discord)."""
    return [sv["id"] for sv in moi["serveurs"] if moi["developpeur"] or sv["role"] == "admin"]


def _peut_gerer_alerte(moi: dict, serveur_id: int | None) -> bool:
    return moi["developpeur"] if serveur_id is None else (moi["developpeur"] or serveur_id in _serveurs_admin(moi))


def admin_ou_dev(moi: dict = Depends(utilisateur_connecte)) -> dict:
    if not (moi["developpeur"] or any(s["role"] == "admin" for s in moi["serveurs"])):
        raise HTTPException(403, "Réservé aux admins et aux développeurs")
    return moi


# --- Contrôle ---------------------------------------------------------------
class ReleveAutoIn(BaseModel):
    actif: bool
    heures: list[str] = Field(default_factory=list, max_length=12)


@router.get("/controle", dependencies=[Depends(admin_ou_dev)])
def controle(mc: tuple = Depends(contexte_requete)):
    m = masque_pour(mc[0])  # admin : seulement les noms de ses serveurs
    with connexion_db() as db:
        historique = db.execute(
            "SELECT * FROM historique_releves ORDER BY debut DESC LIMIT 20"
        ).fetchall()
    comptes = vues.liste_comptes(mc[1], 30)
    a_probleme = [
        {"username": c["username"], "photo": c["photo"], "proprietaire_nom": c["proprietaire_nom"] or c["proprietaire_username"],
         "motif": "Relevé raté" if c["derniere_erreur"] else "Jamais relevé", "detail": c["derniere_erreur"]}
        for c in comptes
        if not c["demo"] and (c["derniere_erreur"] or c["dernier_releve"] is None)
    ]
    return {
        "fuseau": nom_fuseau(),
        "planning": releves.planning(),
        "alertes": [{**a, "modifiable": _peut_gerer_alerte(mc[0], a["serveur_id"])}
                    for a in alertes.lister(None if mc[0]["developpeur"] else _serveurs_admin(mc[0]))],
        "relances": alertes.relances(None if mc[0]["developpeur"] else _serveurs_admin(mc[0])),
        "droits": {"reglages_globaux": bool(mc[0]["developpeur"]) and not mc[0].get("vu_par")},
        "serveurs_admin": [{"id": sv["id"], "nom": sv["nom"] or sv["guild_id"]} for sv in mc[0]["serveurs"]
                           if sv["id"] in _serveurs_admin(mc[0])],
        "relecteurs": [{"username": m.alias.get(r["id"], "Relecteur") if m else r["username"], "etat": r["etat"],
                        "actif": r["actif"], "releves_24h": r["releves_24h"]} for r in relecteurs.lister()],
        "releve": m.etat_releve(releves.etat()) if m else releves.etat(),
        "releve_auto": reglages.lire("releve_auto"),
        "historique": [{**h, "lance_par": m.lanceur(h)} for h in historique] if m else historique,
        "a_probleme": a_probleme,
    }


@router.post("/controle/tester-session", dependencies=[Depends(developpeur_requis)])
def tester_session():
    """Vérifie que chaque compte relecteur connecté répond (1 petite requête chacun)."""
    return releves.tester_sessions()


@router.put("/controle/releve-auto", dependencies=[Depends(developpeur_requis)])
def regler_releve_auto(body: ReleveAutoIn):
    heures = sorted({h.strip() for h in body.heures})
    for h in heures:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h):
            raise HTTPException(422, f"Heure invalide : {h} (format HH:MM)")
    if body.actif and not heures:
        raise HTTPException(422, "Choisis au moins une heure")
    return reglages.ecrire({"releve_auto": {"actif": body.actif, "heures": heures}})["releve_auto"]


class PubsSuiviesReglageIn(BaseModel):
    places_va: int = Field(ge=1, le=20)
    places_serveur: int = Field(ge=1, le=500)
    age_max_heures: int = Field(ge=1, le=24)
    duree_heures: int = Field(ge=6, le=168)
    seuil_vues: int = Field(ge=100, le=100_000_000)
    seuil_heures: int = Field(ge=1, le=48)
    relance_heures: int = Field(ge=1, le=24)
    relances_max: int = Field(ge=0, le=24)


@router.put("/controle/pubs-suivies", dependencies=[Depends(developpeur_requis)])
def regler_pubs_suivies(body: PubsSuiviesReglageIn):
    """Pubs suivies (Contrôle) : places, âge maximal, seuil « décolle », relances. Pour tout le site."""
    return reglages.ecrire({"pubs_suivies": body.model_dump()})["pubs_suivies"]


class FuseauIn(BaseModel):
    fuseau: str


class HeuresCalmesIn(BaseModel):
    actif: bool
    debut: str
    fin: str


class AlerteIn(BaseModel):
    serveur_id: int | None = None
    nom: str | None = Field(default=None, min_length=1, max_length=40)
    type: str | None = None
    params: dict | None = None
    couleur: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    roles: list[str] | None = None
    cible: dict | None = None
    actif: bool | None = None


@router.get("/controle/fuseaux", dependencies=[Depends(admin_ou_dev)])
def liste_fuseaux():
    return sorted(f for f in fuseaux_valides() if "/" in f and not f.startswith(("Etc/", "SystemV/", "posix/", "right/")))


@router.put("/controle/fuseau", dependencies=[Depends(developpeur_requis)])
def changer_fuseau(body: FuseauIn):
    if body.fuseau not in fuseaux_valides():
        raise HTTPException(422, "Fuseau horaire inconnu")
    return {"fuseau": reglages.ecrire({"fuseau": body.fuseau})["fuseau"]}


@router.put("/controle/heures-calmes", dependencies=[Depends(developpeur_requis)])
def changer_heures_calmes(body: HeuresCalmesIn):
    try:
        valeur = {"actif": body.actif, "debut": lire_heure(body.debut).strftime("%H:%M"), "fin": lire_heure(body.fin).strftime("%H:%M")}
    except ValueError as e:
        raise HTTPException(422, str(e))
    if valeur["debut"] == valeur["fin"]:
        raise HTTPException(422, "Le début et la fin doivent être différents")
    return reglages.ecrire({"heures_calmes": valeur})["heures_calmes"]


@router.get("/controle/cibles", dependencies=[Depends(admin_ou_dev)])
def cibles_alertes(serveur_id: int | None = None, mc: tuple = Depends(contexte_requete)):
    """Équipes et comptes qu'une alerte peut viser (ceux de son serveur, ou de tous ses serveurs)."""
    moi = mc[0]
    serveurs = [serveur_id] if serveur_id else _serveurs_admin(moi)
    if serveur_id and serveur_id not in _serveurs_admin(moi):
        raise HTTPException(403, "Tu n'es pas admin sur ce serveur")
    with connexion_db() as db:
        comptes = db.execute(
            """SELECT DISTINCT c.id, c.username FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
               WHERE s.actif AND s.serveur_id = ANY(%s) ORDER BY c.username""", [serveurs]).fetchall()
        equipes = db.execute(
            """SELECT g.id, g.nom, sv.nom AS serveur FROM groupes g JOIN serveurs sv ON sv.id = g.serveur_id
               WHERE g.serveur_id = ANY(%s) ORDER BY lower(g.nom)""", [serveurs]).fetchall()
        personnes = db.execute(
            """SELECT DISTINCT u.id, coalesce(u.nom, u.username) AS nom FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
               WHERE m.serveur_id = ANY(%s) AND m.present AND m.actif AND m.role <> 'admin' ORDER BY 2""", [serveurs]).fetchall()
    return {"comptes": comptes, "equipes": equipes, "va": personnes}


def _erreurs_alerte(fonction, *args):
    try:
        return fonction(*args)
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.post("/controle/alertes", status_code=201)
def creer_alerte(body: AlerteIn, moi: dict = Depends(admin_ou_dev)):
    if not _peut_gerer_alerte(moi, body.serveur_id):
        raise HTTPException(403, "Choisis un serveur où tu es admin" if body.serveur_id is None
                            else "Tu n'es pas admin sur ce serveur")
    champs = body.model_dump(exclude_none=True)
    if not champs.get("nom") or not champs.get("type"):
        raise HTTPException(422, "Il faut un nom et un type")
    a = alertes.creer(champs)
    alertes.evaluer()
    return a


def _verifier_alerte(moi: dict, alerte_id: int) -> None:
    existante = _erreurs_alerte(alertes.lire, alerte_id)
    if not _peut_gerer_alerte(moi, existante["serveur_id"]):
        raise HTTPException(403, "Cette alerte vaut pour un autre serveur (ou tous) : un développeur la gère")


@router.patch("/controle/alertes/{alerte_id}")
def modifier_alerte(alerte_id: int, body: AlerteIn, moi: dict = Depends(admin_ou_dev)):
    _verifier_alerte(moi, alerte_id)
    champs = body.model_dump(exclude_none=True)
    if "serveur_id" in body.model_fields_set and not _peut_gerer_alerte(moi, body.serveur_id):
        raise HTTPException(403, "Tu n'es pas admin sur ce serveur")
    if "serveur_id" in body.model_fields_set:
        champs["serveur_id"] = body.serveur_id
    a = _erreurs_alerte(alertes.modifier, alerte_id, champs)
    alertes.evaluer()
    return a


@router.delete("/controle/alertes/{alerte_id}")
def supprimer_alerte(alerte_id: int, moi: dict = Depends(admin_ou_dev)):
    _verifier_alerte(moi, alerte_id)
    _erreurs_alerte(alertes.supprimer, alerte_id)
    return {"ok": True}


# --- Notifications (tout le monde, selon son rôle) -----------------------------------
class LuIn(BaseModel):
    ids: list[int] | None = None


@router.get("/notifications")
def mes_notifications(moi: dict = Depends(utilisateur_connecte)):
    return alertes.notifications(moi)


@router.get("/notifications/alertes")
def mes_alertes(moi: dict = Depends(utilisateur_connecte)):
    """Les alertes actives que cette personne peut recevoir (selon ses rôles), pour ses Paramètres."""
    roles = {"va"}
    if moi["developpeur"]:
        roles.add("dev")
    for sv in moi["serveurs"]:
        if sv["role"] in ("admin", "tl"):
            roles.add(sv["role"])
    # Seulement les alertes de ses serveurs (et celles de tous les serveurs)
    mes_serveurs = None if moi["developpeur"] else [sv["id"] for sv in moi["serveurs"]]
    return [{"id": a["id"], "nom": a["nom"], "couleur": a["couleur"], "type": a["type"]}
            for a in alertes.lister(mes_serveurs) if a["actif"] and roles & set(a["roles"])]


@router.post("/notifications/lu")
def notifications_lues(body: LuIn, moi: dict = Depends(utilisateur_connecte)):
    return {"marquees": alertes.marquer_lues(moi, body.ids)}


# --- Intégrations Discord (admins de CHAQUE serveur, et développeurs) ----------------------
class SalonIn(BaseModel):
    url: str = Field(min_length=20, max_length=300)


class RoutageIn(BaseModel):
    cle: str = Field(max_length=40)
    admins: bool = False
    utilisateurs: bool = False
    mention: bool = False
    params: dict | None = None
    mentions: dict | None = None  # {"proprietaire", "tl", "admins": bool, "roles": [id]}


class RoleIn(BaseModel):
    nom: str = Field(min_length=1, max_length=40)
    role_id: str = Field(pattern=r"^\d{15,25}$")


def _admin_du_serveur(moi: dict, serveur_id: int) -> None:
    """Isolation : on ne touche qu'aux intégrations d'un serveur dont on est admin (ou dev)."""
    if serveur_id not in _serveurs_admin(moi):
        raise HTTPException(403, "Tu n'es pas admin sur ce serveur")


def _discord(fonction, *args):
    try:
        return fonction(*args)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/integrations")
def integrations(moi: dict = Depends(admin_ou_dev)):
    """Les serveurs dont la personne règle les intégrations."""
    return [{"id": sv["id"], "nom": sv["nom"] or sv["guild_id"]} for sv in moi["serveurs"] if sv["id"] in _serveurs_admin(moi)]


@router.get("/integrations/{serveur_id}")
def integrations_serveur(serveur_id: int, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    return discord.etat(serveur_id)


@router.put("/integrations/{serveur_id}/salons/{salon}")
def brancher_salon(serveur_id: int, salon: str, body: SalonIn, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    etat = _discord(discord.enregistrer_salon, serveur_id, salon, body.url)
    journal.noter("info", "discord", f"Salon « {salon} » branché sur le serveur {serveur_id} par {moi['nom'] or moi['username']}")
    return etat


@router.delete("/integrations/{serveur_id}/salons/{salon}")
def couper_salon(serveur_id: int, salon: str, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    discord.couper_salon(serveur_id, salon)
    journal.noter("info", "discord", f"Salon « {salon} » coupé sur le serveur {serveur_id} par {moi['nom'] or moi['username']}")
    return discord.etat(serveur_id)


@router.post("/integrations/{serveur_id}/salons/{salon}/tester")
def tester_salon(serveur_id: int, salon: str, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    _discord(discord.tester, serveur_id, salon, moi.get("discord_id"))
    return discord.etat(serveur_id)


@router.put("/integrations/{serveur_id}/routage")
def regler_routage(serveur_id: int, body: RoutageIn, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    return _discord(discord.regler, serveur_id, body.cle, body.admins, body.utilisateurs, body.mention, body.params, body.mentions)


@router.post("/integrations/{serveur_id}/roles")
def ajouter_role_discord(serveur_id: int, body: RoleIn, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    return _discord(discord.ajouter_role, serveur_id, body.nom, body.role_id)


@router.delete("/integrations/{serveur_id}/roles/{role_id}")
def retirer_role_discord(serveur_id: int, role_id: str, moi: dict = Depends(admin_ou_dev)):
    _admin_du_serveur(moi, serveur_id)
    return _discord(discord.retirer_role, serveur_id, role_id)


# --- API REST « Dinos Tracking V1 » : clés par serveur ---------------------------------------
class CleApiIn(BaseModel):
    nom: str | None = Field(default=None, max_length=40)
    permissions: list[str] | None = None
    actif: bool | None = None
    limites: dict | None = None  # limites propres à la clé ({} : celles du site)


class LimitesApiIn(BaseModel):
    par_minute: int | None = None
    par_jour: int | None = None
    ajouts_par_jour: int | None = None
    releves_par_heure: int | None = None


@router.get("/integrations/{serveur_id}/api")
def api_serveur(serveur_id: int, moi: dict = Depends(admin_ou_dev)):
    from Api.routes_v1 import BASE
    from Services import api_publique

    _admin_du_serveur(moi, serveur_id)
    return {"nom": "Dinos Tracking", "version": api_publique.VERSION, "base": BASE,
            "permissions": api_publique.PERMISSIONS, "limites": api_publique.limites(),
            "cles": api_publique.lister_cles(serveur_id), "stats": api_publique.statistiques(serveur_id),
            "peut_changer_limites": bool(moi["developpeur"]) and not moi.get("vu_par"),
            "url_publique": api_publique.url_publique()}


@router.post("/integrations/{serveur_id}/api/cles", status_code=201)
def creer_cle_api(serveur_id: int, body: CleApiIn, moi: dict = Depends(admin_ou_dev)):
    from Services import api_publique

    _admin_du_serveur(moi, serveur_id)
    cle = _discord(api_publique.creer_cle, serveur_id, body.nom or "", body.permissions or ["lecture"], moi["id"])
    journal.noter("info", "cles-api", f"Clé API « {cle['nom']} » créée sur le serveur {serveur_id} par {moi['nom'] or moi['username']}"
                  f" ({', '.join(cle['permissions'])})")
    return cle


@router.patch("/integrations/{serveur_id}/api/cles/{cle_id}")
def modifier_cle_api(serveur_id: int, cle_id: int, body: CleApiIn, moi: dict = Depends(admin_ou_dev)):
    from Services import api_publique

    _admin_du_serveur(moi, serveur_id)
    _discord(api_publique.modifier_cle, serveur_id, cle_id, body.model_dump(exclude_unset=True), bool(moi["developpeur"]))
    if body.actif is False:
        journal.noter("info", "cles-api", f"Clé API {cle_id} coupée sur le serveur {serveur_id} par {moi['nom'] or moi['username']}")
    return {"ok": True}


@router.delete("/integrations/{serveur_id}/api/cles/{cle_id}")
def supprimer_cle_api(serveur_id: int, cle_id: int, moi: dict = Depends(admin_ou_dev)):
    from Services import api_publique

    _admin_du_serveur(moi, serveur_id)
    _discord(api_publique.supprimer_cle, serveur_id, cle_id)
    journal.noter("info", "cles-api", f"Clé API {cle_id} supprimée sur le serveur {serveur_id} par {moi['nom'] or moi['username']}")
    return {"ok": True}


class UrlPubliqueIn(BaseModel):
    url: str = Field(default="", max_length=200)


@router.put("/integrations/api/url", dependencies=[Depends(developpeur_requis)])
def changer_url_api(body: UrlPubliqueIn):
    """L'adresse publique du site, montrée dans la doc et les exemples de l'API (développeurs)."""
    from Services import api_publique

    return {"url_publique": _discord(api_publique.changer_url_publique, body.url)}


@router.put("/integrations/api/limites", dependencies=[Depends(developpeur_requis)])
def changer_limites_api(body: LimitesApiIn):
    from Services import api_publique

    return _discord(api_publique.changer_limites, body.model_dump(exclude_none=True))


# --- Administration (développeurs) ------------------------------------------
class ReglagesIn(BaseModel):
    publications_par_releve: int | None = Field(default=None, ge=1, le=100)
    premier_releve_max: int | None = Field(default=None, ge=1, le=1000)
    pause_entre_comptes: list[float] | None = Field(default=None, min_length=2, max_length=2)
    relecteurs_simultanes: int | None = Field(default=None, ge=1, le=50)
    par_proxy_simultanes: int | None = Field(default=None, ge=1, le=20)
    sans_proxy_simultanes: int | None = Field(default=None, ge=0, le=10)
    decalage_depart: int | None = Field(default=None, ge=0, le=600)
    rotation_auto: bool | None = None
    rotation_minutes: int | None = Field(default=None, ge=0, le=1440)  # 0 = jamais
    relire_jours: int | None = Field(default=None, ge=3, le=90)
    releves_max_jour: int | None = Field(default=None, ge=0, le=5000)  # 0 = sans limite
    repos_si_bloque: int | None = Field(default=None, ge=1, le=1440)
    essais_max: int | None = Field(default=None, ge=1, le=5)


@router.put("/administration/reglages", dependencies=[Depends(developpeur_requis)])
def changer_reglages(body: ReglagesIn):
    changements = body.model_dump(exclude_none=True)
    if "pause_entre_comptes" in changements:
        a, b = changements["pause_entre_comptes"]
        if not 0 <= a <= b <= 600:
            raise HTTPException(422, "Pause : de 0 à 600 secondes, la plus petite d'abord")
    return reglages.ecrire(changements)


@router.post("/administration/reglages/reinitialiser", dependencies=[Depends(developpeur_requis)])
def reinitialiser_collecte():
    """Remet les réglages de la collecte à leurs valeurs par défaut."""
    return reglages.reinitialiser(reglages.COLLECTE)


# --- Collecte : statistiques et file ---------------------------------------------
@router.get("/administration/collecte", dependencies=[Depends(developpeur_requis)])
def collecte_etat():
    return {"stats": releves.statistiques(), "releve": releves.etat(), "reglages": reglages.tout(),
            "defauts": {k: reglages.DEFAUTS[k] for k in reglages.COLLECTE}}


# --- Proxys -----------------------------------------------------------------------
class ProxyIn(BaseModel):
    nom: str = Field(min_length=1, max_length=60)
    hote: str = Field(min_length=1, max_length=200)
    port: int = Field(ge=1, le=65535)
    identifiant: str | None = Field(default=None, max_length=300)
    mot_de_passe: str | None = Field(default=None, max_length=300)
    lien_rotation: str | None = Field(default=None, max_length=1000)
    max_comptes: int = Field(default=3, ge=1, le=50)


class ProxyModifIn(BaseModel):
    nom: str | None = Field(default=None, min_length=1, max_length=60)
    hote: str | None = Field(default=None, min_length=1, max_length=200)
    port: int | None = Field(default=None, ge=1, le=65535)
    identifiant: str | None = Field(default=None, max_length=300)
    mot_de_passe: str | None = Field(default=None, max_length=300)
    lien_rotation: str | None = Field(default=None, max_length=1000)
    max_comptes: int | None = Field(default=None, ge=1, le=50)


def _erreurs_proxy(fonction, *args):
    try:
        return fonction(*args)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@router.get("/administration/proxys", dependencies=[Depends(developpeur_requis)])
def liste_proxys():
    return proxys.lister()


@router.post("/administration/proxys", status_code=201, dependencies=[Depends(developpeur_requis)])
def ajouter_proxy(body: ProxyIn):
    p = proxys.ajouter(body.nom, body.hote, body.port, body.identifiant, body.mot_de_passe, body.lien_rotation, body.max_comptes)
    try:
        p = proxys.tester(p["id"])
    except RuntimeError:
        pass  # gardé, en état « erreur » : on peut corriger puis re-tester
    proxys.attribuer_auto()
    return p


@router.patch("/administration/proxys/{proxy_id}", dependencies=[Depends(developpeur_requis)])
def modifier_proxy(proxy_id: int, body: ProxyModifIn):
    return _erreurs_proxy(proxys.modifier, proxy_id, body.model_dump(exclude_unset=True))


@router.delete("/administration/proxys/{proxy_id}", dependencies=[Depends(developpeur_requis)])
def supprimer_proxy(proxy_id: int):
    _erreurs_proxy(proxys.supprimer, proxy_id)
    return {"ok": True}


@router.post("/administration/proxys/{proxy_id}/tester", dependencies=[Depends(developpeur_requis)])
def tester_proxy(proxy_id: int):
    return _erreurs_proxy(proxys.tester, proxy_id)


@router.post("/administration/proxys/{proxy_id}/changer-ip", dependencies=[Depends(developpeur_requis)])
def changer_ip_proxy(proxy_id: int):
    return _erreurs_proxy(proxys.changer_ip, proxy_id)


# --- Comptes relecteurs ----------------------------------------------------------------
class RelecteurIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    mot_de_passe: str = Field(min_length=1, max_length=300)
    totp: str | None = Field(default=None, max_length=100)
    proxy_id: int | None = None
    proxy_auto: bool = True


class RelecteurModifIn(BaseModel):
    mot_de_passe: str | None = Field(default=None, max_length=300)
    totp: str | None = Field(default=None, max_length=100)
    proxy_id: int | None = None
    proxy_auto: bool | None = None
    actif: bool | None = None


class CodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


def _nom(moi: dict) -> str:
    return moi["nom"] or moi["username"] or "?"


@router.get("/administration/relecteurs", dependencies=[Depends(developpeur_requis)])
def liste_relecteurs():
    en_service = releves.relecteurs_en_service()
    return [{**r, "en_service": r["id"] in en_service} for r in relecteurs.lister()]


@router.post("/administration/relecteurs", status_code=201)
def ajouter_relecteur(body: RelecteurIn, moi: dict = Depends(developpeur_requis)):
    return relecteurs.ajouter(body.username, body.mot_de_passe, body.totp, body.proxy_id, body.proxy_auto, _nom(moi))


class ImportRelecteursIn(BaseModel):
    texte: str = Field(max_length=100_000)


@router.post("/administration/relecteurs/import")
def importer_relecteurs(body: ImportRelecteursIn, moi: dict = Depends(developpeur_requis)):
    """Ajoute plusieurs comptes relecteurs d'un coup (contenu d'un .txt). Ils se connectent ensuite seuls."""
    return relecteurs.importer(body.texte, _nom(moi))


@router.patch("/administration/relecteurs/{rid}", dependencies=[Depends(developpeur_requis)])
def modifier_relecteur(rid: int, body: RelecteurModifIn):
    try:
        r = relecteurs.modifier(rid, body.model_dump(exclude_unset=True))
    except LookupError as e:
        raise HTTPException(404, str(e))
    if r.pop("reconnecter", False):
        releves.oublier_client(rid)
    return r


@router.delete("/administration/relecteurs/{rid}", dependencies=[Depends(developpeur_requis)])
def supprimer_relecteur(rid: int):
    try:
        username = relecteurs.supprimer(rid)
    except LookupError as e:
        raise HTTPException(404, str(e))
    releves.oublier_client(rid)
    return {"ok": True, "username": username}


@router.post("/administration/relecteurs/{rid}/code", dependencies=[Depends(developpeur_requis)])
def code_relecteur(rid: int, body: CodeIn):
    try:
        relecteurs.donner_code(rid, body.code)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


@router.post("/administration/relecteurs/{rid}/reconnecter", dependencies=[Depends(developpeur_requis)])
def reconnecter_relecteur(rid: int):
    try:
        relecteurs.lire(rid)
    except LookupError as e:
        raise HTTPException(404, str(e))
    relecteurs.noter(rid, etat="nouveau", derniere_erreur=None, repos_jusqu=None)
    releves.oublier_client(rid)
    return {"ok": True}




# --- Logs (développeurs) -----------------------------------------------------------------------
@router.get("/administration/logs", dependencies=[Depends(developpeur_requis)])
def logs(niveau: str | None = None, source: str | None = None, recherche: str | None = None):
    return journal.lire(niveau, source, recherche)


@router.delete("/administration/logs", dependencies=[Depends(developpeur_requis)])
def vider_logs(moi: dict = Depends(developpeur_requis)):
    n = journal.vider()
    journal.noter("info", "serveur", f"Logs vidés par {moi['nom'] or moi['username']} ({n} ligne(s))")
    return {"supprimees": n}


# --- Moniteur (admins et développeurs) --------------------------------------------------------
# --- Corbeille (admins et développeurs) : comptes qu'on ne suit plus, données gardées ------------------
@router.get("/corbeille")
def corbeille(moi: dict = Depends(admin_ou_dev)):
    from Services import corbeille as service

    return service.lister(None if moi["developpeur"] else _serveurs_admin(moi))


class RemettreIn(BaseModel):
    proprietaire_id: int | None = None  # le donner à un autre VA du serveur (sinon : son ancien propriétaire)


@router.post("/corbeille/{suivi_id}/remettre")
def corbeille_remettre(suivi_id: int, moi: dict = Depends(admin_ou_dev), body: RemettreIn | None = None):
    from Services import corbeille as service

    _erreurs_alerte(service.remettre, suivi_id, None if moi["developpeur"] else _serveurs_admin(moi),
                    body.proprietaire_id if body else None)
    journal.noter("info", "api", f"Compte remis en suivi depuis la corbeille (suivi {suivi_id}) par {moi['nom'] or moi['username']}")
    return {"ok": True}


@router.delete("/corbeille/{suivi_id}", dependencies=[Depends(developpeur_requis)])
def corbeille_effacer(suivi_id: int, moi: dict = Depends(developpeur_requis)):
    """Efface pour de bon (développeurs) : le suivi, et le compte avec ses chiffres si plus aucun serveur ne le suit."""
    from Services import suivi

    with connexion_db() as db:
        s = db.execute("SELECT 1 FROM suivis WHERE id = %s AND NOT actif", [suivi_id]).fetchone()
    if s is None or not suivi.retirer_suivi(suivi_id, supprimer=True):
        raise HTTPException(404, "Compte introuvable dans la corbeille")
    journal.noter("avertissement", "api", f"Compte effacé pour de bon depuis la corbeille (suivi {suivi_id}) par {moi['nom'] or moi['username']}")
    return {"ok": True}


@router.get("/moniteur")
def moniteur(moi: dict = Depends(admin_ou_dev)):
    from Services import moniteur as service

    d = service.donnees(releves.etat(), releves.relecteurs_en_service())
    m = masque_pour(moi)
    if m is None:
        return d
    # Admin : les noms des comptes de ses serveurs seulement ; relecteurs anonymes ; pas de proxys
    with connexion_db() as db:
        a_jour = db.execute(
            """SELECT count(*) FILTER (WHERE dernier_releve > now() - interval '24 hours') AS a_jour, count(*) AS total
               FROM comptes_instagram WHERE username = ANY(%s) AND NOT demo""", [list(m.noms)]).fetchone()
    return {
        **d,
        "tournee": m.etat_releve(d["tournee"]),
        "prochains": [m.compte(p) for p in d["prochains"]],
        "relecteurs": [{**r, "username": m.alias.get(r["id"], "Relecteur"), "proxy_nom": None, "en_cours": m.compte(r["en_cours"])}
                       for r in d["relecteurs"]],
        "frise": [{**f, "username": m.compte(f["username"])} for f in d["frise"]],
        "proxys": [],
        "par_tournee": [{**t, "lance_par": m.lanceur(t)} for t in d["par_tournee"]],
        "par_relecteur": [{**r, "username": m.alias.get(r["id"], "Relecteur")} for r in d["par_relecteur"]],
        "a_jour": a_jour,
    }


# --- Bot Discord (développeurs) : coupe l'accès d'un banni tout de suite -------------------------
class BotDiscordIn(BaseModel):
    jeton: str | None = Field(default=None, max_length=200)
    membres: bool | None = None


class VerifAccesIn(BaseModel):
    secondes: int = Field(ge=10, le=3600)  # délai maximal, de 10 s à 1 h
    etalement: int | None = Field(default=None, ge=0, le=3600)  # fenêtre de répartition (au plus le délai)


@router.put("/administration/verif-acces", dependencies=[Depends(developpeur_requis)])
def verif_acces_regler(body: VerifAccesIn):
    """Secondes entre deux vérifications des serveurs Discord (bannissement sans bot)."""
    from Services import bot_discord

    changements = {"verif_acces_secondes": body.secondes}
    if body.etalement is not None:
        if body.etalement > body.secondes:
            raise HTTPException(422, "La répartition ne peut pas dépasser le délai")
        changements["verif_acces_etalement"] = body.etalement
    reglages.ecrire(changements)
    return bot_discord.etat()


@router.get("/administration/bot-discord", dependencies=[Depends(developpeur_requis)])
def bot_discord_etat():
    from Services import bot_discord

    return bot_discord.etat()


@router.put("/administration/bot-discord", dependencies=[Depends(developpeur_requis)])
def bot_discord_regler(body: BotDiscordIn):
    from Services import bot_discord

    try:
        return bot_discord.enregistrer(body.jeton, body.membres)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.delete("/administration/bot-discord", dependencies=[Depends(developpeur_requis)])
def bot_discord_retirer():
    from Services import bot_discord

    return bot_discord.supprimer()


@router.get("/moniteur/file")
def moniteur_file(moi: dict = Depends(admin_ou_dev)):
    """Moniteur > File : ce qui attend d'être relevé et les relevés programmés des 24 prochaines heures, heure par heure
    (pubs suivies, relances « décolle », relevés programmés par l'API, tournées automatiques)."""
    from datetime import timedelta

    from Services import pubs_suivies
    from Services.temps import fuseau, maintenant

    tz = fuseau()
    ici = maintenant()
    debut = ici.replace(minute=0, second=0, microsecond=0)
    heures = [{"heure": debut + timedelta(hours=k), "pubs": 0, "relances": 0, "api": 0, "tournee": 0} for k in range(25)]

    def case(quand):
        k = int((max(quand, debut) - debut).total_seconds() // 3600)
        return heures[k] if 0 <= k < len(heures) else None

    with connexion_db() as db:
        file = db.execute(
            """SELECT count(*) AS total, count(*) FILTER (WHERE reserve_par IS NOT NULL) AS en_cours,
                      count(*) FILTER (WHERE priorite > 0) AS prioritaires FROM file_releves""").fetchone()
        for r in db.execute("SELECT prochain FROM relances_releves WHERE prochain IS NOT NULL AND prochain < now() + interval '25 hours'"):
            if (h := case(r["prochain"])):
                h["relances"] += 1
        for r in db.execute("""SELECT quand, coalesce(array_length(compte_ids, 1), 1) AS n
                               FROM releves_programmes WHERE etat = 'programme' AND quand < now() + interval '25 hours'"""):
            if (h := case(r["quand"])):
                h["api"] += max(1, r["n"])
        nb_comptes = db.execute(
            """SELECT count(DISTINCT s.compte_id) AS n FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
               JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif WHERE s.actif AND NOT c.demo""").fetchone()["n"]
    auto = reglages.lire("releve_auto")
    if auto.get("actif"):
        for jour in (0, 1):
            for hh in auto.get("heures", []):
                h_, m_ = (int(x) for x in hh.split(":"))
                quand = (ici.astimezone(tz) + timedelta(days=jour)).replace(hour=h_, minute=m_, second=0, microsecond=0)
                if quand >= ici and (h := case(quand)):
                    h["tournee"] += nb_comptes
    prevus = pubs_suivies.planning()
    for p in prevus:
        if (h := case(p["prochain"])):
            h["pubs"] += 1
    m = masque_pour(moi)
    pubs = [{**p, "username": m.compte(p["username"]) if m else p["username"]} for p in prevus[:30]]
    return {"maintenant": ici, "file": file, "heures": heures, "pubs": pubs}


# --- Moniteur > File / Programmés / Auto : les listes détaillées, et retirer un élément -------------
_PRIORITES = {10: "à la main", 8: "relance « décolle »", 6: "programmé (API)", 5: "créneau", 3: "import", 0: "tournée"}


def _comptes_permis(moi: dict) -> set[int] | None:
    """Comptes sur lesquels cette personne peut agir (None = tous, développeur)."""
    if moi["developpeur"]:
        return None
    ids = _serveurs_admin(moi)
    with connexion_db() as db:
        return {r["compte_id"] for r in db.execute(
            "SELECT DISTINCT compte_id FROM suivis WHERE actif AND serveur_id = ANY(%s)", [ids]).fetchall()}


def _va_de(db, compte_ids: list[int]) -> dict[int, dict]:
    """Le VA (propriétaire) de chaque compte : {compte_id: {id, nom}}."""
    if not compte_ids:
        return {}
    return {r["compte_id"]: {"id": r["id"], "nom": r["nom"]} for r in db.execute(
        """SELECT DISTINCT ON (s.compte_id) s.compte_id, u.id, coalesce(u.nom, u.username) AS nom
           FROM suivis s JOIN utilisateurs u ON u.id = s.proprietaire_id
           WHERE s.actif AND s.compte_id = ANY(%s) ORDER BY s.compte_id, s.serveur_id""", [compte_ids]).fetchall()}


@router.get("/moniteur/listes")
def moniteur_listes(moi: dict = Depends(admin_ou_dev)):
    """File (comptes en attente), Programmés (tournées automatiques, relevés programmés par l'API),
    Auto (relevés de pubs suivies, relances « décolle »). Un admin ne voit en détail que les comptes de ses serveurs."""
    from datetime import timedelta

    from Services.liens import lien_publication
    from Services.temps import fuseau, maintenant

    permis = _comptes_permis(moi)
    voit = (lambda cid: True) if permis is None else (lambda cid: cid in permis)
    ici, tz = maintenant(), fuseau()
    with connexion_db() as db:
        file = db.execute(
            """SELECT f.compte_id, c.username, f.priorite, f.ajoute_le, f.reserve_par IS NOT NULL AS en_cours
               FROM file_releves f JOIN comptes_instagram c ON c.id = f.compte_id
               ORDER BY f.reserve_par IS NULL, f.priorite DESC, f.ajoute_le LIMIT 500""").fetchall()
        api = db.execute(
            """SELECT r.id, r.quand, r.compte_ids, sv.nom AS serveur FROM releves_programmes r JOIN serveurs sv ON sv.id = r.serveur_id
               WHERE r.etat = 'programme' ORDER BY r.quand LIMIT 100""").fetchall()
        noms = {r["id"]: r["username"] for r in db.execute(
            "SELECT id, username FROM comptes_instagram WHERE id = ANY(%s)", [list({i for a in api for i in a["compte_ids"]})]).fetchall()}
        pubs = db.execute(
            """SELECT p.id, p.compte_id, c.username, p.prochain, p.prochain_type, p.code, pub.type, left(coalesce(pub.legende, ''), 60) AS legende
               FROM pubs_suivies p JOIN comptes_instagram c ON c.id = p.compte_id LEFT JOIN publications pub ON pub.pk = p.pk
               WHERE p.etat = 'actif' ORDER BY p.prochain NULLS LAST LIMIT 200""").fetchall()
        relances = db.execute(
            """SELECT r.id, r.compte_id, c.username, r.prochain, r.faites, r.total, pub.code, pub.type, a.nom AS alerte
               FROM relances_releves r JOIN comptes_instagram c ON c.id = r.compte_id
               JOIN alertes a ON a.id = r.alerte_id LEFT JOIN publications pub ON pub.pk = r.pk
               WHERE r.prochain IS NOT NULL ORDER BY r.prochain LIMIT 200""").fetchall()
        nb_comptes = db.execute(
            """SELECT count(DISTINCT s.compte_id) AS n FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
               JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif WHERE s.actif AND NOT c.demo""").fetchone()["n"]
        va = _va_de(db, list({x["compte_id"] for x in [*file, *pubs, *relances]}))

    def garder(lignes):
        vues = [x for x in lignes if voit(x["compte_id"])]
        return vues, len(lignes) - len(vues)

    file_v, file_autres = garder(file)
    pubs_v, pubs_autres = garder(pubs)
    rel_v, rel_autres = garder(relances)
    tournees = []
    auto = reglages.lire("releve_auto")
    if auto.get("actif"):
        for jour in (0, 1):
            for hh in sorted(auto.get("heures", [])):
                h_, m_ = (int(x) for x in hh.split(":"))
                quand = (ici.astimezone(tz) + timedelta(days=jour)).replace(hour=h_, minute=m_, second=0, microsecond=0)
                if ici <= quand < ici + timedelta(hours=24):
                    tournees.append({"quand": quand, "comptes": nb_comptes})
    return {
        "file": [{**x, "raison": _PRIORITES.get(x["priorite"], "autre"), "va": va.get(x["compte_id"])} for x in file_v],
        "file_autres": file_autres,
        "programmes": {
            "tournees": tournees,
            "api": [{"id": a["id"], "quand": a["quand"], "serveur": a["serveur"],
                     "comptes": [noms.get(i, "?") for i in a["compte_ids"] if voit(i)],
                     "autres": sum(1 for i in a["compte_ids"] if not voit(i))} for a in api
                    if any(voit(i) for i in a["compte_ids"])],
        },
        "auto": {
            "pubs": [{**x, "lien": lien_publication(x["code"], x["type"]), "va": va.get(x["compte_id"])} for x in pubs_v],
            "relances": [{**x, "lien": lien_publication(x["code"], x["type"]) if x["code"] else None, "va": va.get(x["compte_id"])}
                         for x in rel_v],
            "autres": pubs_autres + rel_autres,
        },
    }


def _verifier_compte(moi: dict, compte_id: int) -> None:
    permis = _comptes_permis(moi)
    if permis is not None and compte_id not in permis:
        raise HTTPException(403, "Ce compte n'est pas sur un de tes serveurs")


@router.delete("/moniteur/file/{compte_id}")
def moniteur_retirer_file(compte_id: int, moi: dict = Depends(admin_ou_dev)):
    """Retire un compte de la file (pas s'il est en train d'être relevé)."""
    _verifier_compte(moi, compte_id)
    with connexion_db() as db:
        n = db.execute("DELETE FROM file_releves WHERE compte_id = %s AND reserve_par IS NULL", [compte_id]).rowcount
    if not n:
        raise HTTPException(409, "Ce compte est en train d'être relevé, ou n'est plus dans la file")
    journal.noter("info", "tournee", f"Compte {compte_id} retiré de la file ({moi['nom'] or moi['username']})")
    from Services import evenements

    evenements.publier("releve")
    return {"ok": True}


@router.delete("/moniteur/programmes/{programme_id}")
def moniteur_annuler_programme(programme_id: int, moi: dict = Depends(admin_ou_dev)):
    """Annule un relevé programmé (API) : seulement s'il ne vise que des comptes de ses serveurs."""
    with connexion_db() as db:
        r = db.execute("SELECT compte_ids, serveur_id FROM releves_programmes WHERE id = %s AND etat = 'programme'",
                       [programme_id]).fetchone()
        if r is None:
            raise HTTPException(404, "Relevé programmé introuvable")
        if not moi["developpeur"] and r["serveur_id"] not in _serveurs_admin(moi):
            raise HTTPException(403, "Ce relevé a été programmé par un autre serveur")
        for cid in r["compte_ids"]:
            _verifier_compte(moi, cid)
        db.execute("UPDATE releves_programmes SET etat = 'annule' WHERE id = %s", [programme_id])
    from Services import evenements

    evenements.publier("releve")
    return {"ok": True}


@router.delete("/moniteur/relances/{relance_id}")
def moniteur_arreter_relance(relance_id: int, moi: dict = Depends(admin_ou_dev)):
    """Arrête les relances « décolle » d'une pub."""
    with connexion_db() as db:
        r = db.execute("""SELECT r.compte_id, a.serveur_id FROM relances_releves r JOIN alertes a ON a.id = r.alerte_id
                          WHERE r.id = %s""", [relance_id]).fetchone()
        if r is None:
            raise HTTPException(404, "Relance introuvable")
        if not moi["developpeur"] and r["serveur_id"] is not None and r["serveur_id"] not in _serveurs_admin(moi):
            raise HTTPException(403, "Cette relance vient d'une alerte d'un autre serveur")
        _verifier_compte(moi, r["compte_id"])
        db.execute("UPDATE relances_releves SET prochain = NULL WHERE id = %s", [relance_id])
    from Services import evenements

    evenements.publier("releve", "controle")
    return {"ok": True}


class PauseIn(BaseModel):
    pause: bool


@router.post("/moniteur/collecte/pause")
def moniteur_pause(body: PauseIn, moi: dict = Depends(developpeur_requis)):
    """Met la collecte en pause ou la reprend (tous les serveurs : développeurs seulement)."""
    return releves.mettre_en_pause(body.pause, moi["nom"] or moi["username"])


@router.post("/moniteur/collecte/annuler")
def moniteur_annuler(moi: dict = Depends(developpeur_requis)):
    """Annule la collecte : vide la file d'attente (développeurs seulement)."""
    return releves.annuler(moi["nom"] or moi["username"])


@router.get("/moniteur/direct")
def moniteur_direct(moi: dict = Depends(admin_ou_dev)):
    """Le direct du Moniteur, léger : état de chaque relecteur, rotations, tournée."""
    from Services import activite

    from Services.temps import nom_fuseau

    tz = nom_fuseau()
    with connexion_db() as db:
        rel = db.execute(
            """SELECT r.id, r.username, r.etat, r.actif, r.repos_jusqu, p.id AS proxy_id, p.nom AS proxy_nom,
                      (SELECT count(*) FROM journal_releves j WHERE j.relecteur_id = r.id AND j.ok
                         AND j.fin > (date_trunc('day', now() AT TIME ZONE %s) AT TIME ZONE %s)) AS aujourdhui
               FROM relecteurs r LEFT JOIN proxys p ON p.id = r.proxy_id WHERE r.actif ORDER BY r.id""", [tz, tz]
        ).fetchall()
        prox = db.execute("SELECT id, nom, ip, pays, etat FROM proxys ORDER BY lower(nom)").fetchall()
        historique = db.execute(
            """SELECT r.id, r.proxy_id, p.nom AS proxy_nom, r.debut, r.fin, r.de, r.a, r.ok, r.cause
               FROM rotations_proxys r LEFT JOIN proxys p ON p.id = r.proxy_id
               WHERE r.debut > now() - interval '24 hours' ORDER BY r.debut DESC LIMIT 30"""
        ).fetchall() if moi["developpeur"] else []  # la carte n'est montrée qu'aux développeurs
    direct = {**activite.instantane(), "liste": rel, "proxys": prox, "tournee": releves.etat(),
              "historique_rotations": historique}
    m = masque_pour(moi)
    if m is None:
        return direct

    def piste(p: dict) -> dict:
        return {"actuel": {**p["actuel"], "compte": m.compte(p["actuel"].get("compte"))},
                "segments": [{**s, "compte": m.compte(s.get("compte"))} for s in p["segments"]]}

    return {
        **direct,
        "relecteurs": {rid: piste(p) for rid, p in direct["relecteurs"].items()},
        "rotations": [],
        "historique_rotations": [],
        "liste": [{**r, "username": m.alias.get(r["id"], "Relecteur"), "proxy_id": None, "proxy_nom": None} for r in rel],
        "proxys": [],
        "tournee": m.etat_releve(direct["tournee"]),
    }


# --- Performances (admins et développeurs) : Top et Analyse ----------------------------------
@router.get("/performances/top", dependencies=[Depends(admin_ou_dev)])
def performances_top(jours: int = 30, mc: tuple = Depends(contexte_requete)):
    from Services import analyse

    if jours not in (1, 7, 30, 90):
        raise HTTPException(400, "Période inconnue")
    return analyse.top(mc[1], jours)


@router.get("/performances/analyse", dependencies=[Depends(admin_ou_dev)])
def performances_analyse(jours: int = 90, mc: tuple = Depends(contexte_requete)):
    from Services import analyse

    if jours not in (30, 90, 365):
        raise HTTPException(400, "Période inconnue")
    return analyse.analyse(mc[1], jours)


# --- Administration > Data (développeurs) ------------------------------------------------------
@router.get("/administration/data", dependencies=[Depends(developpeur_requis)])
def administration_data():
    from Services import donnees

    return donnees.inventaire()
