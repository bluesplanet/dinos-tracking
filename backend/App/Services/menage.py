"""Ménage de la base, une fois par jour : les tables qui grossissent sans fin sont élaguées.

Durées de conservation (CONSERVATION) :
- relevés « relevé après relevé » (vues/likes des publications, abonnés) : 180 jours
  (le dernier relevé de chaque jour, lui, est gardé pour toujours dans releves_* : les courbes restent) ;
- journal des relevés (Moniteur) : 90 jours ; historique des tournées : 180 jours ;
- relances des pubs qui décollent : 7 jours ; relevés programmés par l'API terminés : 90 jours ;
- appels de l'API REST : 30 jours ; pubs suivies terminées et stories : 180 jours ;
- images qui ne servent plus à aucun compte ni publication.
Les logs du site (30 jours) et les notifications (3 jours) ont déjà leur propre ménage.
"""

import threading
import time

from database import connexion_db

CONSERVATION = [
    ("Relevés des publications (détail)", "DELETE FROM instantanes_publications WHERE releve_le < now() - interval '180 days'"),
    ("Relevés des abonnés (détail)", "DELETE FROM instantanes_comptes WHERE releve_le < now() - interval '180 days'"),
    ("Journal des relevés", "DELETE FROM journal_releves WHERE fin < now() - interval '90 days'"),
    ("Tournées", "DELETE FROM historique_releves WHERE debut < now() - interval '180 days' AND fin IS NOT NULL"),
    ("Relances (pubs qui décollent)", "DELETE FROM relances_releves WHERE cree_le < now() - interval '7 days' AND prochain IS NULL"),
    ("Relevés programmés (API)", "DELETE FROM releves_programmes WHERE etat <> 'programme' AND quand < now() - interval '90 days'"),
    ("Appels de l'API REST", "DELETE FROM api_appels WHERE cree_le < now() - interval '30 days'"),
    ("Pubs suivies terminées", "DELETE FROM pubs_suivies WHERE etat <> 'actif' AND coalesce(fini_le, publie_le) < now() - interval '180 days'"),
    ("Stories", "DELETE FROM stories WHERE publie_le < now() - interval '180 days'"),
    ("Lectures hors tournée", "DELETE FROM lectures_relecteurs WHERE le < now() - interval '7 days'"),
    ("Images inutilisées", """DELETE FROM images i WHERE i.maj_le < now() - interval '1 day'
        AND NOT EXISTS (SELECT 1 FROM comptes_instagram c WHERE c.photo = i.cle)
        AND NOT EXISTS (SELECT 1 FROM publications p WHERE p.miniature = i.cle)"""),
]


def faire() -> dict[str, int]:
    """Fait le ménage maintenant. Renvoie le nombre de lignes effacées par table."""
    resultat = {}
    for nom, sql in CONSERVATION:
        with connexion_db() as db:
            resultat[nom] = db.execute(sql).rowcount
    return resultat


def _boucle() -> None:
    from Services import journal

    time.sleep(600)  # pas pendant le démarrage
    while True:
        try:
            r = {k: v for k, v in faire().items() if v}
            if r:
                journal.noter("info", "menage", "Ménage de la base : " + ", ".join(f"{k} {v}" for k, v in r.items()))
        except Exception as e:  # ne doit jamais s'arrêter
            journal.erreur("menage", "Ménage de la base", e)
        time.sleep(24 * 3600)


def demarrer() -> None:
    threading.Thread(target=_boucle, daemon=True, name="menage").start()
