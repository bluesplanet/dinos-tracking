"""Comptes Instagram suivis, serveur par serveur, avec la visibilité par rôle.

Un "suivi" = un compte Instagram suivi sur un serveur, avec un propriétaire.
Le même compte Instagram peut être suivi sur plusieurs serveurs ; ses chiffres
sont partagés (récupérés une seule fois).

Qui voit quoi, sur chaque serveur sélectionné (voir `Contexte`) :
- admin du serveur (ou développeur) : tous les suivis du serveur
- tl                                : les suivis des membres de son groupe (et les siens)
- utilisateur                       : seulement ses suivis
Contexte None = tout (outil en ligne de commande, tâches automatiques).
"""

from dataclasses import dataclass, field

from instagrapi import Client

from database import connexion_db


@dataclass
class Contexte:
    """Qui demande, et sur quels serveurs (déjà limités à ceux auxquels il a accès)."""
    utilisateur_id: int
    serveurs: list[int] = field(default_factory=list)
    developpeur: bool = False
    seulement_moi: bool = False  # « Mes comptes » : seulement ceux dont la personne est propriétaire


def nettoyer_username(username: str) -> str:
    """'@Nom.Compte ' -> 'nom.compte'"""
    return username.strip().lstrip("@").lower()


def filtre_suivis(ctx: Contexte | None, alias: str = "s") -> tuple[str, list]:
    """Morceau de SQL (WHERE) qui limite les suivis à ceux que `ctx` peut voir."""
    if ctx is None:
        return "TRUE", []
    a = alias
    if ctx.seulement_moi:
        return f"({a}.serveur_id = ANY(%s) AND {a}.proprietaire_id = %s)", [ctx.serveurs, ctx.utilisateur_id]
    if ctx.developpeur:
        return f"{a}.serveur_id = ANY(%s)", [ctx.serveurs]
    u = ctx.utilisateur_id
    return (
        f"""({a}.serveur_id = ANY(%s) AND (
                {a}.proprietaire_id = %s
                OR EXISTS (SELECT 1 FROM membres m WHERE m.utilisateur_id = %s
                           AND m.serveur_id = {a}.serveur_id AND m.role = 'admin')
                OR EXISTS (SELECT 1 FROM membres m
                           JOIN membres p ON p.serveur_id = m.serveur_id AND p.groupe_id = m.groupe_id
                           WHERE m.utilisateur_id = %s AND m.serveur_id = {a}.serveur_id
                             AND m.role = 'tl' AND m.groupe_id IS NOT NULL
                             AND p.utilisateur_id = {a}.proprietaire_id)))""",
        [ctx.serveurs, u, u, u],
    )


# --- Comptes Instagram (les chiffres) ---------------------------------------
def trouver_compte(db, username: str, ctx: Contexte | None = None) -> dict:
    """Le compte Instagram, s'il est suivi (même en pause) quelque part où `ctx` le voit."""
    filtre, params = filtre_suivis(ctx)
    row = db.execute(
        f"""SELECT c.* FROM comptes_instagram c
            WHERE c.username = %s
              AND EXISTS (SELECT 1 FROM suivis s WHERE s.compte_id = c.id AND {filtre})""",
        [nettoyer_username(username), *params],
    ).fetchone()
    if row is None:
        raise ValueError(f"@{nettoyer_username(username)} n'est pas dans tes comptes suivis")
    return row


def comptes_a_relever(ctx: Contexte | None = None) -> list[str]:
    """Les comptes Instagram suivis (actifs) visibles par `ctx`, chacun une seule fois (sauf démo)."""
    filtre, params = filtre_suivis(ctx)
    with connexion_db() as db:
        rows = db.execute(
            f"""SELECT DISTINCT c.username FROM comptes_instagram c JOIN suivis s ON s.compte_id = c.id
                JOIN serveurs sv ON sv.id = s.serveur_id AND sv.actif
                WHERE s.actif AND NOT c.demo AND {filtre} ORDER BY c.username""",
            params,
        ).fetchall()
    return [r["username"] for r in rows]


