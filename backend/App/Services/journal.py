"""Journal du site (Administration > Logs) : erreurs, avertissements et événements importants.

noter("erreur", "releve", "@compte : relevé raté", details="...")
Niveaux : info, avertissement, erreur. Sources : releve, tournee, connexion, proxy, alerte, serveur, api, import,
discord, api-v1 (erreurs de l'API REST), cles-api (clés créées, coupées, supprimées), menage.
Gardé 30 jours. Jamais de mot de passe, de code ni de clé dans un message.
"""

import threading
import time
import traceback

from database import connexion_db
from Services import evenements

NIVEAUX = ("info", "avertissement", "erreur")
_dernier_menage = 0.0
_verrou = threading.Lock()


def noter(niveau: str, source: str, message: str, details: str | None = None) -> None:
    """Ajoute une ligne au journal. Ne lève jamais d'erreur (le journal ne doit rien casser)."""
    global _dernier_menage
    try:
        with connexion_db() as db:
            db.execute(
                "INSERT INTO journal (niveau, source, message, details) VALUES (%s, %s, %s, %s)",
                [niveau if niveau in NIVEAUX else "info", source[:30], message[:500], (details or None) and details[:4000]],
            )
            evenements.publier("logs")
            with _verrou:
                if time.monotonic() - _dernier_menage > 3600:
                    _dernier_menage = time.monotonic()
                    db.execute("DELETE FROM journal WHERE cree_le < now() - interval '30 days'")
    except Exception as e:
        print(f"Journal indisponible : {type(e).__name__}: {e} | {niveau} {source} {message}")


def erreur(source: str, message: str, exc: BaseException | None = None) -> None:
    """Note une erreur, avec la trace Python si on a l'exception."""
    details = "".join(traceback.format_exception(exc)) if exc is not None else None
    noter("erreur", source, message if exc is None else f"{message} : {type(exc).__name__}: {exc}", details)


def lire(niveau: str | None, source: str | None, recherche: str | None, limite: int = 500) -> dict:
    conditions, params = ["TRUE"], []
    if niveau:
        conditions.append("niveau = %s")
        params.append(niveau)
    if source:
        conditions.append("source = %s")
        params.append(source)
    if recherche:
        conditions.append("(message ILIKE %s OR details ILIKE %s)")
        params += [f"%{recherche}%", f"%{recherche}%"]
    with connexion_db() as db:
        lignes = db.execute(
            f"SELECT * FROM journal WHERE {' AND '.join(conditions)} ORDER BY id DESC LIMIT %s", params + [limite]
        ).fetchall()
        compteurs = db.execute(
            """SELECT niveau, source, count(*) AS n FROM journal WHERE cree_le > now() - interval '24 hours'
               GROUP BY niveau, source"""
        ).fetchall()
    return {"lignes": lignes, "compteurs_24h": compteurs}


def vider() -> int:
    with connexion_db() as db:
        return db.execute("DELETE FROM journal").rowcount
