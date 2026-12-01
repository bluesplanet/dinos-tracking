"""API REST publique « Dinos Tracking V1 », servie sous /dinos-tracking-v1/ (à part des routes /api/ du site).

Ce n'est pas une copie du site : ses propres routes, ses clés (une par outil, liées à UN serveur),
ses permissions (lecture, comptes, releves) et ses limites. Documentation interactive : /dinos-tracking-v1/docs.
Toutes les réponses d'erreur ont la forme {"erreur": {"code": "...", "message": "..."}}.
"""

import time
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from instagrapi.exceptions import ChallengeRequired, ClientBadRequestError, ClientNotFoundError, LoginRequired, UserNotFound
from pydantic import BaseModel, Field

from Api import releves
from Api.serveurs import proprietaire_valide
from database import connexion_db
from Services import alertes, analyse, api_publique, suivi
from Services.liens import lien_compte, lien_publication
from Services.suivi import Contexte, nettoyer_username
from Services.temps import aujourdhui, maintenant

BASE = "/dinos-tracking-v1"

DESCRIPTION = """
API de **Dinos Tracking**, version 1.

- **Une clé = un outil, sur un seul serveur.** Elle ne voit et ne modifie que les comptes suivis sur ce serveur.
- Envoyez la clé dans l'en-tête `Authorization: Bearer it_live_…` (ou `X-Api-Cle: it_live_…`).
- **Permissions** : `lecture`, `comptes` (ajouter, modifier, ne plus suivre), `releves` (lancer, programmer).
- **Limites de la clé** (propres à chaque clé) : voir `GET /statut`. Au-delà : `429` avec l'en-tête `Retry-After` (secondes).
- Erreurs : `{"erreur": {"code": "...", "message": "..."}}`.
- Dates : ISO 8601 avec fuseau (`2026-11-25T20:00:00+01:00`).

Les clés se créent dans **Administration › Intégrations › API REST**, par l'admin du serveur.
"""

TAGS = [
    {"name": "Statut", "description": "La clé, son serveur, ses limites"},
    {"name": "Comptes", "description": "Les comptes Instagram suivis sur le serveur de la clé"},
    {"name": "Relevés", "description": "Relevés tout de suite ou programmés (permission `releves`)"},
    {"name": "Équipe", "description": "VA et équipes du serveur"},
    {"name": "Statistiques", "description": "Top des VA, équipes, comptes"},
    {"name": "Alertes", "description": "Alertes du serveur et notifications récentes"},
]

api_v1 = FastAPI(
    title="Dinos Tracking V1",
    version=api_publique.VERSION,
    description=DESCRIPTION,
    openapi_tags=TAGS,
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)


# --- Erreurs : toujours {"erreur": {"code", "message"}} ------------------------------------------
class ErreurApi(Exception):
    def __init__(self, statut: int, code: str, message: str, entetes: dict | None = None):
        self.statut, self.code, self.message, self.entetes = statut, code, message, entetes


def _reponse(statut: int, code: str, message: str, entetes: dict | None = None, details=None) -> JSONResponse:
    corps = {"erreur": {"code": code, "message": message}}
    if details is not None:
        corps["erreur"]["details"] = details
    return JSONResponse(corps, status_code=statut, headers=entetes)


@api_v1.exception_handler(ErreurApi)
async def _erreur_api(request: Request, e: ErreurApi):
    return _reponse(e.statut, e.code, e.message, e.entetes)


@api_v1.exception_handler(api_publique.LimiteAtteinte)
async def _limite(request: Request, e: api_publique.LimiteAtteinte):
    return _reponse(429, "limite_atteinte", str(e), {"Retry-After": str(e.attente)})


@api_v1.exception_handler(RequestValidationError)
async def _validation(request: Request, e: RequestValidationError):
    details = [{"champ": ".".join(str(x) for x in err["loc"][1:]), "message": err["msg"]} for err in e.errors()]
    return _reponse(422, "parametres_invalides", "Paramètres invalides", details=details)


@api_v1.exception_handler(HTTPException)
async def _http(request: Request, e: HTTPException):
    codes = {404: "introuvable", 405: "methode_non_permise"}
    return _reponse(e.status_code, codes.get(e.status_code, "erreur"), str(e.detail))


