"""Relevés Instagram : une file d'attente partagée par plusieurs comptes relecteurs.

- Une « tournée » (bouton Relever, ou heure de relevé automatique) met les comptes suivis dans
  la file (table file_releves), du plus ancien relevé au plus récent. Relever un seul compte le
  met en tête de file.
- Chaque compte relecteur a son travailleur (thread) : il prend le prochain compte de la file
  (réservé : jamais deux relecteurs sur le même), le relève, fait une pause, recommence.
- Limites réglables (Administration > Collecte) : relecteurs en même temps au total, par proxy,
  sans proxy ; décalage entre les départs.
- Bloqué par Instagram : si le proxy a un lien de rotation, on change d'IP (ses relecteurs
  attendent) ; sinon le relecteur se repose un moment. Session perdue : reconnexion automatique.
- Chaque relevé est noté dans journal_releves (statistiques : comptes par heure, par relecteur).
- Un superviseur (thread) démarre les connexions et les travailleurs, ferme les tournées finies.
"""

import math
import random
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

from instagrapi.exceptions import ChallengeRequired, FeedbackRequired, LoginRequired, PleaseWaitFewMinutes

from database import connexion_db
from Services import activite, collecte, evenements, journal, proxys, pubs_suivies, reglages, relecteurs
from Services.suivi import Contexte, comptes_a_relever
from Services.temps import dans_plage, fuseau, lire_heure, maintenant, nom_fuseau

BLOCAGES = (PleaseWaitFewMinutes, FeedbackRequired)
SESSION_PERDUE = (LoginRequired, ChallengeRequired)
DUREE_PAR_DEFAUT = 8.0  # secondes pour relever un compte, tant qu'on n'a pas de mesure

_verrou = threading.Lock()                 # protège l'état en mémoire ci-dessous
_clients: dict[int, object] = {}           # relecteur -> Client instagrapi connecté
_verrous: dict[int, threading.Lock] = {}   # relecteur -> verrou de son client (une tâche à la fois)
_travailleurs: dict[int, threading.Thread] = {}
_connexions: dict[int, threading.Thread] = {}
_en_service: dict[int, int | None] = {}    # relecteurs en train de travailler -> leur proxy
_dernier_depart = 0.0
_rotations: set[int] = set()


def _verrou_de(rid: int) -> threading.Lock:
    with _verrou:
        return _verrous.setdefault(rid, threading.Lock())


# --- Connexion d'un relecteur ------------------------------------------------------
def _connecter(rid: int) -> object | None:
    """Connecte le relecteur (session gardée, sinon navigateur avec mot de passe, 2FA, code)."""
    from Core.instagram import connexion
    from Core.navigateur import IdentifiantsRefuses

    r = relecteurs.lire(rid)
    mot_de_passe, totp = relecteurs.secrets_de(r)
    relecteurs.noter(rid, etat="connexion", derniere_erreur=None)
    activite.debut(rid, "connexion")
    try:
        cl = connexion(r["username"], mot_de_passe, totp, proxy=proxys.config(r["proxy_id"]),
                       fournir_code=lambda: relecteurs.prendre_code(rid), attente_max=600)
    except IdentifiantsRefuses:
        activite.debut(rid, "erreur", detail="mot de passe refusé")
        relecteurs.noter(rid, etat="refuse", derniere_erreur="Instagram refuse le nom ou le mot de passe")
        journal.noter("erreur", "connexion", f"@{r['username']} : Instagram refuse le nom ou le mot de passe")
        return None
    except TimeoutError:
        relecteurs.noter(rid, etat="erreur", derniere_erreur="Connexion pas terminée à temps (code ou « C'était moi » attendu)")
        journal.noter("erreur", "connexion", f"@{r['username']} : connexion pas terminée à temps (code ou approbation attendus)")
        return None
    except Exception as e:
        texte = f"{type(e).__name__}: {e}"
        if any(m in texte for m in ("challenge_required", "AccountSuspended", "Checkpoint", "checkpoint_required")):
            relecteurs.noter(rid, etat="erreur", derniere_erreur=(
                "Bloqué par Instagram (vérification demandée) : ouvre Instagram sur ce compte, valide la vérification, "
                "puis Reconnecter"))
            journal.noter("erreur", "connexion", f"@{r['username']} : bloqué par Instagram (vérification demandée). "
                          "Le site ne réessaie pas tout seul.")
            return None
        relecteurs.noter(rid, etat="erreur", derniere_erreur=texte[:300])
        journal.erreur("connexion", f"@{r['username']} : connexion impossible", e)
        return None
    with _verrou:
        _clients[rid] = cl
    activite.debut(rid, "attente")
    relecteurs.noter(rid, etat="connecte", connecte_le=maintenant(), derniere_erreur=None, code=None)
    journal.noter("info", "connexion", f"@{r['username']} connecté" + (" (par proxy)" if r["proxy_id"] else ""))
    return cl


def _lancer_connexion(rid: int) -> None:
    with _verrou:
        t = _connexions.get(rid)
        if t and t.is_alive():
            return
        t = threading.Thread(target=_connecter, args=(rid,), daemon=True, name=f"connexion-{rid}")
        _connexions[rid] = t
    t.start()


