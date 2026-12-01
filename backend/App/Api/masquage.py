"""Isolation des pages partagées (Moniteur, Contrôle) pour les admins qui ne sont pas développeurs.

Les relevés passent par une seule file et des relecteurs communs à tous les serveurs. Un admin voit donc
l'activité, mais seulement les NOMS des comptes de ses serveurs : les autres deviennent « autre serveur ».
Les relecteurs deviennent « Relecteur 1, 2... » ; proxys, adresses IP et pays sont réservés aux développeurs.
Les tournées lancées par d'autres personnes ne montrent pas leur nom.
"""

from Api import serveurs
from database import connexion_db
from Services.suivi import filtre_suivis

AUTRE = "autre serveur"


class Masque:
    def __init__(self, moi: dict):
        self.moi = moi
        ctx = serveurs.contexte(moi, [])
        filtre, params = filtre_suivis(ctx, "s")
        with connexion_db() as db:
            self.noms = {r["username"] for r in db.execute(
                f"""SELECT DISTINCT c.username FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
                    WHERE s.actif AND {filtre}""", params).fetchall()}
            ids = [r["id"] for r in db.execute("SELECT id FROM relecteurs ORDER BY id").fetchall()]
        self.alias = {rid: f"Relecteur {i + 1}" for i, rid in enumerate(ids)}

    def compte(self, nom: str | None) -> str | None:
        return nom if nom is None or nom in self.noms else AUTRE

    def lanceur(self, ligne: dict) -> str | None:
        """Nom de qui a lancé une tournée : gardé si automatique, si c'est soi, ou si ce n'est pas une personne."""
        if ligne.get("automatique") or ligne.get("lance_par_id") in (None, self.moi["id"]):
            return ligne.get("lance_par")
        return "un autre membre"

    def etat_releve(self, e: dict) -> dict:
        return {**e, "lance_par": self.lanceur(e), "resultats": [r for r in e.get("resultats", []) if r["username"] in self.noms]}


def masque_pour(moi: dict) -> Masque | None:
    """None pour un développeur (il voit tout)."""
    return None if moi["developpeur"] else Masque(moi)
