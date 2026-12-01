"""Corbeille (admins et développeurs) : les comptes qu'on ne suit plus, avec toutes leurs données.

Un compte retiré (« Ne plus suivre ») n'est pas effacé : son suivi passe en pause avec la date, qui l'a
retiré et le motif. Ses chiffres restent dans la base et sa fiche se consulte en lecture seule.
Un admin ne voit que les comptes retirés de ses serveurs ; seuls les développeurs les effacent pour de bon.
"""

from database import connexion_db
from Services.suivi import MOTIFS, _signaler


def lister(serveurs: list[int] | None) -> dict:
    """serveurs=None : tous (développeur)."""
    with connexion_db() as db:
        lignes = db.execute(
            """SELECT s.id, s.serveur_id, sv.nom AS serveur_nom, c.id AS compte_id, c.username, c.nom, c.photo, c.demo,
                      s.ajoute_le, s.retire_le, s.retire_par_nom, s.motif, s.motif_detail,
                      coalesce(u.nom, u.username) AS va,
                      (SELECT r.abonnes FROM releves_comptes r WHERE r.compte_id = c.id
                         AND r.releve_le <= coalesce(s.retire_le, now()) ORDER BY r.jour DESC LIMIT 1) AS abonnes,
                      (SELECT coalesce(sum(p.vues), 0) FROM publications p WHERE p.compte_id = c.id
                         AND p.publie_le <= coalesce(s.retire_le, now())
                         AND p.publie_le > coalesce(s.retire_le, now()) - interval '30 days') AS vues_30j,
                      (SELECT count(*) FROM publications p WHERE p.compte_id = c.id) AS publications,
                      EXISTS (SELECT 1 FROM suivis a WHERE a.compte_id = c.id AND a.actif
                              AND (%(sv)s::int[] IS NULL OR a.serveur_id = ANY(%(sv)s))) AS suivi_ailleurs
               FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
               JOIN serveurs sv ON sv.id = s.serveur_id
               LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id
               WHERE NOT s.actif AND (%(sv)s::int[] IS NULL OR s.serveur_id = ANY(%(sv)s))
               ORDER BY s.retire_le DESC NULLS LAST, c.username""",
            {"sv": serveurs},
        ).fetchall()
    compte = {m: sum(1 for l in lignes if l["motif"] == m) for m in MOTIFS}
    compte["sans"] = sum(1 for l in lignes if l["motif"] is None)
    return {"comptes": lignes, "par_motif": compte, "motifs": MOTIFS}


def _suivi(db, suivi_id: int, serveurs: list[int] | None) -> dict:
    s = db.execute("SELECT * FROM suivis WHERE id = %s AND NOT actif", [suivi_id]).fetchone()
    if s is None or (serveurs is not None and s["serveur_id"] not in serveurs):
        raise LookupError("Compte introuvable dans la corbeille")
    return s


def remettre(suivi_id: int, serveurs: list[int] | None, proprietaire_id: int | None = None) -> None:
    """Le compte est de nouveau suivi (comme un nouvel ajout : date d'ajout remise à aujourd'hui).
    proprietaire_id : le donner à un autre VA du serveur (ex. celui d'un VA banni)."""
    with connexion_db() as db:
        s = _suivi(db, suivi_id, serveurs)
        if proprietaire_id is not None and not db.execute(
                "SELECT 1 FROM membres WHERE serveur_id = %s AND utilisateur_id = %s AND actif AND present",
                [s["serveur_id"], proprietaire_id]).fetchone():
            raise ValueError("Cette personne n'est pas (ou plus) membre de ce serveur")
        db.execute(
            """UPDATE suivis SET actif = TRUE, ajoute_le = now(), retire_le = NULL, retire_par = NULL,
                      retire_par_nom = NULL, motif = NULL, motif_detail = NULL,
                      proprietaire_id = coalesce(%s, proprietaire_id) WHERE id = %s""",
            [proprietaire_id, suivi_id],
        )
    _signaler()