@api_v1.exception_handler(Exception)
async def _inattendue(request: Request, e: Exception):
    from Services import journal

    journal.erreur("api-v1", f"{request.method} {request.url.path}", e)
    return _reponse(500, "erreur_serveur", "Erreur du serveur : elle est notée dans les logs du site")


# --- Journal de chaque appel + en-têtes de limites ------------------------------------------
@api_v1.middleware("http")
async def _journal(request: Request, call_next):
    debut = time.monotonic()
    try:
        reponse = await call_next(request)
    except Exception:
        api_publique.liberer_quantite(getattr(request.state, "reserve", None))  # erreur imprévue : pas 5 min de réserve
        raise
    route = getattr(request.scope.get("route"), "path", None) or "inconnue"
    # Appels sans clé valide : pas notés (une rafale anonyme ne doit pas remplir la base)
    if route not in ("/docs", "/openapi.json", "/docs/oauth2-redirect") and getattr(request.state, "cle_id", None) is not None:
        from starlette.concurrency import run_in_threadpool

        await run_in_threadpool(
            api_publique.noter_appel, getattr(request.state, "cle_id", None), request.method, route, reponse.status_code,
            getattr(request.state, "quantite", 0), int((time.monotonic() - debut) * 1000),
            request.client.host if request.client else None,
        )
    # L'appel est noté (avec sa quantité) : la réserve faite pendant l'appel n'a plus lieu d'être
    api_publique.liberer_quantite(getattr(request.state, "reserve", None))
    reste = getattr(request.state, "reste", None)
    if reste:
        reponse.headers["X-Limite-Minute-Restante"] = str(reste["minute"])
        reponse.headers["X-Limite-Jour-Restante"] = str(reste["jour"])
    reponse.headers["X-Api-Version"] = api_publique.VERSION
    return reponse


# --- Accès ---------------------------------------------------------------------------------------
_bearer = HTTPBearer(auto_error=False, scheme_name="Clé (Bearer)", description="Authorization: Bearer it_live_…")
_entete = APIKeyHeader(name="X-Api-Cle", auto_error=False, scheme_name="Clé (X-Api-Cle)", description="X-Api-Cle: it_live_…")


def acces(permission: str):
    def verifier(request: Request, bearer: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 x_api_cle: str | None = Depends(_entete)) -> dict:
        brut = x_api_cle or (bearer.credentials.strip() if bearer else None)
        k = api_publique.trouver(brut or "")
        if k is None:
            raise ErreurApi(401, "cle_invalide", "Clé absente ou invalide (en-tête Authorization: Bearer it_live_…)")
        request.state.cle_id = k["id"]
        if not k["actif"]:
            raise ErreurApi(401, "cle_coupee", "Cette clé a été coupée par un admin du serveur")
        if not k["serveur_actif"]:
            raise ErreurApi(403, "serveur_inactif", "Le serveur de cette clé est désactivé")
        if permission not in k["permissions"]:
            raise ErreurApi(403, "permission_manquante", f"Cette clé n'a pas la permission « {permission} »")
        request.state.reste = api_publique.verifier_debit(k)
        return k

    return Depends(verifier)


def _ctx(k: dict) -> Contexte:
    """Isolation : seulement le serveur de la clé."""
    return Contexte(utilisateur_id=0, serveurs=[k["serveur_id"]], developpeur=True)


CHAMPS_COMPTE = """c.username, c.nom, c.biographie, c.lien_externe, c.categorie, c.verifie, c.prive,
       c.dernier_releve, c.derniere_erreur IS NOT NULL AS releve_en_erreur,
       s.actif, s.ajoute_le, u.discord_id AS va_discord_id, coalesce(u.nom, u.username) AS va_nom,
       g.id AS equipe_id, g.nom AS equipe,
       (SELECT r.abonnes FROM releves_comptes r WHERE r.compte_id = c.id ORDER BY r.jour DESC LIMIT 1) AS abonnes,
       (SELECT count(*) FROM publications p WHERE p.compte_id = c.id) AS publications,
       (SELECT max(p.publie_le) FROM publications p WHERE p.compte_id = c.id) AS derniere_publication"""
