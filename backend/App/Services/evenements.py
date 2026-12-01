"""Temps réel : le serveur prévient les pages ouvertes quand quelque chose change (WebSocket /api/ws).

On envoie juste un signal (« releve », « notifications », « relecteurs », « proxys », « logs »,
« controle ») ; la page recharge alors ce qui la concerne avec les routes REST habituelles.
Les droits restent donc ceux du REST, et rien de sensible ne passe par le WebSocket.

publier() peut être appelé de n'importe quel thread (relevés, alertes...) : les signaux sont
regroupés et envoyés au plus toutes les 0,5 s.
"""

import asyncio
import json
import threading

from fastapi import WebSocket

# Signaux réservés aux développeurs (le reste va à tout le monde)
RESERVES_DEV = {"relecteurs", "proxys", "logs"}

_verrou = threading.Lock()
_en_attente: set[str] = set()
_connexions: dict[WebSocket, dict] = {}  # ws -> {"developpeur": bool, "id": int}


def publier(*types: str) -> None:
    """Prévenir les pages que ces données ont changé."""
    with _verrou:
        _en_attente.update(types)


def connectes() -> int:
    return len(_connexions)


async def _envoyer_en_attente() -> None:
    while True:
        await asyncio.sleep(0.5)
        with _verrou:
            types = set(_en_attente)
            _en_attente.clear()
        if not types or not _connexions:
            continue
        for ws, qui in list(_connexions.items()):
            a_envoyer = [t for t in types if qui["developpeur"] or t not in RESERVES_DEV]
            if not a_envoyer:
                continue
            try:  # une page lente ne retarde pas les autres plus de 2 s
                await asyncio.wait_for(ws.send_text(json.dumps({"types": a_envoyer})), timeout=2)
            except Exception:
                _connexions.pop(ws, None)


_tache: asyncio.Task | None = None


def demarrer() -> None:
    """À appeler depuis la boucle asyncio du serveur (au démarrage). Relancée si elle s'arrête sur une erreur."""
    global _tache
    _tache = asyncio.get_running_loop().create_task(_envoyer_en_attente())

    def fin(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        if t.exception() is not None:
            from Services import journal

            journal.erreur("temps-reel", "Envoi du temps réel arrêté : relancé", t.exception())
            demarrer()

    _tache.add_done_callback(fin)


CONNEXIONS_MAX_PERSONNE = 20


async def suivre(ws: WebSocket, qui: dict) -> None:
    """Garde la connexion ouverte jusqu'à ce que la page se ferme (20 onglets au plus par personne)."""
    if sum(1 for q in list(_connexions.values()) if q.get("id") == qui.get("id")) >= CONNEXIONS_MAX_PERSONNE:
        await ws.close(code=4429)
        return
    _connexions[ws] = qui
    try:
        await ws.send_text(json.dumps({"types": ["bonjour"]}))
        while True:
            await ws.receive_text()  # la page envoie « ping » de temps en temps
    except Exception:
        pass
    finally:
        _connexions.pop(ws, None)
