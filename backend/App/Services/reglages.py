"""Réglages du site, modifiables depuis l'interface (table reglages).

Une valeur absente de la base prend sa valeur par défaut (DEFAUTS).
"""

import time

from psycopg.types.json import Jsonb

from database import connexion_db

_cache: tuple[float, dict] | None = None

DEFAUTS: dict = {
    # Relevé
    "publications_par_releve": 30,  # publications relues à chaque relevé
    "premier_releve_max": 200,      # publications lues au 1er relevé d'un compte
    "pause_entre_comptes": [4, 10], # secondes (min, max) entre deux comptes
    # Fuseau horaire du site (Contrôle) : tout le site le suit
    "fuseau": "Europe/Paris",
    # Relevé automatique (heures du fuseau du site) et heures calmes (aucun relevé)
    "releve_auto": {"actif": False, "heures": ["08:00", "20:00"]},
    "heures_calmes": {"actif": False, "debut": "01:00", "fin": "07:00"},
    # Collecte en parallèle (page Administration > Collecte)
    "relecteurs_simultanes": 3,    # comptes relecteurs qui travaillent en même temps, au total
    "par_proxy_simultanes": 2,     # ... sur un même proxy
    "sans_proxy_simultanes": 1,    # ... sans proxy (connexion du PC)
    "decalage_depart": 20,         # secondes entre les départs de deux relecteurs
    "rotation_auto": True,         # changer l'IP d'un proxy bloqué (s'il a un lien de rotation)
    "rotation_minutes": 0,         # changer l'IP de chaque proxy à rotation toutes les N minutes (0 = jamais)
    "collecte_pause": False,       # Moniteur : collecte en pause (les relecteurs ne prennent plus de compte)
    # Accès : secondes entre deux vérifications des serveurs Discord de chaque personne connectée (bannissement).
    # 10 min par défaut ; le bot Discord (facultatif) coupe l'accès tout de suite.
    "verif_acces_secondes": 600,
    # ... étalées au hasard sur cette fenêtre (secondes) pour ne pas vérifier tout le monde en même temps
    "verif_acces_etalement": 120,
    "repos_si_bloque": 30,         # minutes de repos pour un relecteur bloqué (sans rotation)
    "essais_max": 2,               # essais par compte avant de le noter en erreur
    "relire_jours": 14,
    "releves_max_jour": 300,       # relevés par jour et par relecteur au plus (comptes + pubs suivies) ; 0 = sans limite            # publications relues pendant N jours après leur sortie (plus vieilles : chiffres figés)
    # Pubs suivies (Contrôle) : relevés de la pub seule à 1 h, 3 h, 24 h, puis relances si elle décolle
    "pubs_suivies": {"places_va": 3, "places_serveur": 20, "age_max_heures": 6, "duree_heures": 48,
                     "seuil_vues": 5000, "seuil_heures": 3, "relance_heures": 3, "relances_max": 4},
    # API REST publique (/dinos-tracking-v1) : limites du site, plafond des limites propres à chaque clé
    "api_limites": {"par_minute": 60, "par_jour": 10000, "ajouts_par_jour": 50, "releves_par_heure": 30},
    # Adresse publique du site (ex. https://tracking.mon-domaine.fr) : utilisée dans la doc de l'API et ses exemples.
    # Vide : la variable TRACKING_URL_PUBLIQUE du .env, sinon l'adresse de la page ouverte.
    "url_publique": "",
}

# Réglages remis à zéro par le bouton « Réinitialiser » de la collecte
COLLECTE = ("pause_entre_comptes", "publications_par_releve", "premier_releve_max", "relecteurs_simultanes",
            "par_proxy_simultanes", "sans_proxy_simultanes", "decalage_depart", "rotation_auto", "rotation_minutes", "relire_jours", "releves_max_jour",
            "repos_si_bloque", "essais_max")


def tout() -> dict:
    """Tous les réglages (gardés 5 secondes en mémoire)."""
    global _cache
    if _cache and _cache[0] > time.monotonic():
        return _cache[1]
    with connexion_db() as db:
        en_base = {r["cle"]: r["valeur"] for r in db.execute("SELECT cle, valeur FROM reglages").fetchall()}
    valeurs = {**DEFAUTS, **{k: v for k, v in en_base.items() if k in DEFAUTS}}
    _cache = (time.monotonic() + 5, valeurs)
    return valeurs


def lire(cle: str):
    return tout()[cle]


def ecrire(changements: dict) -> dict:
    """Enregistre les réglages donnés (clés inconnues refusées)."""
    inconnues = set(changements) - set(DEFAUTS)
    if inconnues:
        raise ValueError(f"Réglage inconnu : {', '.join(sorted(inconnues))}")
    with connexion_db() as db:
        for cle, valeur in changements.items():
            db.execute(
                """INSERT INTO reglages (cle, valeur, maj_le) VALUES (%s, %s, now())
                   ON CONFLICT (cle) DO UPDATE SET valeur = EXCLUDED.valeur, maj_le = now()""",
                [cle, Jsonb(valeur)],
            )
    global _cache
    _cache = None
    from Services import evenements

    evenements.publier("controle", "releve")
    return tout()


def reinitialiser(cles) -> dict:
    """Remet ces réglages à leur valeur par défaut."""
    with connexion_db() as db:
        db.execute("DELETE FROM reglages WHERE cle = ANY(%s)", [list(cles)])
    global _cache
    _cache = None
    return tout()