FROM_COMPTE = """FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
       LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
       LEFT JOIN membres m ON m.utilisateur_id = s.proprietaire_id AND m.serveur_id = s.serveur_id
       LEFT JOIN groupes g ON g.id = m.groupe_id"""


def _sortie(c: dict) -> dict:
    return {**c, "lien": lien_compte(c["username"])}


def _compte(db, k: dict, username: str) -> dict:
    c = db.execute(f"SELECT s.id AS suivi_id, c.id AS compte_id, {CHAMPS_COMPTE} {FROM_COMPTE} WHERE s.serveur_id = %s AND c.username = %s",
                   [k["serveur_id"], nettoyer_username(username)]).fetchone()
    if c is None:
        raise ErreurApi(404, "compte_inconnu", f"@{nettoyer_username(username)} n'est pas suivi sur le serveur de cette clé")
    return c


def _va(db, k: dict, discord_id: str | None) -> int | None:
    if discord_id is None:
        return None
    u = db.execute("SELECT id FROM utilisateurs WHERE discord_id = %s", [str(discord_id)]).fetchone()
    if u is None or not proprietaire_valide(k["serveur_id"], u["id"]):
        raise ErreurApi(422, "va_inconnu", "Ce VA (identifiant Discord) n'est pas membre du serveur de cette clé")
    return u["id"]


def _public(c: dict) -> dict:
    return _sortie({x: y for x, y in c.items() if x not in ("suivi_id", "compte_id")})


# --- Statut ---------------------------------------------------------------------------------------
@api_v1.get("/", tags=["Statut"], summary="Accueil (sans clé)")
def accueil():
    """Nom, version et où trouver la documentation. Ne demande pas de clé."""
    return {"api": "Dinos Tracking", "version": api_publique.VERSION, "documentation": f"{BASE}/docs",
            "openapi": f"{BASE}/openapi.json"}


@api_v1.get("/statut", tags=["Statut"], summary="La clé, son serveur et ses limites")
def statut(request: Request, k: dict = acces("lecture")):
    """Renvoie la version, le serveur de la clé, ses permissions, les limites et ce qu'il reste."""
    return {"api": "Dinos Tracking", "version": api_publique.VERSION,
            "serveur": {"id": k["serveur_id"], "nom": k["serveur_nom"]},
            "cle": {"nom": k["nom"], "permissions": k["permissions"]},
            "limites": api_publique.limites(k), "restant": request.state.reste}


# --- Comptes -------------------------------------------------------------------------------------
@api_v1.get("/comptes", tags=["Comptes"], summary="Lister les comptes suivis")
def lister_comptes(
    recherche: str | None = Query(default=None, max_length=60, description="Morceau du nom d'utilisateur ou du nom"),
    va: str | None = Query(default=None, description="Identifiant Discord du VA"),
    equipe: int | None = Query(default=None, description="Identifiant de l'équipe"),
    actifs: bool = Query(default=True, description="false : aussi les comptes en pause"),
    page: int = Query(default=1, ge=1),
    par_page: int = Query(default=50, ge=1, le=200),
    k: dict = acces("lecture"),
):
    conditions, params = ["s.serveur_id = %s"], [k["serveur_id"]]
    if actifs:
        conditions.append("s.actif")
    if recherche:
        conditions.append("(c.username ILIKE %s OR c.nom ILIKE %s)")
        params += [f"%{recherche}%", f"%{recherche}%"]
    if va:
        conditions.append("u.discord_id = %s")
        params.append(va)
    if equipe:
        conditions.append("g.id = %s")
        params.append(equipe)
    where = " AND ".join(conditions)
    with connexion_db() as db:
        total = db.execute(f"SELECT count(*) AS n {FROM_COMPTE} WHERE {where}", params).fetchone()["n"]
        lignes = db.execute(f"SELECT {CHAMPS_COMPTE} {FROM_COMPTE} WHERE {where} ORDER BY c.username LIMIT %s OFFSET %s",
                            params + [par_page, (page - 1) * par_page]).fetchall()
    return {"total": total, "page": page, "par_page": par_page, "comptes": [_sortie(c) for c in lignes]}


