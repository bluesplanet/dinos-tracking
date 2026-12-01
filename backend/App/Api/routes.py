"""Routes /api/... du site. Toutes (sauf /api/token) demandent d'être connecté avec Discord.

Multi-serveur : chaque serveur Discord accepté est un espace séparé, et la personne a un
rôle sur chacun (admin / tl / utilisateur). L'en-tête X-Serveurs dit quels serveurs elle a
sélectionnés ; elle voit sur chacun ce que son rôle permet (voir Services/suivi.py).

Plusieurs personnes peuvent être connectées en même temps : chaque requête est vérifiée
séparément. Seuls les appels à Instagram passent un par un (un seul relevé à la fois).
"""

import threading
import time
from collections import defaultdict, deque
from dataclasses import replace

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from instagrapi.exceptions import (
    ChallengeRequired,
    ClientBadRequestError,
    ClientNotFoundError,
    LoginRequired,
    UserNotFound,
)
from pydantic import BaseModel, Field

from Api import releves, serveurs
from Api.auth import (
    connecter,
    contexte_requete,
    developpeur_requis,
    echanger_code,
    mes_guilds_discord,
    utilisateur_connecte,
)
from database import connexion_db
from Services import suivi, vues

router = APIRouter(prefix="/api")
connecte = Depends(utilisateur_connecte)
avec_contexte = Depends(contexte_requete)
developpeur = Depends(developpeur_requis)

# --- Droits sur un serveur ---------------------------------------------------
def _role(moi: dict, serveur_id: int, *roles: str) -> str:
    """Le rôle de moi sur ce serveur ; refuse s'il n'y a pas accès ou pas l'un des `roles`."""
    role = serveurs.role_sur(moi, serveur_id)
    if role is None:
        raise HTTPException(404, "Serveur introuvable ou pas accessible")
    if roles and role not in roles:
        raise HTTPException(403, "Ton rôle sur ce serveur ne permet pas ça")
    return role


def _peut_attribuer(moi: dict, serveur_id: int, proprietaire_id: int) -> None:
    """Admin : à n'importe qui du serveur. TL : à lui ou à un membre de son groupe. Utilisateur : à lui."""
    role = _role(moi, serveur_id)
    if not serveurs.proprietaire_valide(serveur_id, proprietaire_id):
        raise HTTPException(400, "Cette personne n'a pas accès à ce serveur")
    if proprietaire_id == moi["id"] or role == "admin":
        return
    groupe = serveurs.groupe_sur(moi, serveur_id)
    if role == "tl" and groupe is not None:
        if any(m["id"] == proprietaire_id for m in serveurs.lister_membres(serveur_id, groupe_id=groupe)):
            return
    raise HTTPException(403, "Tu ne peux pas attribuer un compte à cette personne")


# --- Connexion Discord -------------------------------------------------------
class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    redirect_uri: str = Field(min_length=8, max_length=300)  # l'adresse du site (enregistrée dans OAuth2 > Redirects)


@router.post("/token")
def token(body: CodeIn, request: Request):
    """Échange le code Discord contre un access_token. Crée le compte à la 1re connexion."""
    from Api.auth import limiter

    limiter("token", request.client.host if request.client else None, 10, 60,
            "Trop de tentatives de connexion : réessaie dans une minute")
    access_token = echanger_code(body.code, body.redirect_uri)
    connecter(access_token, request.client.host if request.client else None)  # refuse si aucun serveur accepté
    return {"access_token": access_token}


@router.get("/moi")
def moi(moi: dict = connecte):
    """La personne, ses serveurs accessibles et son rôle sur chacun."""
    return moi


# --- Serveurs acceptés (développeur) -----------------------------------------
class ServeurIn(BaseModel):
    guild_id: str = Field(pattern=r"^\d{15,22}$", description="ID du serveur Discord (que des chiffres)")
    nom: str | None = Field(default=None, max_length=100)  # sinon : pris dans tes serveurs Discord


class ServeurEtatIn(BaseModel):
    actif: bool


@router.get("/serveurs", dependencies=[developpeur])
def liste_serveurs():
    return serveurs.lister_serveurs()


@router.get("/serveurs/discord", dependencies=[developpeur])
def mes_serveurs_discord(guilds: list = Depends(mes_guilds_discord)):
    """Tes serveurs Discord (avec leur nom), pour les ajouter en un clic."""
    deja = {s["guild_id"] for s in serveurs.lister_serveurs()}
    return sorted(
        ({"guild_id": g["id"], "nom": g["name"], "deja_ajoute": g["id"] in deja} for g in guilds),
        key=lambda g: (g["deja_ajoute"], (g["nom"] or "").lower()),
    )