# --- Suivis -----------------------------------------------------------------
_SELECT_SUIVI = """
    SELECT s.id, s.serveur_id, sv.nom AS serveur_nom, s.actif, s.ajoute_le,
           s.proprietaire_id, u.nom AS proprietaire_nom, u.username AS proprietaire_username,
           c.id AS compte_id, c.username, c.nom, c.prive, c.dernier_releve,
           (SELECT r.abonnes FROM releves_comptes r WHERE r.compte_id = c.id
            ORDER BY r.jour DESC LIMIT 1) AS abonnes
    FROM suivis s
    JOIN comptes_instagram c ON c.id = s.compte_id
    JOIN serveurs sv ON sv.id = s.serveur_id
    LEFT JOIN utilisateurs u ON u.id = s.proprietaire_id"""


def lister_suivis(ctx: Contexte | None = None, actifs_seulement: bool = True, username: str | None = None) -> list[dict]:
    """Les suivis visibles (optionnellement ceux d'un seul compte Instagram)."""
    filtre, params = filtre_suivis(ctx)
    sql = _SELECT_SUIVI + f" WHERE {filtre}"
    if actifs_seulement:
        sql += " AND s.actif"
    if username:
        sql += " AND c.username = %s"
        params = [*params, nettoyer_username(username)]
    with connexion_db() as db:
        return db.execute(sql + " ORDER BY c.username, sv.nom", params).fetchall()


def trouver_suivi(db, suivi_id: int, ctx: Contexte | None = None) -> dict:
    filtre, params = filtre_suivis(ctx)
    row = db.execute(_SELECT_SUIVI + f" WHERE s.id = %s AND {filtre}", [suivi_id, *params]).fetchone()
    if row is None:
        raise ValueError("Ce suivi n'existe pas ou n'est pas dans tes comptes")
    return row


class ComptePrive(ValueError):
    """Le compte est privé : il ne peut pas être suivi."""


def _signaler() -> None:
    """Temps réel : les listes de comptes ouvertes se rechargent."""
    from Services import evenements, vues

    vues.oublier_globales()
    evenements.publier("comptes", "controle")


def ajouter_suivi(cl: Client, username: str, serveur_id: int, proprietaire_id: int | None) -> dict:
    """Suit un compte Instagram sur un serveur, pour `proprietaire_id` (ou réactive le suivi).

    Refusé si le compte est déjà suivi sur ce serveur par quelqu'un d'autre.
    """
    user = cl.user_info_by_username(nettoyer_username(username))
    if user.is_private:
        # Un compte privé ne montre ni ses publications ni ses vues : il ne peut pas être suivi
        raise ComptePrive(f"@{user.username} est un compte privé : ses publications ne peuvent pas être relevées")
    from Services.images import ranger_image, telecharger_image

    photo = telecharger_image(str(user.profile_pic_url_hd or user.profile_pic_url or "") or None)  # hors transaction
    with connexion_db() as db:
        # Le même compte Instagram (même identifiant) qui a changé de nom : on garde sa fiche et son historique
        compte = db.execute("SELECT id FROM comptes_instagram WHERE user_id = %s", [str(user.pk)]).fetchone()
        if compte is not None:
            # Son nouveau nom était peut-être celui d'un autre compte connu : celui-là garde ses données sous un nom libre
            db.execute("""UPDATE comptes_instagram SET username = username || '~' || id
                          WHERE username = %s AND id <> %s""", [user.username, compte["id"]])
            db.execute("UPDATE comptes_instagram SET username = %s, nom = %s, prive = %s WHERE id = %s",
                       [user.username, user.full_name, user.is_private, compte["id"]])
        else:
            # Nom déjà pris par un AUTRE compte Instagram (ancien propriétaire du nom) : on ne mélange pas les historiques
            db.execute("""UPDATE comptes_instagram SET username = username || '~' || id
                          WHERE username = %s AND user_id IS NOT NULL AND user_id <> %s""", [user.username, str(user.pk)])
            compte = db.execute(
                """INSERT INTO comptes_instagram (username, user_id, nom, prive) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (username) DO UPDATE SET
                       user_id = EXCLUDED.user_id, nom = EXCLUDED.nom, prive = EXCLUDED.prive
                   RETURNING id""",
                [user.username, str(user.pk), user.full_name, user.is_private],
            ).fetchone()
        if compte is not None:  # photo de profil tout de suite, sans attendre le 1er relevé
            cle = ranger_image(db, f"profil-{compte['id']}", photo)
            if cle:
                db.execute("UPDATE comptes_instagram SET photo = %s WHERE id = %s", [cle, compte["id"]])
        existant = db.execute(
            "SELECT * FROM suivis WHERE serveur_id = %s AND compte_id = %s FOR UPDATE", [serveur_id, compte["id"]]
        ).fetchone()
        if (existant and existant["actif"] and existant["proprietaire_id"] is not None
                and existant["proprietaire_id"] != proprietaire_id):
            raise ValueError(f"@{user.username} est déjà suivi sur ce serveur par un autre utilisateur")
        if (existant and not existant["actif"]
                and existant["proprietaire_id"] is not None and existant["proprietaire_id"] != proprietaire_id):
            # En pause ou dans la corbeille, à quelqu'un d'autre : seul un admin le remet ou le donne (Corbeille)
            raise ValueError(f"@{user.username} est en pause ou dans la corbeille de ce serveur, à un autre VA : "
                             "demande à un admin de le remettre")
        suivi = db.execute(
            """INSERT INTO suivis (serveur_id, compte_id, proprietaire_id, actif) VALUES (%s, %s, %s, TRUE)
               ON CONFLICT (serveur_id, compte_id) DO UPDATE SET
                   proprietaire_id = EXCLUDED.proprietaire_id, actif = TRUE,
                   ajoute_le = CASE WHEN suivis.actif THEN suivis.ajoute_le ELSE now() END,  -- réactivé = réajouté
                   retire_le = NULL, retire_par = NULL, retire_par_nom = NULL, motif = NULL, motif_detail = NULL
               WHERE suivis.proprietaire_id IS NULL OR suivis.proprietaire_id = EXCLUDED.proprietaire_id
               RETURNING id""",
            [serveur_id, compte["id"], proprietaire_id],
        ).fetchone()
        if suivi is None:  # ajouté par quelqu'un d'autre au même moment
            raise ValueError(f"@{user.username} est déjà suivi sur ce serveur par un autre utilisateur")
        _signaler()
        return trouver_suivi(db, suivi["id"])