@api_v1.get("/comptes/{username}", tags=["Comptes"], summary="Un compte et ses chiffres")
def lire_compte(username: str = Path(max_length=60), k: dict = acces("lecture")):
    """Le compte, son VA, ses abonnés, et ses gains sur 7 et 30 jours."""
    with connexion_db() as db:
        c = _compte(db, k, username)
        g = db.execute(
            """SELECT (SELECT abonnes FROM releves_comptes WHERE compte_id = %(c)s AND jour <= %(j7)s ORDER BY jour DESC LIMIT 1) AS a7,
                      (SELECT abonnes FROM releves_comptes WHERE compte_id = %(c)s AND jour <= %(j30)s ORDER BY jour DESC LIMIT 1) AS a30,
                      (SELECT coalesce(sum(vues), 0) FROM publications WHERE compte_id = %(c)s AND publie_le > now() - interval '30 days') AS vues_30j,
                      (SELECT count(*) FROM publications WHERE compte_id = %(c)s AND publie_le > now() - interval '30 days') AS pubs_30j""",
            {"c": c["compte_id"], "j7": aujourdhui() - timedelta(days=7), "j30": aujourdhui() - timedelta(days=30)}).fetchone()
    ab = c["abonnes"]
    return {**_public(c), "chiffres": {
        "abonnes_gagnes_7j": ab - g["a7"] if ab is not None and g["a7"] is not None else None,
        "abonnes_gagnes_30j": ab - g["a30"] if ab is not None and g["a30"] is not None else None,
        "vues_publications_30j": g["vues_30j"], "publications_30j": g["pubs_30j"]}}


@api_v1.get("/comptes/{username}/historique", tags=["Comptes"], summary="Abonnés et vues, jour par jour")
def historique(username: str = Path(max_length=60), jours: int = Query(default=30, ge=1, le=365), k: dict = acces("lecture")):
    """Un point par jour : abonnés, abonnements, publications, et vues cumulées des publications suivies."""
    with connexion_db() as db:
        c = _compte(db, k, username)
        comptes = db.execute(
            """SELECT jour, abonnes, abonnements, publications FROM releves_comptes
               WHERE compte_id = %s AND jour > %s ORDER BY jour""", [c["compte_id"], aujourdhui() - timedelta(days=jours)]).fetchall()
        vues = {r["jour"]: r["vues"] for r in db.execute(
            """SELECT rp.jour, sum(rp.vues)::bigint AS vues FROM releves_publications rp JOIN publications p ON p.pk = rp.pk
               WHERE p.compte_id = %s AND rp.jour > %s GROUP BY rp.jour""", [c["compte_id"], aujourdhui() - timedelta(days=jours)]).fetchall()}
    return {"username": c["username"], "jours": [{**r, "vues_cumulees": vues.get(r["jour"])} for r in comptes]}


@api_v1.get("/comptes/{username}/publications", tags=["Comptes"], summary="Les publications d'un compte")
def publications(username: str = Path(max_length=60), limite: int = Query(default=30, ge=1, le=200),
                 depuis: datetime | None = Query(default=None, description="Seulement les publications après cette date"),
                 k: dict = acces("lecture")):
    """Vues (reels et vidéos seulement : Instagram ne donne pas celles des photos), likes, commentaires, hashtags."""
    with connexion_db() as db:
        c = _compte(db, k, username)
        lignes = db.execute(
            """SELECT pk, code, type, publie_le, vues, likes, commentaires, legende, hashtags, mentions, duree_video, lieu, musique
               FROM publications WHERE compte_id = %s AND (%s::timestamptz IS NULL OR publie_le > %s)
               ORDER BY publie_le DESC LIMIT %s""", [c["compte_id"], depuis, depuis, limite]).fetchall()
    return {"username": c["username"], "publications": [
        {**p, "lien": lien_publication(p["code"], p["type"])} for p in lignes]}


class CompteIn(BaseModel):
    username: str = Field(min_length=1, max_length=60, description="Nom d'utilisateur Instagram (avec ou sans @)")
    va_discord_id: str | None = Field(default=None, max_length=25, description="Identifiant Discord du VA (membre du serveur)")
    relever: bool = Field(default=True, description="Lancer un 1er relevé tout de suite")