@router.post("/serveurs", status_code=201, dependencies=[developpeur])
def ajouter_serveur(body: ServeurIn, guilds: list = Depends(mes_guilds_discord)):
    nom = (body.nom or "").strip() or next((g["name"] for g in guilds if g["id"] == body.guild_id), None)
    return serveurs.ajouter_serveur(body.guild_id, nom)


@router.get("/utilisateurs", dependencies=[developpeur])
def personnes():
    """Tout le monde, avec ses serveurs et rôles (pour « Voir comme »)."""
    return serveurs.lister_personnes()


@router.patch("/serveurs/{serveur_id}", dependencies=[developpeur])
def modifier_serveur(serveur_id: int, body: ServeurEtatIn):
    try:
        return serveurs.modifier_serveur(serveur_id, body.actif)
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.delete("/serveurs/{serveur_id}", dependencies=[developpeur])
def supprimer_serveur(serveur_id: int):
    try:
        serveurs.supprimer_serveur(serveur_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


# --- Membres et groupes d'un serveur -----------------------------------------
class ModifMembreIn(BaseModel):
    role: str | None = None
    groupe_id: int | None = None
    actif: bool | None = None


class GroupeIn(BaseModel):
    nom: str = Field(min_length=1, max_length=60)


@router.get("/serveurs/{serveur_id}/membres")
def membres(serveur_id: int, moi: dict = connecte):
    """Admin du serveur : tout le monde. TL : les membres de son groupe."""
    role = _role(moi, serveur_id, "admin", "tl")
    if role == "admin":
        return serveurs.lister_membres(serveur_id)
    groupe = serveurs.groupe_sur(moi, serveur_id)
    return serveurs.lister_membres(serveur_id, groupe_id=groupe) if groupe else []


def _droits_changes() -> None:
    """Rôle, équipe ou bannissement changé : les pages ouvertes relisent leurs droits tout de suite."""
    from Services import evenements

    evenements.publier("acces", "membres")


@router.patch("/serveurs/{serveur_id}/membres/{utilisateur_id}")
def modifier_membre(serveur_id: int, utilisateur_id: int, body: ModifMembreIn, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    changements = body.model_dump(include=body.model_fields_set)  # seulement les champs envoyés
    for cle in ("role", "actif"):
        if changements.get(cle) is None:
            changements.pop(cle, None)
    try:
        resultat = serveurs.modifier_membre(serveur_id, utilisateur_id, changements, par=moi)
    except LookupError as e:
        raise HTTPException(404, str(e))
    _droits_changes()
    return resultat


@router.post("/serveurs/{serveur_id}/membres/{utilisateur_id}/bannir")
def bannir_membre(serveur_id: int, utilisateur_id: int, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    try:
        resultat = serveurs.bannir_membre(serveur_id, utilisateur_id, par=moi)
    except LookupError as e:
        raise HTTPException(404, str(e))
    _droits_changes()
    return resultat


@router.delete("/serveurs/{serveur_id}/membres/{utilisateur_id}/bannir")
def lever_bannissement(serveur_id: int, utilisateur_id: int, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    try:
        serveurs.lever_bannissement(serveur_id, utilisateur_id, par=moi)
    except LookupError as e:
        raise HTTPException(404, str(e))
    _droits_changes()
    return {"ok": True}


@router.get("/serveurs/{serveur_id}/groupes")
def groupes(serveur_id: int, moi: dict = connecte):
    role = _role(moi, serveur_id)
    liste = serveurs.lister_groupes(serveur_id)
    return liste if role == "admin" else [g for g in liste if g["id"] == serveurs.groupe_sur(moi, serveur_id)]


@router.post("/serveurs/{serveur_id}/groupes", status_code=201)
def creer_groupe(serveur_id: int, body: GroupeIn, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    return serveurs.creer_groupe(serveur_id, body.nom)


@router.patch("/serveurs/{serveur_id}/groupes/{groupe_id}")
def renommer_groupe(serveur_id: int, groupe_id: int, body: GroupeIn, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    try:
        return serveurs.renommer_groupe(serveur_id, groupe_id, body.nom)
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.delete("/serveurs/{serveur_id}/groupes/{groupe_id}")
def supprimer_groupe(serveur_id: int, groupe_id: int, moi: dict = connecte):
    _role(moi, serveur_id, "admin")
    try:
        serveurs.supprimer_groupe(serveur_id, groupe_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


# --- Suivis (un compte Instagram suivi sur un serveur) -----------------------
class SuiviIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    serveur_id: int
    proprietaire_id: int | None = None  # par défaut : soi-même


AJOUTS_HEURE = 60  # comptes ajoutés à la main par personne et par heure (chaque ajout lit Instagram)


@router.post("/suivis", status_code=201)
def ajouter_suivi(body: SuiviIn, moi: dict = connecte):
    proprietaire_id = body.proprietaire_id if body.proprietaire_id is not None else moi["id"]
    _peut_attribuer(moi, body.serveur_id, proprietaire_id)
    _limiter_ajouts(moi)
    try:
        with releves.client_libre() as cl:
            return suivi.ajouter_suivi(cl, body.username, body.serveur_id, proprietaire_id)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except (UserNotFound, ClientNotFoundError, ClientBadRequestError):
        raise HTTPException(404, f"@{suivi.nettoyer_username(body.username)} n'existe pas sur Instagram")
    except (LoginRequired, ChallengeRequired):
        raise HTTPException(503, "Session Instagram perdue : reconnexion en cours, réessaie dans un moment")


class ImportIn(BaseModel):
    texte: str = Field(max_length=200_000)
    serveur_id: int
    proprietaire_id: int | None = None
    relever: bool = True


@router.post("/suivis/import", status_code=202)
def importer_liste(body: ImportIn, moi: dict = connecte):
    """Importe une liste de comptes (contenu d'un .txt) : ajoutés en arrière-plan."""
    from Services import imports

    proprietaire_id = body.proprietaire_id if body.proprietaire_id is not None else moi["id"]
    _peut_attribuer(moi, body.serveur_id, proprietaire_id)
    noms = imports.lire_liste(body.texte)
    _limiter_imports(moi, len(noms))
    import_id = imports.lancer(noms, body.serveur_id, proprietaire_id, moi["nom"] or moi["username"], body.relever,
                               releves.client_libre, releves.lancer, par_id=moi["id"])
    return imports.etat(import_id)


@router.get("/suivis/import-actif")
def import_actif(moi: dict = connecte):
    """Mon dernier import (pour le panneau de suivi, sur toutes les pages)."""
    from Services import imports

    return imports.dernier(moi["id"])


@router.post("/suivis/import/{import_id}/pause")
def pause_import(import_id: str, pause: bool = True, moi: dict = connecte):
    from Services import imports

    e = imports.etat(import_id)
    if e is None or not (moi["developpeur"] or e.get("par_id") == moi["id"]):
        raise HTTPException(404, "Import inconnu")
    return imports.mettre_en_pause(import_id, pause)


@router.get("/suivis/import/{import_id}")
def suivre_import(import_id: str, moi: dict = connecte):
    from Services import imports

    e = imports.etat(import_id)
    if e is None or not (moi["developpeur"] or e.get("par_id") == moi["id"]):
        raise HTTPException(404, "Import inconnu")
    return e


@router.get("/recherche-instagram")
def recherche_instagram(q: str = "", mc: tuple = avec_contexte):
    """Suggestions de comptes Instagram pour le champ « Suivre un compte », avec photo."""
    from Services import journal, recherche

    moi, ctx = mc
    try:
        resultats = recherche.chercher(moi["id"], q, releves.client_libre)
    except recherche.TropVite:
        raise HTTPException(429, "Doucement : une recherche toutes les 2 secondes")
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except (LoginRequired, ChallengeRequired):
        raise HTTPException(503, "Session Instagram perdue : reconnexion en cours, réessaie dans un moment")
    except Exception as e:
        journal.erreur("api", f"Recherche Instagram « {q[:30]} »", e)
        raise HTTPException(502, "La recherche Instagram n'a pas répondu")
    deja = {s["username"] for s in suivi.lister_suivis(ctx)}
    return [{**r, "deja_suivi": r["username"] in deja} for r in resultats]


@router.get("/photo-instagram")
def photo_instagram(u: str, s: str):
    """Photo de profil Instagram relayée (seulement les adresses signées par la recherche)."""
    from Services import recherche

    try:
        contenu, type_image = recherche.photo(u, s)
    except PermissionError:
        raise HTTPException(404, "Photo inconnue")
    except Exception:
        raise HTTPException(502, "Photo indisponible")
    from Services.images import TYPES_IMAGES

    type_image = type_image if type_image in TYPES_IMAGES else "application/octet-stream"
    return Response(content=contenu, media_type=type_image, headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/suivis/{suivi_id}")
def retirer_suivi(suivi_id: int, motif: str | None = None, detail: str | None = None, supprimer: bool = False,
                  mc: tuple = avec_contexte):
    """Ne plus suivre : le compte part dans la Corbeille (données gardées), avec un motif obligatoire.
    Effacer pour de bon (supprimer=true) : développeurs seulement."""
    moi, ctx = mc
    if supprimer and not moi["developpeur"]:
        raise HTTPException(403, "Seul un développeur peut effacer un compte pour de bon")
    if not suivi.retirer_suivi(suivi_id, supprimer=supprimer, ctx=ctx, motif=motif, detail=detail,
                               par_id=moi["id"], par_nom=moi["nom"] or moi["username"]):
        raise HTTPException(404, "Ce suivi n'existe pas ou n'est pas dans tes comptes")
    return {"ok": True}


# --- Les deux vues du site ---------------------------------------------------
def _jours(jours: int) -> int:
    if not 1 <= jours <= 3650:
        raise HTTPException(422, "La période doit faire entre 1 et 3650 jours")
    return jours


@router.get("/vue/comptes")
def vue_comptes(jours: int = 30, mc: tuple = avec_contexte):
    """La liste du côté gauche : un élément par compte, avec favori et motif d'urgence."""
    return vues.liste_comptes(mc[1], _jours(jours))


@router.get("/comptes/{username}/fiche")
def fiche_compte(username: str, jours: int = 30, mc: tuple = avec_contexte):
    return vues.fiche(username, mc[1], _jours(jours))


@router.get("/comptes/{username}/metriques")
def metriques_compte(username: str, court: bool = False, mc: tuple = avec_contexte):
    """Fenêtre « Métriques » (icône à côté du nom) ; court=1 : les 6 chiffres du haut de la fiche."""
    from Services import metriques

    return metriques.calculer(username, mc[1], court=court)


class PubSuivieIn(BaseModel):
    pk: str | None = Field(default=None, max_length=40)
    lien: str | None = Field(default=None, max_length=300)


@router.get("/pubs-suivies")
def lister_pubs_suivies(compte: str | None = None, mc: tuple = avec_contexte):
    from Services import pubs_suivies

    compte_id = None
    if compte:
        with connexion_db() as db:
            compte_id = suivi.trouver_compte(db, compte, mc[1])["id"]
    return pubs_suivies.lister(mc[0], mc[1], compte_id)


@router.post("/pubs-suivies", status_code=201)
def suivre_pub(body: PubSuivieIn, mc: tuple = avec_contexte):
    """Lance le suivi d'une pub : pk (déjà relevée) ou lien (sinon). Refus : doublon, places prises, trop ancienne."""
    from Services import pubs_suivies

    if not body.pk and not body.lien:
        raise HTTPException(422, "Donne la pub à suivre (lien)")
    try:
        r = pubs_suivies.ajouter(mc[0], mc[1], pk=body.pk, lien=body.lien, client_libre=releves.client_libre)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    return {**r, **pubs_suivies.lister(mc[0], mc[1])["places"]}


@router.post("/pubs-suivies/{suivi_id}/arreter")
def arreter_pub_suivie(suivi_id: int, mc: tuple = avec_contexte):
    from Services import pubs_suivies

    try:
        return pubs_suivies.arreter(suivi_id, mc[0], mc[1])
    except PermissionError as e:
        raise HTTPException(403, str(e)) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None


@router.put("/comptes/{username}/favori")
def ajouter_favori(username: str, mc: tuple = avec_contexte):
    return {"favori": vues.basculer_favori(username, mc[1], True)}


@router.delete("/comptes/{username}/favori")
def retirer_favori(username: str, mc: tuple = avec_contexte):
    return {"favori": vues.basculer_favori(username, mc[1], False)}


@router.get("/vue/globale")
def vue_globale(jours: int = 30, mes: bool = False, mc: tuple = avec_contexte):
    """mes=true : seulement les comptes dont la personne est propriétaire (« Mes comptes »)."""
    ctx = replace(mc[1], seulement_moi=True) if mes else mc[1]
    return vues.vue_globale(ctx, _jours(jours))


@router.get("/personnes/{utilisateur_id}")
def fiche_personne(utilisateur_id: int, jours: int = 30, mc: tuple = avec_contexte):
    """La petite fenêtre d'un propriétaire : son rôle, ses chiffres et ses comptes (ceux qu'on a le droit de voir)."""
    return vues.personne(utilisateur_id, mc[1], _jours(jours))


@router.get("/publications/{pk}/detail")
def detail_publication(pk: str, mc: tuple = avec_contexte):
    """La fenêtre d'une publication : légende complète, chiffres, évolution, comparaison au compte."""
    return vues.detail_publication(pk, mc[1])


@router.get("/images/{cle}")
def image(cle: str):
    """Photo de profil ou miniature copiée d'Instagram (contenu public, sans connexion)."""
    with connexion_db() as db:
        img = db.execute("SELECT type, contenu FROM images WHERE cle = %s", [cle]).fetchone()
    if img is None:
        raise HTTPException(404, "Image introuvable")
    from Services.images import TYPES_IMAGES

    type_ = img["type"] if img["type"] in TYPES_IMAGES else "application/octet-stream"  # jamais servi comme page
    return Response(content=bytes(img["contenu"]), media_type=type_,
                    headers={"Cache-Control": "public, max-age=86400"})



# --- Relevé (collecte sur Instagram, en arrière-plan) ------------------------
class ReleveIn(BaseModel):
    username: str | None = None


_lancements: dict[tuple, deque] = defaultdict(deque)
_verrou_lancements = threading.Lock()
LIMITES_RELEVER = {True: (4, "4 tournées complètes par heure"), False: (60, "60 relevés de compte par heure")}


def _limiter_ajouts(moi: dict) -> None:
    """Les comptes relecteurs sont partagés : 60 ajouts par heure et par personne (devs : sans limite)."""
    if moi["developpeur"]:
        return
    ici = time.monotonic()
    with _verrou_lancements:
        q = _lancements[(moi["id"], "ajout")]
        while q and q[0] < ici - 3600:
            q.popleft()
        if len(q) >= AJOUTS_HEURE:
            minutes = int((q[0] + 3600 - ici) / 60) + 1
            raise HTTPException(429, f"Doucement : {AJOUTS_HEURE} comptes ajoutés par heure au plus. Réessaie dans {minutes} min.")
        q.append(ici)


IMPORTS_JOUR = 600  # noms importés par personne et par 24 h (chaque nom = une lecture Instagram)


def _limiter_imports(moi: dict, n: int) -> None:
    if moi["developpeur"]:
        return
    ici = time.monotonic()
    with _verrou_lancements:
        q = _lancements[(moi["id"], "import")]
        while q and q[0][0] < ici - 86400:
            q.popleft()
        deja = sum(x[1] for x in q)
        if deja + n > IMPORTS_JOUR:
            raise HTTPException(429, f"Doucement : {IMPORTS_JOUR} comptes importés par 24 h au plus (déjà {deja}).")
        q.append((ici, n))


def _limiter_relever(moi: dict, complet: bool) -> None:
    """Pas de tournées en boucle : par personne, 4 tournées complètes et 60 comptes par heure (devs : sans limite)."""
    if moi["developpeur"]:
        return
    maximum, texte = LIMITES_RELEVER[complet]
    ici = time.monotonic()
    with _verrou_lancements:
        q = _lancements[(moi["id"], complet)]
        while q and q[0] < ici - 3600:
            q.popleft()
        if len(q) >= maximum:
            minutes = int((q[0] + 3600 - ici) / 60) + 1
            raise HTTPException(429, f"Doucement : {texte} au plus. Réessaie dans {minutes} min.")
        q.append(ici)


@router.post("/releve", status_code=202)
def lancer_releve(body: ReleveIn, mc: tuple = avec_contexte):
    """Relève un compte, ou tous les comptes visibles sur les serveurs sélectionnés."""
    moi, ctx = mc
    _limiter_relever(moi, complet=not body.username)
    if body.username:
        with connexion_db() as db:
            suivi.trouver_compte(db, body.username, ctx)  # refuse si pas visible
    # « @Nom » -> « nom » : sinon la tournée serait créée avec 0 compte
    releves.lancer(suivi.nettoyer_username(body.username) if body.username else None, ctx, moi["nom"] or moi["username"], moi["id"])
    return releves.etat()


@router.get("/releve")
def suivre_releve(moi: dict = connecte):
    """L'état du relevé. Le détail (noms des comptes) seulement pour qui l'a lancé, ou un développeur."""
    e = releves.etat_recent()
    if moi["developpeur"] or moi["id"] == e["lance_par_id"]:
        return e
    # Tournée lancée par quelqu'un d'autre : ni le détail, ni son nom (règle du masquage)
    return {**e, "resultats": [], "erreur": None, "lance_par": None, "lance_par_id": None}