def oublier_client(rid: int) -> None:
    with _verrou:
        _clients.pop(rid, None)


# --- La file ---------------------------------------------------------------------
def _prendre(rid: int) -> dict | None:
    with connexion_db() as db:
        return db.execute(
            """UPDATE file_releves f SET reserve_par = %s, reserve_le = now(), essais = f.essais + 1
               FROM comptes_instagram c
               WHERE f.compte_id = (SELECT compte_id FROM file_releves WHERE reserve_par IS NULL
                                    ORDER BY priorite DESC, ajoute_le, compte_id
                                    FOR UPDATE SKIP LOCKED LIMIT 1)
                 AND c.id = f.compte_id
               RETURNING f.compte_id, f.tournee_id, f.essais, c.username""",
            [rid],
        ).fetchone()


def _rendre(tache: dict, compter_essai: bool = False) -> None:
    """Remet la tâche dans la file (sans compter l'essai si ce n'est pas la faute du compte)."""
    with connexion_db() as db:
        db.execute(
            "UPDATE file_releves SET reserve_par = NULL, reserve_le = NULL, essais = essais - %s WHERE compte_id = %s",
            [0 if compter_essai else 1, tache["compte_id"]],
        )


def _terminer(tache: dict, rid: int, proxy_id: int | None, debut, ok: bool, erreur: str | None) -> None:
    with connexion_db() as db:
        db.execute("DELETE FROM file_releves WHERE compte_id = %s", [tache["compte_id"]])
        db.execute(
            """INSERT INTO journal_releves (compte_id, relecteur_id, proxy_id, tournee_id, debut, fin, ok, erreur)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [tache["compte_id"], rid, proxy_id, tache["tournee_id"], debut, maintenant(), ok, erreur],
        )
    evenements.publier("releve", "relecteurs")


_quota: dict[int, tuple[float, int]] = {}


def _releves_du_jour(rid: int) -> int:
    """Relevés faits aujourd'hui par ce relecteur (comptes et pubs suivies), relu au plus toutes les 60 s."""
    t, n = _quota.get(rid, (0.0, 0))
    if time.monotonic() - t < 60:
        return n
    with connexion_db() as db:
        tz = nom_fuseau()
        n = db.execute(
            """SELECT (SELECT count(*) FROM journal_releves WHERE relecteur_id = %s
                       AND fin > (date_trunc('day', now() AT TIME ZONE %s) AT TIME ZONE %s))
                   + (SELECT count(*) FROM lectures_relecteurs WHERE relecteur_id = %s
                       AND le > (date_trunc('day', now() AT TIME ZONE %s) AT TIME ZONE %s)) AS n""",
            [rid, tz, tz, rid, tz, tz]).fetchone()["n"]
    _quota[rid] = (time.monotonic(), n)
    return n


def _compter(rid: int) -> None:
    t, n = _quota.get(rid, (time.monotonic(), 0))
    _quota[rid] = (t, n + 1)


def _file_non_vide() -> bool:
    with connexion_db() as db:
        return db.execute("SELECT 1 FROM file_releves WHERE reserve_par IS NULL LIMIT 1").fetchone() is not None


def _entrer_en_service(rid: int, proxy_id: int | None) -> bool:
    """Prend une place de travail si les limites le permettent (total, par proxy, décalage)."""
    global _dernier_depart
    r = reglages.tout()
    with _verrou:
        if rid in _en_service:
            return True
        if len(_en_service) >= r["relecteurs_simultanes"]:
            return False
        meme = sum(1 for p in _en_service.values() if p == proxy_id)
        if meme >= (r["par_proxy_simultanes"] if proxy_id else r["sans_proxy_simultanes"]):
            return False
        if _en_service and time.monotonic() - _dernier_depart < r["decalage_depart"]:
            return False
        _en_service[rid] = proxy_id
        _dernier_depart = time.monotonic()
    evenements.publier("releve", "relecteurs")
    return True


def _sortir_du_service(rid: int) -> None:
    with _verrou:
        parti = _en_service.pop(rid, "absent") != "absent"
    if parti:
        evenements.publier("releve", "relecteurs")


def _bloque(rid: int, proxy_id: int | None, erreur: str) -> bool:
    """Instagram freine ce relecteur. Renvoie True si le relecteur peut continuer après."""
    r = reglages.tout()
    if proxy_id and r["rotation_auto"]:
        with connexion_db() as db:
            a_rotation = db.execute("SELECT lien_rotation IS NOT NULL AS a FROM proxys WHERE id = %s", [proxy_id]).fetchone()
        if a_rotation and a_rotation["a"]:
            with _verrou:
                deja = proxy_id in _rotations
                _rotations.add(proxy_id)
            activite.debut(rid, "rotation", detail="changement d'IP du proxy")
            reussi = True
            if not deja:
                try:
                    journal.noter("avertissement", "proxy", f"Proxy {proxy_id} freiné par Instagram ({erreur}) : changement d'IP")
                    proxys.changer_ip(proxy_id, cause="blocage")
                except Exception as e:
                    journal.erreur("proxy", f"Proxy {proxy_id} : changement d'IP raté", e)
                    reussi = False
                finally:
                    with _verrou:
                        _rotations.discard(proxy_id)
            if reussi:
                return True
            # IP pas changée : on ne repart pas sur une IP freinée, repos comme sans rotation
    activite.debut(rid, "repos", detail=f"freiné ({erreur})", duree_prevue=r["repos_si_bloque"] * 60)
    relecteurs.noter(rid, etat="repos", derniere_erreur=f"Freiné par Instagram ({erreur})",
                     repos_jusqu=maintenant() + timedelta(minutes=r["repos_si_bloque"]))
    journal.noter("avertissement", "releve", f"Relecteur {rid} freiné par Instagram ({erreur}) : repos {r['repos_si_bloque']} min")
    return False


def _travailleur(rid: int) -> None:
    """Boucle d'un relecteur : prend un compte, le relève, pause, recommence."""
    try:
        while True:
            try:
                r = relecteurs.lire(rid)
            except LookupError:
                return
            if not r["actif"] or r["etat"] != "connecte":
                return
            proxy_id = r["proxy_id"]
            if reglages.lire("collecte_pause"):
                activite.debut(rid, "attente", detail="collecte en pause")
                _sortir_du_service(rid)
                time.sleep(5)
                continue
            calme = heures_calmes()
            with _verrou:
                rotation_prevue = proxy_id is not None and proxy_id in _rotations
            rotation = rotation_prevue or proxys.en_rotation(proxy_id)
            maximum = int(reglages.lire("releves_max_jour") or 0)
            if maximum and _releves_du_jour(rid) >= maximum:
                activite.debut(rid, "attente", detail=f"{maximum} relevés faits aujourd'hui (plafond)")
                _sortir_du_service(rid)
                time.sleep(30)
                continue
            if calme or rotation or not (_file_non_vide() or pubs_suivies.dues()):
                activite.debut(rid, "calme" if calme else "rotation" if rotation else "attente",
                               detail="changement d'IP du proxy" if rotation else None)
                _sortir_du_service(rid)
                time.sleep(5)
                continue
            if not _entrer_en_service(rid, proxy_id):
                activite.debut(rid, "attente", detail="attend son tour (limites)")
                time.sleep(3)
                continue
            pub = pubs_suivies.prendre(rid)  # une pub suivie à l'heure passe avant les comptes
            if pub is not None:
                if not _relever_pub(rid, proxy_id, pub):
                    return
                continue
            tache = _prendre(rid)
            if tache is None:
                continue

            with _verrou:
                cl = _clients.get(rid)
            if cl is None:  # session oubliée (reconnexion demandée) : le superviseur reconnecte, pas nous
                _rendre(tache)
                relecteurs.noter(rid, etat="nouveau")
                return
            debut = maintenant()
            reglage = reglages.tout()
            nb = reglage["publications_par_releve"]
            activite.debut(rid, "releve", compte=tache["username"], duree_prevue=DUREE_PAR_DEFAUT)
            with _verrou_de(rid):
                try:
                    collecte.relever_compte(cl, tache["username"], nb)
                    _terminer(tache, rid, proxy_id, debut, True, None)
                    _compter(rid)
                except BLOCAGES as e:
                    _rendre(tache)
                    _sortir_du_service(rid)
                    if not _bloque(rid, proxy_id, type(e).__name__):
                        return
                    continue
                except SESSION_PERDUE as e:
                    _rendre(tache)
                    oublier_client(rid)
                    relecteurs.noter(rid, etat="nouveau")
                    journal.noter("avertissement", "connexion", f"Relecteur {rid} : session perdue ({type(e).__name__}), reconnexion")
                    return  # le superviseur relance la connexion
                except Exception as e:
                    erreur = f"{type(e).__name__}: {e}"[:300]
                    activite.debut(rid, "erreur", compte=tache["username"], detail=type(e).__name__)
                    if tache["essais"] >= reglage["essais_max"]:
                        _terminer(tache, rid, proxy_id, debut, False, erreur)
                        journal.erreur("releve", f"@{tache['username']} : relevé raté après {tache['essais']} essai(s)", e)
                    else:
                        _rendre(tache, compter_essai=True)
            pause = random.uniform(*reglage["pause_entre_comptes"])
            activite.debut(rid, "pause", duree_prevue=pause)
            time.sleep(pause)
    finally:
        _sortir_du_service(rid)


def _relever_pub(rid: int, proxy_id: int | None, pub: dict) -> bool:
    """Relevé d'une pub suivie (1 requête). Mêmes règles qu'un compte : pause ensuite, freinage géré.
    Renvoie False si le relecteur doit s'arrêter (session perdue, bloqué sans rotation)."""
    from instagrapi.exceptions import MediaNotFound

    with _verrou:
        cl = _clients.get(rid)
    if cl is None:  # session oubliée : le superviseur reconnecte (jamais deux connexions en même temps)
        pubs_suivies.rendre(pub)
        relecteurs.noter(rid, etat="nouveau")
        return False
    debut = maintenant()
    activite.debut(rid, "releve", compte=pub["username"], detail="pub suivie", duree_prevue=4)
    ok, erreur = False, None
    with _verrou_de(rid):
        try:
            res = collecte.relever_publication(cl, pub["pk"], pub["compte_id"])
            ok = True
            pubs_suivies.apres_releve(pub, res)
        except BLOCAGES as e:
            pubs_suivies.rendre(pub)
            _sortir_du_service(rid)
            return _bloque(rid, proxy_id, type(e).__name__)
        except SESSION_PERDUE as e:
            pubs_suivies.rendre(pub)
            oublier_client(rid)
            relecteurs.noter(rid, etat="nouveau")
            journal.noter("avertissement", "connexion", f"Relecteur {rid} : session perdue ({type(e).__name__}), reconnexion")
            return False
        except MediaNotFound:
            erreur = "publication introuvable"
            pubs_suivies.apres_releve(pub, None, erreur, introuvable=True)
        except Exception as e:
            erreur = f"{type(e).__name__}: {e}"[:300]
            pubs_suivies.apres_releve(pub, None, erreur)
    with connexion_db() as db:
        db.execute(
            """INSERT INTO journal_releves (compte_id, relecteur_id, proxy_id, tournee_id, debut, fin, ok, erreur)
               VALUES (%s, %s, %s, NULL, %s, %s, %s, %s)""",
            [pub["compte_id"], rid, proxy_id, debut, maintenant(), ok, erreur and f"Pub suivie : {erreur}"],
        )
    _compter(rid)
    evenements.publier("releve", "relecteurs")
    pause = random.uniform(*reglages.lire("pause_entre_comptes"))
    activite.debut(rid, "pause", duree_prevue=pause)
    time.sleep(pause)
    return True


# --- Superviseur ---------------------------------------------------------------------
def _rotations_programmees() -> None:
    """Réglage « changer l'IP toutes les N minutes » : lance les rotations dues (une à la fois par proxy)."""
    minutes = reglages.lire("rotation_minutes")
    if not minutes or minutes <= 0:
        return
    for proxy_id in proxys.rotations_dues(minutes):
        with _verrou:
            if proxy_id in _rotations:
                continue
            _rotations.add(proxy_id)

        def tourner(pid=proxy_id):
            try:
                # Plus de nouveau compte sur ce proxy (voir _travailleur), puis on attend la fin des relevés en cours
                fin = time.monotonic() + 180
                while time.monotonic() < fin:
                    with _verrou:
                        occupe = any(p == pid for p in _en_service.values())
                    if not occupe:
                        break
                    time.sleep(2)
                proxys.changer_ip(pid, cause="programme")
            except Exception as e:
                journal.erreur("proxy", f"Proxy {pid} : rotation programmée ratée", e)
            finally:
                with _verrou:
                    _rotations.discard(pid)

        threading.Thread(target=tourner, daemon=True, name=f"rotation-{proxy_id}").start()


def _superviser_une_fois() -> None:
    try:  # une erreur ici ne doit pas bloquer le reste du tour (repos, réservations, tournées)
        proxys.attribuer_auto()
    except Exception as e:
        journal.erreur("proxy", "Attribution automatique des proxys ratée", e)
    try:
        _rotations_programmees()
    except Exception as e:
        journal.erreur("proxy", "Rotations programmées", e)
    try:
        pubs_suivies.terminer_expirees()
    except Exception as e:
        journal.erreur("pub_suivie", "Fin des suivis", e)
    with connexion_db() as db:
        # Repos terminé -> au travail
        db.execute("UPDATE relecteurs SET etat = 'connecte', repos_jusqu = NULL WHERE etat = 'repos' AND repos_jusqu < now()")
        liste = db.execute("SELECT id, etat, actif FROM relecteurs").fetchall()
        # Tâches réservées par un relecteur qui ne travaille plus -> rendues à la file
        with _verrou:
            vivants = [rid for rid, t in _travailleurs.items() if t.is_alive()]
        pubs_suivies.liberer_orphelines(vivants)
        db.execute("UPDATE file_releves SET reserve_par = NULL, reserve_le = NULL WHERE reserve_par IS NOT NULL AND NOT (reserve_par = ANY(%s))",
                   [vivants])
        # Tournées finies : plus rien dans la file pour elles
        for t in db.execute(
            """SELECT h.id FROM historique_releves h WHERE h.fin IS NULL
               AND NOT EXISTS (SELECT 1 FROM file_releves f WHERE f.tournee_id = h.id)"""
        ).fetchall():
            fini = db.execute(
                """UPDATE historique_releves SET fin = now(),
                       comptes = (SELECT count(*) FROM journal_releves WHERE tournee_id = %s),
                       erreurs = (SELECT count(*) FROM journal_releves WHERE tournee_id = %s AND NOT ok)
                   WHERE id = %s RETURNING lance_par, comptes, erreurs, extract(epoch FROM fin - debut)::int AS secondes""",
                [t["id"], t["id"], t["id"]],
            ).fetchone()
            journal.noter("avertissement" if fini["erreurs"] else "info", "tournee",
                          f"Tournée terminée ({fini['lance_par']}) : {fini['comptes']} compte(s), {fini['erreurs']} erreur(s), "
                          f"{fini['secondes'] // 60} min {fini['secondes'] % 60} s")
            evenements.publier("releve", "controle")
    for r in liste:
        if not r["actif"]:
            continue
        if r["etat"] == "nouveau":
            _lancer_connexion(r["id"])
        elif r["etat"] == "connecte":
            with _verrou:
                t = _travailleurs.get(r["id"])
                if t and t.is_alive():
                    continue
                t = threading.Thread(target=_travailleur, args=(r["id"],), daemon=True, name=f"releve-{r['id']}")
                _travailleurs[r["id"]] = t
            t.start()


def _superviseur() -> None:
    while True:
        try:
            _superviser_une_fois()
        except Exception as e:  # ne doit jamais s'arrêter
            journal.erreur("serveur", "Superviseur des relevés", e)
        time.sleep(5)


# --- Lancer une tournée / un compte ---------------------------------------------------
def lancer(username: str | None, ctx: Contexte | None, lance_par: str, lance_par_id: int | None,
           automatique: bool = False, compte_ids: list[int] | None = None, priorite: int | None = None) -> bool:
    """Met des comptes dans la file : un seul (en tête), une liste d'ids, ou tous ceux visibles par ctx."""
    usernames = [username] if username else comptes_a_relever(ctx)
    with connexion_db() as db:
        if compte_ids is not None:
            ids = db.execute(
                """SELECT c.id FROM comptes_instagram c WHERE c.id = ANY(%s) AND NOT c.demo
                   AND EXISTS (SELECT 1 FROM suivis s JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif
                               WHERE s.compte_id = c.id AND s.actif)
                   ORDER BY c.dernier_releve NULLS FIRST, c.id""",
                [compte_ids],
            ).fetchall()
            if not ids:
                return False
        else:
            ids = db.execute(
                """SELECT c.id FROM comptes_instagram c WHERE c.username = ANY(%s) AND NOT c.demo
                   ORDER BY c.dernier_releve NULLS FIRST, c.id""",
                [usernames],
            ).fetchall()
        tournee = db.execute(
            """INSERT INTO historique_releves (debut, lance_par, lance_par_id, automatique, total)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            [maintenant(), lance_par, lance_par_id, automatique, len(ids)],
        ).fetchone()["id"]
        journal.noter("info", "tournee", f"Tournée lancée ({lance_par}) : {len(ids)} compte(s)")
        evenements.publier("releve", "controle")
        base = maintenant()
        for i, row in enumerate(ids):
            db.execute(
                """INSERT INTO file_releves (compte_id, tournee_id, priorite, ajoute_le) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (compte_id) DO UPDATE SET
                       tournee_id = coalesce(file_releves.tournee_id, EXCLUDED.tournee_id),
                       priorite = GREATEST(file_releves.priorite, EXCLUDED.priorite)""",
                [row["id"], tournee, priorite if priorite is not None else (10 if username else 0), base + timedelta(milliseconds=i)],
            )
    return True


def mettre_en_pause(pause: bool, par: str) -> dict:
    """Moniteur : les relecteurs finissent leur compte puis attendent la reprise."""
    reglages.ecrire({"collecte_pause": bool(pause)})
    journal.noter("info", "tournee", f"Collecte {'mise en pause' if pause else 'reprise'} ({par})")
    evenements.publier("releve", "controle", "activite")
    return etat()


def annuler(par: str) -> dict:
    """Moniteur : vide la file (les comptes en cours de relevé finissent). Les tournées se terminent toutes seules."""
    with connexion_db() as db:
        n = db.execute("DELETE FROM file_releves WHERE reserve_par IS NULL").rowcount
    journal.noter("avertissement", "tournee", f"Collecte annulée ({par}) : {n} compte(s) retiré(s) de la file")
    evenements.publier("releve", "controle")
    return etat()


_etat_garde: tuple[float, dict] | None = None


def etat_recent() -> dict:
    """L'état des relevés gardé 2 s : pendant une tournée, chaque page ouverte le relit après chaque compte."""
    global _etat_garde
    if _etat_garde and _etat_garde[0] > time.monotonic():
        return _etat_garde[1]
    e = etat()
    _etat_garde = (time.monotonic() + 2, e)
    return e


def etat() -> dict:
    """L'état des relevés (bouton Relever, page Contrôle)."""
    faits = 0
    erreurs = []
    with connexion_db() as db:
        t = db.execute("SELECT * FROM historique_releves ORDER BY debut DESC LIMIT 1").fetchone()
        restants = db.execute("SELECT count(*) AS n FROM file_releves").fetchone()["n"]
        if t:
            erreurs = db.execute(
                """SELECT c.username, j.erreur FROM journal_releves j JOIN comptes_instagram c ON c.id = j.compte_id
                   WHERE j.tournee_id = %s AND NOT j.ok ORDER BY j.fin""",
                [t["id"]],
            ).fetchall()
            faits = db.execute("SELECT count(*) AS n FROM journal_releves WHERE tournee_id = %s", [t["id"]]).fetchone()["n"]
        prets = db.execute("SELECT count(*) AS n FROM relecteurs WHERE actif AND etat = 'connecte'").fetchone()["n"]
    with _verrou:
        en_service = len(_en_service)
    fin_estimee = None
    if restants and not reglages.lire("collecte_pause"):
        try:
            par_heure = estimation()["par_heure"]
            if par_heure:
                fin_estimee = maintenant() + timedelta(hours=restants / par_heure)
        except Exception:
            pass
    return {
        "fin_estimee": fin_estimee,
        "heures_calmes": heures_calmes(),
        "pause": bool(reglages.lire("collecte_pause")),
        "en_cours": restants > 0,
        "debut": t["debut"] if t else None,
        "fin": t["fin"] if t else None,
        "lance_par": t["lance_par"] if t else None,
        "lance_par_id": t["lance_par_id"] if t else None,
        "automatique": t["automatique"] if t else False,
        "total": t["total"] if t else 0,
        "faits": faits,
        "restants": restants,
        "en_service": en_service,
        "relecteurs_prets": prets,
        "resultats": [{"username": e["username"], "erreur": e["erreur"]} for e in erreurs],
        "erreur": None if prets or not restants else "Aucun compte relecteur connecté : ajoute-en un dans Administration",
    }


# --- Client libre (ajout d'un compte suivi, test) ------------------------------------
def _noter_lecture(rid: int) -> None:
    """Une lecture hors tournée : notée en base pour que le plafond du jour la compte toujours."""
    try:
        with connexion_db() as db:
            db.execute("INSERT INTO lectures_relecteurs (relecteur_id) VALUES (%s)", [rid])
    except Exception as e:  # ne fait jamais échouer la lecture elle-même
        journal.erreur("releve", "Lecture hors tournée non notée", e)


@contextmanager
def client_libre(attente: float = 15):
    """Prête le client d'un relecteur connecté et libre (attend au plus `attente` secondes)."""
    fin = time.monotonic() + attente
    while True:
        with _verrou:
            candidats = list(_clients.items())
            en_rotation = set(_rotations)
        # Seulement les relecteurs vraiment disponibles : ni au repos (freinés), ni sur un proxy qui change d'IP,
        # ni à leur plafond du jour (ces lectures comptent dans le plafond)
        if candidats:
            with connexion_db() as db:
                etats = {r["id"]: r for r in db.execute(
                    "SELECT id, etat, actif, proxy_id FROM relecteurs WHERE id = ANY(%s)", [[c[0] for c in candidats]]).fetchall()}
            plafond = int(reglages.lire("releves_max_jour") or 0)
            candidats = [
                (rid, cl) for rid, cl in candidats
                if (e := etats.get(rid)) and e["actif"] and e["etat"] == "connecte" and e["proxy_id"] not in en_rotation
                and not (plafond and _releves_du_jour(rid) >= plafond)
            ]
        random.shuffle(candidats)
        for rid, cl in candidats:
            v = _verrou_de(rid)
            if v.acquire(blocking=False):
                try:
                    try:
                        try:
                            yield cl
                        finally:  # réussie ou ratée : une lecture Instagram a été faite
                            _compter(rid)
                            _noter_lecture(rid)
                    except SESSION_PERDUE:
                        oublier_client(rid)
                        relecteurs.noter(rid, etat="nouveau")
                        raise
                    return
                finally:
                    v.release()
        if time.monotonic() > fin:
            raise RuntimeError("Aucun compte relecteur connecté et libre pour le moment")
        time.sleep(1)


def tester_sessions() -> dict:
    """Vérifie que chaque relecteur connecté et libre répond (1 petite requête chacun)."""
    with _verrou:
        candidats = list(_clients.items())
    resultats = []
    for rid, cl in candidats:
        v = _verrou_de(rid)
        if not v.acquire(blocking=False):
            resultats.append({"id": rid, "ok": True, "message": "en train de relever"})
            continue
        try:
            moi = cl.account_info()
            resultats.append({"id": rid, "ok": True, "message": f"@{moi.username} répond"})
        except SESSION_PERDUE as e:
            oublier_client(rid)
            relecteurs.noter(rid, etat="nouveau")
            resultats.append({"id": rid, "ok": False, "message": f"session perdue ({type(e).__name__}), reconnexion"})
        except Exception as e:
            resultats.append({"id": rid, "ok": False, "message": f"{type(e).__name__}"})
        finally:
            v.release()
    ok = all(r["ok"] for r in resultats) and bool(resultats)
    message = (f"{sum(r['ok'] for r in resultats)}/{len(resultats)} compte(s) relecteur(s) répondent"
               if resultats else "Aucun compte relecteur connecté")
    return {"ok": ok, "message": message, "details": resultats}


def reconnecter(rid: int) -> None:
    oublier_client(rid)
    _lancer_connexion(rid)


def relecteurs_en_service() -> dict[int, int | None]:
    with _verrou:
        return dict(_en_service)


# --- Heures calmes, estimation, planning -------------------------------------------------
def heures_calmes(quand=None) -> bool:
    """Vrai pendant les heures calmes (aucun relevé), si elles sont activées."""
    c = reglages.lire("heures_calmes")
    if not c.get("actif"):
        return False
    ici = (quand or maintenant()).astimezone(fuseau())
    return dans_plage(ici.time(), lire_heure(c["debut"]), lire_heure(c["fin"]))


def estimation(stats: dict | None = None) -> dict:
    """Combien de comptes par heure avec la configuration actuelle (même calcul que la page Collecte)."""
    stats = stats or statistiques()
    r = reglages.tout()
    groupes: dict = {}
    for x in stats["relecteurs"]:
        if x["utilisable"]:
            groupes[x["proxy_id"]] = groupes.get(x["proxy_id"], 0) + 1
    possibles = sum(min(n, r["sans_proxy_simultanes"] if pid is None else r["par_proxy_simultanes"]) for pid, n in groupes.items())
    simultanes = min(possibles, r["relecteurs_simultanes"])
    cycle = stats["duree_moyenne"] + sum(r["pause_entre_comptes"]) / 2
    par_heure = simultanes * 3600 / cycle if simultanes else 0
    return {"par_heure": par_heure, "simultanes": simultanes, "nb_comptes": stats["nb_comptes"],
            "minutes_tournee": stats["nb_comptes"] / par_heure * 60 if par_heure else None}


def planning() -> dict:
    """Chaque heure de relevé avec sa fin estimée, et les conflits (trop proche, heures calmes)."""
    est = estimation()
    auto = reglages.lire("releve_auto")
    calmes = reglages.lire("heures_calmes")
    heures = sorted(auto.get("heures", []))
    duree = est["minutes_tournee"]
    lignes = []
    for i, h in enumerate(heures):
        depart = lire_heure(h)
        minutes = depart.hour * 60 + depart.minute
        # Arrondi à la minute supérieure (au moins 1 min) : une tournée courte ne finit pas « à l'heure du départ »
        fin = None if duree is None else (minutes + max(1, math.ceil(duree))) % 1440
        ligne = {"heure": h, "fin": None if fin is None else f"{fin // 60:02d}:{fin % 60:02d}", "probleme": None,
                 "minutes": None if duree is None else max(1, math.ceil(duree))}
        if calmes.get("actif") and dans_plage(depart, lire_heure(calmes["debut"]), lire_heure(calmes["fin"])):
            ligne["probleme"] = f"dans les heures calmes ({calmes['debut']}-{calmes['fin']}) : rien ne sera relevé"
        elif duree is not None and len(heures) > 1:
            suivante = lire_heure(heures[(i + 1) % len(heures)])
            ecart = (suivante.hour * 60 + suivante.minute - minutes) % 1440 or 1440
            if duree > ecart:
                ligne["probleme"] = f"trop long : la tournée ne sera pas finie à {heures[(i + 1) % len(heures)]}"
        lignes.append(ligne)
    return {"heures": lignes, "estimation": est, "actif": auto.get("actif", False), "heures_calmes": calmes}


# --- Statistiques -----------------------------------------------------------------------
def statistiques() -> dict:
    """Mesures réelles (journal) et de quoi estimer le débit avec une configuration."""
    with connexion_db() as db:
        duree = db.execute(
            """SELECT avg(extract(epoch FROM fin - debut)) AS d FROM
               (SELECT fin, debut FROM journal_releves WHERE ok AND tournee_id IS NOT NULL ORDER BY fin DESC LIMIT 200) x"""
        ).fetchone()["d"]
        heure = db.execute(
            "SELECT count(*) FILTER (WHERE ok) AS ok, count(*) FILTER (WHERE NOT ok) AS ko FROM journal_releves WHERE fin > now() - interval '1 hour'"
        ).fetchone()
        jour = db.execute(
            "SELECT count(*) FILTER (WHERE ok) AS ok, count(*) FILTER (WHERE NOT ok) AS ko FROM journal_releves WHERE fin > now() - interval '24 hours'"
        ).fetchone()
        par_heure = db.execute(
            """SELECT date_trunc('hour', fin) AS heure, count(*) FILTER (WHERE ok) AS ok, count(*) FILTER (WHERE NOT ok) AS ko
               FROM journal_releves WHERE fin > now() - interval '24 hours' GROUP BY 1 ORDER BY 1"""
        ).fetchall()
        rel = db.execute("SELECT id, proxy_id, actif, etat FROM relecteurs").fetchall()
    nb_comptes = len(comptes_a_relever(None))
    return {
        "duree_moyenne": float(duree) if duree else DUREE_PAR_DEFAUT,
        "duree_mesuree": duree is not None,
        "derniere_heure": heure,
        "dernieres_24h": jour,
        "par_heure": [{"heure": p["heure"].astimezone(fuseau()).strftime("%H:00"), "ok": p["ok"], "ko": p["ko"]} for p in par_heure],
        "relecteurs": [{"id": r["id"], "proxy_id": r["proxy_id"],
                        "utilisable": r["actif"] and r["etat"] in ("connecte", "nouveau", "connexion", "repos")} for r in rel],
        "nb_comptes": nb_comptes,
        "en_service": len(relecteurs_en_service()),
    }


# --- Relevé automatique + démarrage ----------------------------------------------------------
def _minutes_depuis(derniere: datetime | None, ici: datetime) -> list[datetime]:
    """Chaque minute écoulée depuis le passage précédent (au plus 15) : un tour lent ne saute plus de minute."""
    from datetime import timezone

    ici = ici.replace(second=0, microsecond=0)
    if derniere is None:
        return [ici]
    # Calcul en UTC (puis remis à l'heure locale) : au changement d'heure, aucune minute sautée ni comptée deux fois
    tz = ici.tzinfo
    fin = ici.astimezone(timezone.utc)
    m = max(derniere.astimezone(timezone.utc) + timedelta(minutes=1), fin - timedelta(minutes=14))
    minutes = []
    while m <= fin:
        minutes.append(m.astimezone(tz))
        m += timedelta(minutes=1)
    return minutes


def _heures_de(m: datetime) -> list[str]:
    """L'heure affichée de cette minute, plus celles sautées juste avant au passage à l'heure d'été
    (02:00 -> 03:00 : une tournée prévue à 02:30 part à 03:00 au lieu d'être perdue)."""
    from datetime import timezone

    avant = (m.astimezone(timezone.utc) - timedelta(minutes=1)).astimezone(m.tzinfo)
    heures = [m.strftime("%H:%M")]
    saut = int((m.replace(tzinfo=None) - avant.replace(tzinfo=None)).total_seconds() // 60)
    for k in range(1, saut):
        heures.append((avant.replace(tzinfo=None) + timedelta(minutes=k)).strftime("%H:%M"))
    return heures


def _planificateur():
    deja_fait: set[str] = set()  # "AAAA-MM-JJ HH:MM" déjà lancés
    derniere: datetime | None = None  # dernière minute vérifiée
    while True:
        time.sleep(20)
        try:
            ici = maintenant().astimezone(fuseau())
            minutes = _minutes_depuis(derniere, ici)
            if minutes:
                derniere = minutes[-1]
            if len(deja_fait) > 5000:  # les clés des jours passés ne servent plus
                deja_fait = {c for c in deja_fait if ici.strftime("%Y-%m-%d") in c}
            # Fin d'un créneau d'alerte : on relève tout de suite les comptes visés
            from Services import alertes

            for m in minutes:
                for alerte_id, ids in alertes.comptes_vises_creneau(m).items():
                    cle = f"creneau-{alerte_id}-{m:%Y-%m-%d %H:%M}"
                    if ids and cle not in deja_fait:
                        deja_fait.add(cle)
                        lancer(None, None, "Fin de créneau (alerte)", None, automatique=True, compte_ids=ids, priorite=5)
            # Relevés programmés par l'API REST (Dinos Tracking V1)
            from Services import api_publique

            for p in api_publique.programmes_dus():
                try:
                    lancer(None, None, "API (programmé)", None, automatique=True, compte_ids=p["compte_ids"], priorite=6)
                except Exception as e:  # pas perdu : repris au tour suivant
                    api_publique.remettre_programme(p["id"])
                    journal.erreur("api-v1", f"Relevé programmé {p['id']} : lancement raté, repris plus tard", e)
            # Pubs qui décollent : relevés relancés (passent avant la tournée normale)
            relancer = alertes.relances_dues()
            if relancer:
                lancer(None, None, "Pub qui décolle (relance)", None, automatique=True, compte_ids=relancer, priorite=8)
            auto = reglages.lire("releve_auto")
            if not auto.get("actif"):
                continue
            for m in minutes:
                cle = m.strftime("%Y-%m-%d %H:%M")
                if any(h in auto.get("heures", []) for h in _heures_de(m)) and cle not in deja_fait:
                    deja_fait.add(cle)
                    lancer(None, None, "Relevé automatique", None, automatique=True)
        except Exception as e:  # le planificateur ne doit jamais s'arrêter
            journal.erreur("serveur", "Planificateur des relevés", e)


def demarrer_planificateur():
    try:
        relecteurs.importer_compte_env()
        with connexion_db() as db:
            # Au démarrage personne ne travaille : réservations et connexions interrompues remises à zéro
            db.execute("UPDATE file_releves SET reserve_par = NULL, reserve_le = NULL")
            db.execute("UPDATE relecteurs SET etat = 'nouveau' WHERE etat IN ('connexion', 'code_demande', 'connecte')")
            db.execute("UPDATE proxys SET etat = 'ok' WHERE etat IN ('rotation', 'test')")
    except Exception as e:
        journal.erreur("serveur", "Démarrage des relevés", e)
    threading.Thread(target=_planificateur, daemon=True, name="releve-auto").start()
    threading.Thread(target=_superviseur, daemon=True, name="releve-superviseur").start()