@api_v1.post("/comptes", tags=["Comptes"], status_code=201, summary="Suivre un nouveau compte")
def ajouter_compte(body: CompteIn, request: Request, k: dict = acces("comptes")):
    """Vérifie le compte sur Instagram (refusé s'il est privé ou n'existe pas), puis le suit sur le serveur de la clé."""
    lim = api_publique.limites(k)
    request.state.reserve = api_publique.verifier_quantite(k["id"], "/comptes", 1, lim["ajouts_par_jour"], 24, "comptes ajoutés")
    with connexion_db() as db:
        proprietaire = _va(db, k, body.va_discord_id)
    try:
        with releves.client_libre() as cl:
            suivi.ajouter_suivi(cl, body.username, k["serveur_id"], proprietaire)
    except ValueError as e:
        raise ErreurApi(409 if "déjà suivi" in str(e) else 422, "refuse", str(e))
    except RuntimeError as e:
        raise ErreurApi(503, "instagram_indisponible", str(e), {"Retry-After": "60"})
    except (UserNotFound, ClientNotFoundError, ClientBadRequestError):
        raise ErreurApi(404, "inexistant_sur_instagram", f"@{nettoyer_username(body.username)} n'existe pas sur Instagram")
    except (LoginRequired, ChallengeRequired):
        raise ErreurApi(503, "instagram_indisponible", "Session Instagram en cours de reconnexion, réessayez dans un moment",
                        {"Retry-After": "120"})
    request.state.quantite = 1
    if body.relever:
        releves.lancer(nettoyer_username(body.username), None, f"API · {k['nom']}", None, automatique=True)
    with connexion_db() as db:
        return _public(_compte(db, k, body.username))


class CompteModifIn(BaseModel):
    va_discord_id: str | None = Field(default=None, max_length=25, description="Nouveau VA (null : sans VA)")
    actif: bool | None = Field(default=None, description="false : mettre en pause (historique gardé)")


@api_v1.patch("/comptes/{username}", tags=["Comptes"], summary="Changer le VA ou mettre en pause")
def modifier_compte(body: CompteModifIn, username: str = Path(max_length=60), k: dict = acces("comptes")):
    with connexion_db() as db:
        c = _compte(db, k, username)
        if "va_discord_id" in body.model_fields_set:
            db.execute("UPDATE suivis SET proprietaire_id = %s WHERE id = %s", [_va(db, k, body.va_discord_id), c["suivi_id"]])
        if body.actif is not None:
            db.execute("UPDATE suivis SET actif = %s WHERE id = %s", [body.actif, c["suivi_id"]])
    suivi._signaler()
    with connexion_db() as db:
        return _public(_compte(db, k, username))


@api_v1.delete("/comptes/{username}", tags=["Comptes"], summary="Ne plus suivre un compte (motif obligatoire)")
def retirer_compte(username: str = Path(max_length=60),
                   motif: str = Query(pattern="^(banni|performance|abandonne|autre)$",
                                      description="banni, performance (pas de performance), abandonne ou autre"),
                   detail: str | None = Query(default=None, max_length=200, description="Précision (facultatif)"),
                   k: dict = acces("comptes")):
    """Le compte part dans la Corbeille du site : toutes ses données restent, avec le motif, la date et la clé.
    Seuls les développeurs du site peuvent l'effacer pour de bon."""
    with connexion_db() as db:
        c = _compte(db, k, username)
    suivi.retirer_suivi(c["suivi_id"], ctx=_ctx(k), motif=motif, detail=detail, par_nom=f"API · {k['nom']}")
    return {"ok": True, "username": c["username"], "motif": motif}


# --- Relevés ---------------------------------------------------------------------------------------
class ReleveIn(BaseModel):
    comptes: list[str] | None = Field(default=None, max_length=500, description="Noms d'utilisateur (sinon : tous=true)")
    tous: bool = Field(default=False, description="Tous les comptes actifs du serveur")
    quand: datetime | None = Field(default=None, description="Date et heure du relevé (vide : tout de suite ; 30 jours au plus)")


def _programme(db, k: dict, rid: int) -> dict:
    p = db.execute("SELECT * FROM releves_programmes WHERE id = %s AND serveur_id = %s", [rid, k["serveur_id"]]).fetchone()
    if p is None:
        raise ErreurApi(404, "releve_inconnu", "Relevé introuvable sur le serveur de cette clé")
    comptes = db.execute(
        "SELECT username, dernier_releve, EXISTS (SELECT 1 FROM file_releves f WHERE f.compte_id = c.id) AS en_file "
        "FROM comptes_instagram c WHERE c.id = ANY(%s) ORDER BY username", [p["compte_ids"]]).fetchall()
    return {"id": p["id"], "etat": p["etat"], "quand": p["quand"], "cree_le": p["cree_le"], "comptes": comptes}


