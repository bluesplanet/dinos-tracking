"""Import d'une liste de comptes Instagram (fichier .txt) : ajoutés un par un, en arrière-plan.

- Chaque compte est vérifié sur Instagram (existe, photo, privé) avec un compte relecteur libre,
  avec une petite pause entre deux comptes pour ménager les relecteurs.
- À la fin, les comptes ajoutés partent dans la file de relevé (si demandé).
- L'avancement est suivi en direct (signal « import ») et noté dans les logs.
"""

import random
import re
import secrets
import threading
import time

from instagrapi.exceptions import ClientBadRequestError, ClientNotFoundError, UserNotFound

from database import connexion_db
from Services import evenements, journal, suivi

MAX_COMPTES = 300
PAUSE = (2.0, 4.0)
_imports: dict[str, dict] = {}
_verrou = threading.Lock()


def lire_liste(texte: str) -> list[str]:
    """Une ligne = un compte. Accepte « nom », « @nom », un lien instagram.com/nom, des virgules ou espaces.
    Ignore les lignes vides et celles qui commencent par #."""
    noms: list[str] = []
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        for morceau in re.split(r"[,;\s]+", ligne):
            m = re.search(r"instagram\.com/([A-Za-z0-9._]+)", morceau)
            nom = (m.group(1) if m else morceau).strip().lstrip("@").strip("/").lower()
            if re.fullmatch(r"[a-z0-9._]{1,30}", nom) and nom not in noms and nom not in ("p", "reel", "stories"):
                noms.append(nom)
    return noms


def etat(import_id: str) -> dict | None:
    with _verrou:
        e = _imports.get(import_id)
        return dict(e) if e else None


def dernier(par_id: int) -> dict | None:
    """Le dernier import lancé par cette personne (en cours ou fini depuis moins d'une heure)."""
    _oublier_vieux()
    with _verrou:
        siens = [e for e in _imports.values() if e.get("par_id") == par_id]
        return dict(max(siens, key=lambda e: e["lance_le"])) if siens else None


def mettre_en_pause(import_id: str, pause: bool) -> dict | None:
    with _verrou:
        e = _imports.get(import_id)
        if e is None or e["fini"]:
            return dict(e) if e else None
        e["pause"] = pause
    evenements.publier("import")
    return etat(import_id)


def _maj(import_id: str, **champs) -> None:
    with _verrou:
        _imports[import_id].update(champs)
    evenements.publier("import")


def _oublier_vieux() -> None:
    with _verrou:
        for k in [k for k, e in _imports.items() if e.get("fini_le") and e["fini_le"] < time.monotonic() - 3600]:
            del _imports[k]


def lancer(usernames: list[str], serveur_id: int, proprietaire_id: int, lance_par: str, relever: bool, client_libre, lancer_releve,
           par_id: int | None = None) -> str:
    if not usernames:
        raise ValueError("Aucun nom de compte trouvé dans la liste")
    if len(usernames) > MAX_COMPTES:
        raise ValueError(f"Trop de comptes d'un coup : {MAX_COMPTES} au plus")
    _oublier_vieux()
    import_id = secrets.token_hex(6)
    with _verrou:
        # Un seul import à la fois par personne : les comptes relecteurs sont partagés par tout le site
        if par_id is not None and any(i.get("par_id") == par_id and not i["fini"] for i in _imports.values()):
            raise ValueError("Tu as déjà un import en cours : attends qu'il se termine")
        _imports[import_id] = {"id": import_id, "total": len(usernames), "faits": 0, "en_cours": None, "ajoutes": [],
                               "deja": [], "prives": [], "erreurs": [], "fini": False,
                               "noms": list(usernames), "pause": False, "lance_le": time.time(), "lance_par": lance_par, "par_id": par_id}
    journal.noter("info", "import", f"Import lancé par {lance_par} : {len(usernames)} compte(s)")
    threading.Thread(target=_travail, args=(import_id, usernames, serveur_id, proprietaire_id, lance_par, relever,
                                            client_libre, lancer_releve), daemon=True, name=f"import-{import_id}").start()
    return import_id


def _travail(import_id, usernames, serveur_id, proprietaire_id, lance_par, relever, client_libre, lancer_releve):
    try:
        _travail_comptes(import_id, usernames, serveur_id, proprietaire_id, lance_par, relever, client_libre, lancer_releve)
    except Exception as ex:
        journal.erreur("import", "Import arrêté par une erreur", ex)
    finally:
        if not (etat(import_id) or {}).get("fini"):
            _maj(import_id, fini=True, en_cours=None, fini_le=time.monotonic())


def _travail_comptes(import_id, usernames, serveur_id, proprietaire_id, lance_par, relever, client_libre, lancer_releve):
    from Services import reglages

    with connexion_db() as db:
        deja_suivis = {r["username"] for r in db.execute(
            """SELECT c.username FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
               WHERE s.serveur_id = %s AND s.actif""", [serveur_id]).fetchall()}
    ajoutes_ids: list[int] = []
    for i, nom in enumerate(usernames):
        while (etat(import_id) or {}).get("pause") or reglages.lire("collecte_pause"):
            time.sleep(1)  # en pause (cet import, ou toute la collecte depuis le Moniteur) : on attend la reprise
        from Api import serveurs

        if not serveurs.proprietaire_valide(serveur_id, proprietaire_id):
            journal.noter("avertissement", "import", f"Import arrêté : la personne n'a plus accès au serveur {serveur_id}")
            relever = False
            break
        _maj(import_id, en_cours=nom)
        e = etat(import_id)
        if nom in deja_suivis:
            _maj(import_id, deja=e["deja"] + [nom], faits=e["faits"] + 1)
            continue
        try:
            with client_libre(attente=120) as cl:
                s = suivi.ajouter_suivi(cl, nom, serveur_id, proprietaire_id)
            ajoutes_ids.append(s["compte_id"])
            _maj(import_id, ajoutes=e["ajoutes"] + [s["username"]], faits=e["faits"] + 1)
        except suivi.ComptePrive:
            _maj(import_id, prives=e["prives"] + [nom], faits=e["faits"] + 1)
        except (UserNotFound, ClientNotFoundError, ClientBadRequestError):
            _maj(import_id, erreurs=e["erreurs"] + [{"username": nom, "erreur": "n'existe pas sur Instagram"}], faits=e["faits"] + 1)
        except Exception as ex:
            _maj(import_id, erreurs=e["erreurs"] + [{"username": nom, "erreur": str(ex)[:120] or type(ex).__name__}], faits=e["faits"] + 1)
        if i < len(usernames) - 1:
            time.sleep(random.uniform(*PAUSE))
    e = etat(import_id)
    if relever and ajoutes_ids:
        try:
            lancer_releve(None, None, f"Import ({lance_par})", None, compte_ids=ajoutes_ids, priorite=3)
        except Exception as ex:
            journal.erreur("import", "Relevé après import", ex)

    _maj(import_id, fini=True, en_cours=None, fini_le=time.monotonic())
    journal.noter("avertissement" if e["erreurs"] else "info", "import",
                  f"Import terminé : {len(e['ajoutes'])} ajouté(s), {len(e['deja'])} déjà suivi(s), "
                  f"{len(e['prives'])} privé(s), {len(e['erreurs'])} erreur(s)",
                  "\n".join(f"@{x['username']} : {x['erreur']}" for x in e["erreurs"]) or None)
    evenements.publier("releve", "controle")
