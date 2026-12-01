"""Point d'entrée de l'API du tracking.

Lancer depuis backend/App :
    ..\\..\\.venv\\Scripts\\python.exe -m uvicorn main:app --port 8020

- /api/...  : les routes (Api/routes.py, et Api/routes_gestion.py pour Contrôle / Administration)
- /         : l'interface, si elle a été construite (frontend/dist)
- /dinos-tracking-v1 : API REST publique (doc sur /dinos-tracking-v1/docs)

Au démarrage, le planificateur du relevé automatique se lance (voir Api/releves.py).
"""

from contextlib import asynccontextmanager

import asyncio
import json

from fastapi import FastAPI, Request, WebSocket
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from Api import releves
from Api.config import DIR_FRONTEND
from Api.routes import router
from Api.routes_gestion import router as router_gestion


@asynccontextmanager
async def demarrage(app: FastAPI):
    from Services import chiffrement, images, journal, menage

    # Clé de chiffrement perdue alors que la base a des secrets : on s'arrête ici (message clair)
    chiffrement.verifier_au_demarrage()
    n = images.signer_anciennes()
    if n:
        journal.noter("info", "serveur", f"{n} image(s) passée(s) à une adresse signée")
    journal.noter("info", "serveur", "Site démarré")
    menage.demarrer()
    releves.demarrer_planificateur()
    from Services import alertes

    alertes.demarrer()
    from Services import discord

    discord.demarrer()
    from Services import bot_discord

    try:
        bot_discord.demarrer()  # seulement si un jeton est réglé (Administration > Intégrations > Bot Discord)
    except Exception as e:  # le bot est facultatif : jamais bloquant pour le site
        journal.erreur("connexion", "Démarrage du bot Discord", e)
    from Services import evenements

    evenements.demarrer()
    yield


# Pas de /docs ni /openapi.json pour les routes internes du site (elles listaient toute l'administration).
# La documentation publique est celle de l'API Dinos Tracking V1 : /dinos-tracking-v1/docs
app = FastAPI(title="Dinos Tracking", version="1.0.0", lifespan=demarrage, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(router_gestion)

# En-têtes de sécurité du navigateur (protections de secours : pas de contenu d'ailleurs, pas d'affichage dans un cadre)
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob: https://cdn.discordapp.com; connect-src 'self' ws: wss:; font-src 'self' data:; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self' https://discord.com")


@app.middleware("http")
async def entetes_securite(request: Request, call_next):
    reponse = await call_next(request)
    reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
    reponse.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    reponse.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    chemin = request.url.path
    # La doc interactive de l'API (Swagger) charge ses fichiers ailleurs : pas de CSP stricte pour elle
    if not chemin.startswith(("/dinos-tracking-v1", "/insta-tracking-v1")):
        reponse.headers.setdefault("X-Frame-Options", "DENY")
        reponse.headers.setdefault("Content-Security-Policy", CSP)
    return reponse

# API REST publique « Dinos Tracking V1 » : à part des routes /api/ du site (ses clés, ses limites, sa doc)
from Api.routes_v1 import BASE as BASE_API_V1, api_v1  # noqa: E402

app.mount(BASE_API_V1, api_v1)
# Ancienne adresse (avant le nom Dinos Tracking) : gardée pour les outils déjà branchés dessus
app.mount("/insta-tracking-v1", api_v1)


@app.websocket("/api/ws")
async def temps_reel(ws: WebSocket):
    """Temps réel. Le 1er message de la page donne son jeton : {"jeton": ..., "voir_comme": ...}
    (pas dans l'adresse, pour qu'il n'apparaisse jamais dans les journaux du serveur)."""
    from fastapi import HTTPException

    from Api import serveurs
    from Api.auth import connecter, noter_echec, verifier_ip
    from Services import evenements

    ip = ws.client.host if ws.client else None
    await ws.accept()
    try:
        verifier_ip(ip)  # trop de jetons refusés depuis cette adresse : on ne demande plus à Discord
        bonjour = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        jeton = str(bonjour.get("jeton") or "")
        if not jeton:
            raise ValueError("Pas de jeton")
        try:
            moi = await run_in_threadpool(connecter, jeton, ip)
        except HTTPException as e:
            if e.status_code == 401:
                noter_echec(ip)
            raise
        voir = str(bonjour.get("voir_comme") or "")
        if voir and moi["developpeur"] and voir.isdigit():
            cible = await run_in_threadpool(serveurs.charger_moi, int(voir))
            if cible:
                moi = cible
    except Exception:
        await ws.close(code=4401)
        return
    await evenements.suivre(ws, {"id": moi["id"], "developpeur": bool(moi["developpeur"])})


@app.exception_handler(Exception)
async def erreur_inattendue(request: Request, exc: Exception):
    """Toute erreur imprévue : notée dans le journal (Administration > Logs), réponse 500 propre."""
    from Services import journal

    journal.erreur("api", f"{request.method} {request.url.path}", exc)
    return JSONResponse(status_code=500, content={"detail": "Erreur du serveur : elle est notée dans les logs"})


@app.exception_handler(ValueError)
async def erreur_valeur(request: Request, exc: ValueError):
    """Les erreurs des Services ('pas suivi', 'heure invalide'...) -> 400 lisible."""
    return JSONResponse({"detail": str(exc)}, status_code=400)


FICHIERS = {"js", "css", "map", "png", "jpg", "jpeg", "webp", "gif", "svg", "ico", "json", "txt", "xml", "woff", "woff2", "webmanifest", "html"}


class SitePages(StaticFiles):
    """Fichiers du site ; une adresse de page (/comptes/@nom, /moniteur...) renvoie la page du site,
    qui affiche la bonne vue. Les adresses de l'API restent des 404 normaux."""

    async def get_response(self, path: str, scope):
        from starlette.exceptions import HTTPException as ErreurStarlette

        try:
            reponse = await super().get_response(path, scope)
            # Fichiers de /assets : leur nom change à chaque version (empreinte) -> gardés un an par le navigateur
            if path.replace("\\", "/").lstrip("/").startswith("assets/") and reponse.status_code == 200:
                reponse.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return reponse
        except ErreurStarlette as e:
            chemin = path.replace("\\", "/").lstrip("/")
            premier = chemin.split("/", 1)[0]
            extension = chemin.rsplit("/", 1)[-1].rsplit(".", 1)[-1].lower() if "." in chemin.rsplit("/", 1)[-1] else ""
            if (
                e.status_code != 404
                or premier in ("api", "dinos-tracking-v1", "insta-tracking-v1", "assets")
                or extension in FICHIERS  # un vrai fichier manquant (pas « @nom.compte »)
            ):
                raise
            reponse = await super().get_response("index.html", scope)
            reponse.headers["Cache-Control"] = "no-cache"
            return reponse


if DIR_FRONTEND.exists():
    app.mount("/", SitePages(directory=DIR_FRONTEND, html=True), name="frontend")