@api_v1.post("/releves", tags=["Relevés"], status_code=202, summary="Relever tout de suite ou programmer")
def demander_releve(body: ReleveIn, request: Request, k: dict = acces("releves")):
    """Les relevés passent par la même file que le site (avant la tournée normale). Limite : relevés de comptes par heure."""
    with connexion_db() as db:
        if body.tous:
            ids = [r["id"] for r in db.execute("SELECT compte_id AS id FROM suivis WHERE serveur_id = %s AND actif",
                                               [k["serveur_id"]]).fetchall()]
        else:
            noms = sorted({nettoyer_username(x) for x in (body.comptes or [])})
            if not noms:
                raise ErreurApi(422, "parametres_invalides", "Donnez « comptes » ou « tous »: true")
            trouves = db.execute(
                """SELECT c.id, c.username FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
                   WHERE s.serveur_id = %s AND s.actif AND c.username = ANY(%s)""", [k["serveur_id"], noms]).fetchall()
            inconnus = sorted(set(noms) - {t["username"] for t in trouves})
            if inconnus:
                raise ErreurApi(404, "compte_inconnu", "Pas suivis (ou en pause) sur ce serveur : " + ", ".join(f"@{x}" for x in inconnus[:20]))
            ids = [t["id"] for t in trouves]
    if not ids:
        raise ErreurApi(422, "aucun_compte", "Aucun compte actif à relever")
    ici = maintenant()
    if body.quand and body.quand.tzinfo is None:
        raise ErreurApi(422, "parametres_invalides", "« quand » doit avoir un fuseau (ex. 2026-11-25T20:00:00+01:00)")
    if body.quand and body.quand > ici + timedelta(days=30):
        raise ErreurApi(422, "parametres_invalides", "30 jours à l'avance au plus")
    request.state.reserve = api_publique.verifier_quantite(k["id"], "/releves", len(ids), api_publique.limites(k)["releves_par_heure"], 1,
                                                           "relevés de comptes")
    request.state.quantite = len(ids)
    tout_de_suite = body.quand is None or body.quand <= ici + timedelta(seconds=30)
    with connexion_db() as db:
        rid = db.execute(
            "INSERT INTO releves_programmes (serveur_id, cle_id, compte_ids, quand, etat) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            [k["serveur_id"], k["id"], ids, ici if tout_de_suite else body.quand, "lance" if tout_de_suite else "programme"],
        ).fetchone()["id"]
    if tout_de_suite:
        releves.lancer(None, None, f"API · {k['nom']}", None, automatique=True, compte_ids=ids, priorite=6)
    with connexion_db() as db:
        return _programme(db, k, rid)


@api_v1.get("/releves", tags=["Relevés"], summary="Les relevés demandés par l'API sur ce serveur")
def lister_releves(etat: str | None = Query(default=None, pattern="^(programme|lance|annule)$"), k: dict = acces("lecture")):
    with connexion_db() as db:
        lignes = db.execute(
            """SELECT id, etat, quand, cree_le, cardinality(compte_ids) AS nb_comptes FROM releves_programmes
               WHERE serveur_id = %s AND (%s::text IS NULL OR etat = %s) ORDER BY quand DESC LIMIT 100""",
            [k["serveur_id"], etat, etat]).fetchall()
    return {"releves": lignes}


@api_v1.get("/releves/{releve_id}", tags=["Relevés"], summary="Où en est un relevé")
def lire_releve(releve_id: int, k: dict = acces("lecture")):
    """« programme » : pas encore l'heure ; « lance » : dans la file (en_file) ou fait (dernier_releve) ; « annule »."""
    with connexion_db() as db:
        return _programme(db, k, releve_id)


