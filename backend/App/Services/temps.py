"""Dates et heures : tout est stocké en UTC, tout est affiché et filtré dans le fuseau du site.

Le fuseau se choisit dans Contrôle (réglage « fuseau », Europe/Paris par défaut) : heures de relevé,
« aujourd'hui », alertes et affichage le suivent.
"""

import re
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, available_timezones

FUSEAU_DEFAUT = "Europe/Paris"


def nom_fuseau() -> str:
    """Le fuseau du site (nom IANA, ex. Europe/Paris), lu dans les réglages."""
    try:
        from Services import reglages

        nom = reglages.lire("fuseau")
    except Exception:
        return FUSEAU_DEFAUT
    return nom if nom in fuseaux_valides() else FUSEAU_DEFAUT


def fuseau() -> ZoneInfo:
    return ZoneInfo(nom_fuseau())


_valides: set[str] | None = None


def fuseaux_valides() -> set[str]:
    global _valides
    if _valides is None:
        _valides = available_timezones()
    return _valides


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def en_local(dt: datetime | str) -> datetime:
    """Date de la base (datetime ou texte ISO) -> datetime dans le fuseau du site."""
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    return dt.astimezone(fuseau())


def jour_local(dt: datetime | None = None) -> date:
    """Le jour dans le fuseau du site."""
    return (dt or maintenant()).astimezone(fuseau()).date()


def aujourdhui() -> date:
    return maintenant().astimezone(fuseau()).date()


def lire_heure(texte: str) -> time:
    """'18' / '18h' / '18:30' / '18h30' -> time(18, 30)."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:[h:]\s*(\d{2})?)?\s*", texte.lower())
    if not m or int(m.group(1)) > 23:
        raise ValueError(f"Heure invalide : {texte!r} (exemples : 18, 18h, 18:30, 18h30)")
    return time(int(m.group(1)), int(m.group(2) or 0))


def dans_plage(t: time, debut: time, fin: time) -> bool:
    """t est-il dans [debut, fin[ ? Gère les plages qui passent minuit (ex. 22h -> 2h)."""
    if debut <= fin:
        return debut <= t < fin
    return t >= debut or t < fin