MOTIFS = {"banni": "Banni par Instagram", "performance": "Pas de performance", "abandonne": "Abandonné", "autre": "Autre"}


def retirer_suivi(suivi_id: int, supprimer: bool = False, ctx: Contexte | None = None, motif: str | None = None,
                  detail: str | None = None, par_id: int | None = None, par_nom: str | None = None) -> bool:
    """Arrête un suivi visible par `ctx`.

    Par défaut il part dans la Corbeille : toutes ses données restent (chiffres, publications, courbes),
    avec la date, qui l'a retiré et le motif (obligatoire). supprimer=True l'efface pour de bon ; si plus
    aucun serveur ne suit ce compte Instagram, ses chiffres sont effacés aussi (réservé aux développeurs).
    """
    if not supprimer and motif not in MOTIFS:
        raise ValueError("Donne un motif : " + ", ".join(MOTIFS.values()))
    with connexion_db() as db:
        try:
            suivi = trouver_suivi(db, suivi_id, ctx)
        except ValueError:
            return False
        if not supprimer:
            db.execute(
                """UPDATE suivis SET actif = FALSE, retire_le = now(), retire_par = %s, retire_par_nom = %s,
                          motif = %s, motif_detail = %s WHERE id = %s""",
                [par_id, par_nom, motif, (detail or "").strip()[:200] or None, suivi_id],
            )
            _signaler()
            return True
        db.execute("DELETE FROM suivis WHERE id = %s", [suivi_id])
        db.execute(
            "DELETE FROM comptes_instagram c WHERE c.id = %s AND NOT EXISTS (SELECT 1 FROM suivis WHERE compte_id = c.id)",
            [suivi["compte_id"]],
        )
        _signaler()
        return True


def attribuer_suivi(suivi_id: int, proprietaire_id: int | None) -> dict:
    """Change le propriétaire d'un suivi (les droits sont vérifiés par l'API)."""
    with connexion_db() as db:
        db.execute("UPDATE suivis SET proprietaire_id = %s WHERE id = %s", [proprietaire_id, suivi_id])
        _signaler()
        return trouver_suivi(db, suivi_id)