@api_v1.delete("/releves/{releve_id}", tags=["Relevés"], summary="Annuler un relevé programmé")
def annuler_releve(releve_id: int, k: dict = acces("releves")):
    with connexion_db() as db:
        p = _programme(db, k, releve_id)
        if p["etat"] != "programme":
            raise ErreurApi(409, "deja_lance", "Ce relevé est déjà lancé (ou annulé) : il ne peut plus être annulé")
        db.execute("UPDATE releves_programmes SET etat = 'annule' WHERE id = %s", [releve_id])
        return _programme(db, k, releve_id)


# --- Équipe, statistiques, alertes -------------------------------------------------------------------
@api_v1.get("/va", tags=["Équipe"], summary="Les VA du serveur")
def lister_va(k: dict = acces("lecture")):
    with connexion_db() as db:
        return {"va": db.execute(
            """SELECT u.discord_id, coalesce(u.nom, u.username) AS nom, m.role, g.id AS equipe_id, g.nom AS equipe,
                      (SELECT count(*) FROM suivis s WHERE s.serveur_id = m.serveur_id AND s.actif AND s.proprietaire_id = u.id) AS comptes
               FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id LEFT JOIN groupes g ON g.id = m.groupe_id
               WHERE m.serveur_id = %s AND m.present AND m.actif ORDER BY 2""", [k["serveur_id"]]).fetchall()}


@api_v1.get("/equipes", tags=["Équipe"], summary="Les équipes du serveur")
def lister_equipes(k: dict = acces("lecture")):
    with connexion_db() as db:
        return {"equipes": db.execute(
            """SELECT g.id, g.nom, (SELECT count(*) FROM membres m WHERE m.groupe_id = g.id AND m.present) AS membres
               FROM groupes g WHERE g.serveur_id = %s ORDER BY lower(g.nom)""", [k["serveur_id"]]).fetchall()}


@api_v1.get("/stats/top", tags=["Statistiques"], summary="Top des VA, équipes ou comptes")
def top(periode: int = Query(default=7, description="1 (aujourd'hui), 7, 30 ou 90 jours"),
        par: str = Query(default="va", pattern="^(va|equipes|comptes)$"),
        tri: str = Query(default="vues", pattern="^(vues|abonnes|croissance|engagement)$"),
        k: dict = acces("lecture")):
    """« actuel » = la période, « avant » = la période d'avant (même durée)."""
    if periode not in (1, 7, 30, 90):
        raise ErreurApi(422, "parametres_invalides", "periode : 1, 7, 30 ou 90")
    t = analyse.top(_ctx(k), periode)
    lignes = sorted(t[par], key=lambda l: -(l["actuel"][tri] if l["actuel"][tri] is not None else float("-inf")))
    return {"periode": {"jours": periode, "du": t["du"], "au": t["au"]}, "par": par, "tri": tri,
            "lignes": [{x: y for x, y in l.items() if x != "id"} for l in lignes]}


@api_v1.get("/alertes", tags=["Alertes"], summary="Les alertes du serveur")
def lister_alertes(k: dict = acces("lecture")):
    return {"alertes": [{"id": a["id"], "nom": a["nom"], "type": a["type"], "params": a["params"], "actif": a["actif"],
                         "tous_serveurs": a["serveur_id"] is None} for a in alertes.lister([k["serveur_id"]])]}


@api_v1.get("/notifications", tags=["Alertes"], summary="Les notifications récentes du serveur")
def lister_notifications(jours: int = Query(default=3, ge=1, le=3), k: dict = acces("lecture")):
    """Les notifications des alertes sur les comptes (et les VA) de ce serveur. Gardées 3 jours."""
    sv = k["serveur_id"]
    with connexion_db() as db:
        return {"notifications": db.execute(
            """SELECT n.id, n.message, n.cree_le, a.nom AS alerte, a.type, c.username
               FROM notifications n JOIN alertes a ON a.id = n.alerte_id LEFT JOIN comptes_instagram c ON c.id = n.compte_id
               WHERE n.cree_le > now() - make_interval(days => %s) AND (a.serveur_id IS NULL OR a.serveur_id = %s)
                 AND (n.serveur_id = %s OR (n.serveur_id IS NULL AND n.compte_id IS NOT NULL AND EXISTS
                      (SELECT 1 FROM suivis s WHERE s.compte_id = n.compte_id AND s.serveur_id = %s AND s.actif)))
               ORDER BY n.id DESC LIMIT 200""", [jours, sv, sv, sv]).fetchall()}
