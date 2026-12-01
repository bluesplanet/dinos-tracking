"""Ce que fait chaque relecteur, instant par instant (pour le Moniteur), gardé en mémoire 15 minutes.

États : releve (avec le compte), pause (avec sa fin prévue), rotation (changement d'IP du proxy),
repos (freiné par Instagram), connexion, erreur, attente (rien à faire), calme (heures calmes).
Les changements d'IP des proxys sont notés avec l'ancienne et la nouvelle adresse.
Après un redémarrage du site, l'historique repart de zéro (ce n'est que du direct).
"""

import threading
import time
from collections import deque

from Services import evenements

GARDE = 15 * 60  # secondes d'historique

_verrou = threading.Lock()
_actuel: dict[int, dict] = {}
_segments: dict[int, deque] = {}
_rotations: deque = deque(maxlen=200)
_rotations_en_cours: dict[int, dict] = {}


def _purger(rid: int, maintenant: float) -> None:
    d = _segments.get(rid)
    while d and d[0]["fin"] < maintenant - GARDE:
        d.popleft()


def debut(rid: int, etat: str, compte: str | None = None, detail: str | None = None, duree_prevue: float | None = None) -> None:
    """Le relecteur passe dans un nouvel état (l'état précédent se termine maintenant)."""
    maintenant = time.time()
    with _verrou:
        a = _actuel.get(rid)
        if (a and a["etat"] == etat and a["compte"] == compte and a["detail"] == detail
                and etat in ("attente", "calme", "repos")):
            return  # même état qui continue : rien à noter
        if a:
            a["fin"] = maintenant
            if maintenant - a["debut"] > 0.3 or a["etat"] == "erreur":
                _segments.setdefault(rid, deque()).append(a)
            _purger(rid, maintenant)
        _actuel[rid] = {"etat": etat, "compte": compte, "detail": detail, "debut": maintenant,
                        "fin_prevue": maintenant + duree_prevue if duree_prevue else None}
    evenements.publier("activite")


def oublier(rid: int) -> None:
    with _verrou:
        _actuel.pop(rid, None)
        _segments.pop(rid, None)
    evenements.publier("activite")


def rotation_debut(proxy_id: int, ancienne_ip: str | None) -> None:
    with _verrou:
        _rotations_en_cours[proxy_id] = {"proxy_id": proxy_id, "debut": time.time(), "de": ancienne_ip, "a": None}
    evenements.publier("activite")


def rotation_fin(proxy_id: int, nouvelle_ip: str | None, ok: bool = True) -> None:
    with _verrou:
        r = _rotations_en_cours.pop(proxy_id, None) or {"proxy_id": proxy_id, "debut": time.time(), "de": None}
        r.update(fin=time.time(), a=nouvelle_ip, ok=ok)
        _rotations.append(r)
    evenements.publier("activite")


def instantane() -> dict:
    """Tout ce qu'il faut au Moniteur : état actuel et segments de chaque relecteur, rotations des proxys."""
    maintenant = time.time()
    with _verrou:
        for rid in list(_segments):
            _purger(rid, maintenant)
        relecteurs = {
            rid: {"actuel": dict(a), "segments": [dict(s) for s in _segments.get(rid, [])]}
            for rid, a in _actuel.items()
        }
        rotations = [dict(r) for r in _rotations if r.get("fin", maintenant) > maintenant - GARDE]
        rotations += [dict(r, fin=None) for r in _rotations_en_cours.values()]
    return {"maintenant": maintenant, "relecteurs": relecteurs, "rotations": rotations}
