"""Serveurs Discord, membres (un rôle par serveur) et groupes.

- Développeur : ID Discord dans DISCORD_DEVELOPPEURS (.env, intouchable depuis le site) ou rôle
  donné sur le site par un autre développeur. Gère les serveurs acceptés, est admin partout.
- Hiérarchie : développeur > admin > TL > utilisateur. Un développeur donne tous les rôles ;
  un admin ne donne que TL ou Utilisateur, et ne touche pas à quelqu'un de son niveau ou au-dessus.
  Les admins et les développeurs n'ont pas d'équipe.
- Bannir : retire la personne du serveur (sans retour à la reconnexion) et supprime ses comptes suivis.
- Sur chaque serveur, une personne est admin, tl ou utilisateur (par défaut à son arrivée).
- Une personne a accès à un serveur si : le serveur est accepté (actif), elle est sur ce
  serveur Discord (present, vérifié à chaque connexion) et un admin ne l'a pas désactivée.
"""

import time

from Api.config import DISCORD_DEVELOPPEURS
from database import connexion_db
from Services.suivi import Contexte
from Services.temps import maintenant, nom_fuseau

ROLES = ("admin", "tl", "utilisateur")
NIVEAUX = {"utilisateur": 0, "tl": 1, "admin": 2, "developpeur": 3}

_devs_base: tuple[float, set[str]] = (0.0, set())


def _devs_en_base() -> set[str]:
    """Les développeurs nommés depuis le site (gardés 5 s en mémoire)."""
    global _devs_base
    if time.monotonic() - _devs_base[0] > 5:
        with connexion_db() as db:
            ids = {r["discord_id"] for r in db.execute("SELECT discord_id FROM utilisateurs WHERE developpeur").fetchall()}
        _devs_base = (time.monotonic(), ids)
    return _devs_base[1]


def _oublier_devs() -> None:
    global _devs_base
    _devs_base = (0.0, set())


def dev_fixe(discord_id: str) -> bool:
    """Développeur défini dans le .env : on ne peut pas le modifier depuis le site."""
    return str(discord_id) in DISCORD_DEVELOPPEURS


def est_developpeur(discord_id: str) -> bool:
    return dev_fixe(discord_id) or str(discord_id) in _devs_en_base()


# --- Connexion ----------------------------------------------------------------
def enregistrer_connexion(discord: dict, guilds: list[dict]) -> dict:
    """Crée/met à jour la personne et ses appartenances aux serveurs acceptés.

    guilds : les serveurs Discord de la personne ([{id, name}, ...], donnés par Discord).
    """
    discord_id = str(discord["id"])
    developpeur = est_developpeur(discord_id)
    ses_guilds = {str(g["id"]): g.get("name") for g in guilds}
    with connexion_db() as db:
        u = db.execute(
            """INSERT INTO utilisateurs (discord_id, username, nom, derniere_connexion, avatar) VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (discord_id) DO UPDATE SET username = EXCLUDED.username, nom = EXCLUDED.nom,
                   derniere_connexion = EXCLUDED.derniere_connexion, avatar = EXCLUDED.avatar
               RETURNING id""",
            [discord_id, discord.get("username"), discord.get("global_name"), maintenant(), discord.get("avatar")],
        ).fetchone()
        for sv in db.execute("SELECT id, guild_id FROM serveurs WHERE actif").fetchall():
            nom_guild = ses_guilds.get(sv["guild_id"])
            if nom_guild:  # on en profite pour garder le nom du serveur à jour
                db.execute("UPDATE serveurs SET nom = %s WHERE id = %s AND nom IS DISTINCT FROM %s", [nom_guild, sv["id"], nom_guild])
            if developpeur and sv["guild_id"] in ses_guilds:
                # Développeur : admin des serveurs où il est sur Discord ; un bannissement du site reste en place
                db.execute(
                    """INSERT INTO membres (utilisateur_id, serveur_id, role, present, actif)
                       VALUES (%s, %s, 'admin', TRUE, TRUE)
                       ON CONFLICT (utilisateur_id, serveur_id) DO UPDATE SET role = 'admin', present = TRUE""",
                    [u["id"], sv["id"]],
                )
            elif sv["guild_id"] in ses_guilds:
                db.execute(
                    """INSERT INTO membres (utilisateur_id, serveur_id) VALUES (%s, %s)
                       ON CONFLICT (utilisateur_id, serveur_id) DO UPDATE SET present = TRUE WHERE NOT membres.present""",
                    [u["id"], sv["id"]],
                )
            else:
                db.execute(
                    "UPDATE membres SET present = FALSE WHERE utilisateur_id = %s AND serveur_id = %s AND present",
                    [u["id"], sv["id"]],
                )
    return charger_moi(u["id"])


def charger_moi(utilisateur_id: int) -> dict | None:
    """La personne et les serveurs auxquels elle a accès, avec son rôle sur chacun."""
    with connexion_db() as db:
        moi = db.execute("SELECT * FROM utilisateurs WHERE id = %s", [utilisateur_id]).fetchone()
        if moi is None:
            return None
        moi["serveurs"] = db.execute(
            """SELECT sv.id, sv.guild_id, sv.nom, m.role, m.groupe_id, g.nom AS groupe_nom
               FROM membres m
               JOIN serveurs sv ON sv.id = m.serveur_id
               LEFT JOIN groupes g ON g.id = m.groupe_id
               WHERE m.utilisateur_id = %s AND m.present AND m.actif AND sv.actif
               ORDER BY lower(coalesce(sv.nom, sv.guild_id))""",
            [utilisateur_id],
        ).fetchall()
    # Hors de la transaction : ces deux lectures peuvent ouvrir leur propre connexion
    moi["developpeur"] = est_developpeur(moi["discord_id"])
    moi["fuseau"] = nom_fuseau()
    return moi


def il_y_a_des_serveurs() -> bool:
    """Au moins un serveur partenaire a déjà été ajouté (sinon : 1re mise en route).
    Les serveurs désactivés comptent : les désactiver tous ne rouvre pas le site aux développeurs bannis."""
    with connexion_db() as db:
        return db.execute("SELECT 1 FROM serveurs LIMIT 1").fetchone() is not None


def par_discord_id(discord_id: str) -> dict | None:
    with connexion_db() as db:
        u = db.execute("SELECT id FROM utilisateurs WHERE discord_id = %s", [str(discord_id)]).fetchone()
    return charger_moi(u["id"]) if u else None


def role_sur(moi: dict, serveur_id: int) -> str | None:
    """Le rôle de `moi` sur ce serveur (None = pas accès)."""
    for sv in moi["serveurs"]:
        if sv["id"] == serveur_id:
            return "admin" if moi["developpeur"] else sv["role"]
    return None


def groupe_sur(moi: dict, serveur_id: int) -> int | None:
    return next((sv["groupe_id"] for sv in moi["serveurs"] if sv["id"] == serveur_id), None)


def contexte(moi: dict, selection: list[int] | None = None) -> Contexte:
    """Les serveurs sélectionnés (parmi ceux auxquels `moi` a accès). Rien de sélectionné = tous."""
    accessibles = [sv["id"] for sv in moi["serveurs"]]
    choisis = [s for s in accessibles if s in selection] if selection else accessibles
    return Contexte(utilisateur_id=moi["id"], serveurs=choisis, developpeur=moi["developpeur"])


def proprietaire_valide(serveur_id: int, utilisateur_id: int) -> bool:
    """Un compte ne peut appartenir qu'à quelqu'un qui a accès au serveur."""
    with connexion_db() as db:
        return db.execute(
            """SELECT 1 FROM membres m JOIN serveurs sv ON sv.id = m.serveur_id
               WHERE m.serveur_id = %s AND m.utilisateur_id = %s AND m.present AND m.actif AND sv.actif""",
            [serveur_id, utilisateur_id],
        ).fetchone() is not None


# --- Serveurs (développeur) ---------------------------------------------------
def lister_serveurs() -> list[dict]:
    with connexion_db() as db:
        return db.execute(
            """SELECT sv.*,
                      (SELECT count(*) FROM membres m WHERE m.serveur_id = sv.id AND m.present) AS nb_membres,
                      (SELECT count(*) FROM suivis s WHERE s.serveur_id = sv.id AND s.actif) AS nb_suivis,
                      (SELECT count(*) FROM groupes g WHERE g.serveur_id = sv.id) AS nb_equipes,
                      (SELECT count(*) FROM alertes a WHERE a.serveur_id = sv.id) AS nb_alertes,
                      (SELECT count(*) FROM membres m WHERE m.serveur_id = sv.id AND m.present AND m.actif AND m.role = 'admin') AS nb_admins,
                      (SELECT count(*) FROM membres m WHERE m.serveur_id = sv.id AND m.present AND m.actif AND m.role = 'tl') AS nb_tl,
                      (SELECT max(c.dernier_releve) FROM suivis s JOIN comptes_instagram c ON c.id = s.compte_id
                        WHERE s.serveur_id = sv.id AND s.actif) AS dernier_releve,
                      -- Un admin du serveur (pas développeur) pour « Voir comme un admin »
                      (SELECT m.utilisateur_id FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
                        WHERE m.serveur_id = sv.id AND m.present AND m.actif AND m.role = 'admin' AND NOT u.developpeur
                          AND NOT (u.discord_id = ANY(%s))
                        ORDER BY u.derniere_connexion DESC NULLS LAST LIMIT 1) AS un_admin_id
               FROM serveurs sv ORDER BY lower(coalesce(sv.nom, sv.guild_id))""",
            [list(DISCORD_DEVELOPPEURS)]
        ).fetchall()


def ajouter_serveur(guild_id: str, nom: str | None = None) -> dict:
    with connexion_db() as db:
        if db.execute("SELECT 1 FROM serveurs WHERE guild_id = %s", [guild_id]).fetchone():
            raise ValueError("Ce serveur est déjà dans la liste")
        sv = db.execute("INSERT INTO serveurs (guild_id, nom) VALUES (%s, %s) RETURNING *", [guild_id, nom]).fetchone()
        # Les développeurs y ont accès tout de suite, en admin
        devs = list(DISCORD_DEVELOPPEURS | _devs_en_base())
        for u in db.execute("SELECT id FROM utilisateurs WHERE discord_id = ANY(%s)", [devs]).fetchall():
            db.execute("INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')", [u["id"], sv["id"]])
        return sv


def modifier_serveur(serveur_id: int, actif: bool) -> dict:
    with connexion_db() as db:
        row = db.execute("UPDATE serveurs SET actif = %s WHERE id = %s RETURNING *", [actif, serveur_id]).fetchone()
    if row is None:
        raise LookupError("Serveur introuvable")
    return row


def supprimer_serveur(serveur_id: int) -> None:
    """Supprime le serveur avec ses membres, groupes et suivis (les chiffres Instagram
    restent tant qu'un autre serveur suit le compte)."""
    with connexion_db() as db:
        if db.execute("DELETE FROM serveurs WHERE id = %s", [serveur_id]).rowcount == 0:
            raise LookupError("Serveur introuvable")
        db.execute("DELETE FROM comptes_instagram c WHERE NOT EXISTS (SELECT 1 FROM suivis WHERE compte_id = c.id)")


def lister_personnes() -> list[dict]:
    """Toutes les personnes entrées sur le site, avec leurs serveurs et rôles."""
    with connexion_db() as db:
        gens = db.execute(
            """SELECT u.id, u.discord_id, u.username, u.nom, u.derniere_connexion,
                      (SELECT count(*) FROM suivis s WHERE s.proprietaire_id = u.id AND s.actif) AS nb_comptes
               FROM utilisateurs u ORDER BY lower(coalesce(u.nom, u.username))"""
        ).fetchall()
        places = db.execute(
            """SELECT m.utilisateur_id, sv.id AS serveur_id, sv.nom AS serveur_nom, sv.guild_id, m.role, g.nom AS groupe_nom
               FROM membres m JOIN serveurs sv ON sv.id = m.serveur_id
               LEFT JOIN groupes g ON g.id = m.groupe_id
               WHERE m.present AND m.actif AND sv.actif"""
        ).fetchall()
    for u in gens:
        u["developpeur"] = est_developpeur(u["discord_id"])
        u["serveurs"] = [p for p in places if p["utilisateur_id"] == u["id"]]
    return gens


# --- Membres d'un serveur -----------------------------------------------------
def lister_membres(serveur_id: int, groupe_id: int | None = None) -> list[dict]:
    """Les personnes présentes sur le serveur (ou seulement celles d'un groupe)."""
    sql = """SELECT u.id, u.discord_id, u.username, u.nom, u.derniere_connexion,
                    m.role, m.groupe_id, g.nom AS groupe_nom, m.actif, m.rejoint_le, m.banni_le,
                    (SELECT count(*) FROM suivis s WHERE s.serveur_id = m.serveur_id
                       AND s.proprietaire_id = u.id AND s.actif) AS nb_comptes
             FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
             LEFT JOIN groupes g ON g.id = m.groupe_id
             WHERE m.serveur_id = %s AND m.present"""
    params: list = [serveur_id]
    if groupe_id is not None:
        sql += " AND m.groupe_id = %s"
        params.append(groupe_id)
    with connexion_db() as db:
        rows = db.execute(sql + " ORDER BY m.role, lower(coalesce(u.nom, u.username))", params).fetchall()
    for r in rows:
        r["developpeur"] = est_developpeur(r["discord_id"])
        r["dev_fixe"] = dev_fixe(r["discord_id"])
    return rows


def _cible(db, serveur_id: int, utilisateur_id: int) -> dict:
    cible = db.execute(
        """SELECT m.*, u.discord_id FROM membres m JOIN utilisateurs u ON u.id = m.utilisateur_id
           WHERE m.serveur_id = %s AND m.utilisateur_id = %s""",
        [serveur_id, utilisateur_id],
    ).fetchone()
    if cible is None:
        raise LookupError("Cette personne n'est pas sur ce serveur")
    return cible


def _niveau(par: dict, serveur_id: int) -> int:
    return NIVEAUX["developpeur"] if par.get("developpeur") else NIVEAUX[role_sur(par, serveur_id) or "utilisateur"]


def _verifier_levee(serveur_id: int, cible: dict, par: dict) -> None:
    """Lever un bannissement : il faut être au-dessus de qui a banni (et du rôle d'avant le ban)."""
    if cible.get("banni_le") is None or par.get("developpeur"):
        return
    if (cible.get("banni_niveau") or 0) >= _niveau(par, serveur_id):
        raise ValueError("Ce bannissement a été fait par quelqu'un de ton niveau ou au-dessus : tu ne peux pas le lever")


def _verifier_autorite(serveur_id: int, cible: dict, par: dict) -> None:
    """Refuse si `par` n'est pas au-dessus de `cible` dans la hiérarchie."""
    if cible["utilisateur_id"] == par["id"]:
        raise ValueError("Tu ne peux pas changer ton propre rôle, ni te désactiver ou te bannir")
    if dev_fixe(cible["discord_id"]):
        raise ValueError("Ce développeur est défini dans le .env : on ne peut pas le modifier ici")
    if par["developpeur"]:
        return
    niveau_par = NIVEAUX[role_sur(par, serveur_id) or "utilisateur"]
    niveau_cible = NIVEAUX["developpeur" if est_developpeur(cible["discord_id"]) else cible["role"]]
    if niveau_cible >= niveau_par:
        raise ValueError("Tu ne peux pas modifier quelqu'un de ton niveau ou au-dessus")


def modifier_membre(serveur_id: int, utilisateur_id: int, changements: dict, par: dict) -> dict:
    """Change le rôle (y compris « developpeur »), l'équipe ou l'état (actif) d'une personne sur un serveur."""
    changements = dict(changements)
    with connexion_db() as db:
        cible = _cible(db, serveur_id, utilisateur_id)
        if {"role", "actif"} & changements.keys():
            _verifier_autorite(serveur_id, cible, par)
        cible_dev = est_developpeur(cible["discord_id"])
        role = changements.pop("role", None)
        if role is not None:
            if role not in NIVEAUX:
                raise ValueError(f"Rôle inconnu : {role}")
            permis = NIVEAUX if par["developpeur"] else ("tl", "utilisateur")
            if role not in permis:
                raise ValueError("Tu ne peux donner que les rôles TL ou Utilisateur")
        if role == "developpeur":
            # Développeur : admin sur tous les serveurs acceptés, sans équipe
            db.execute("UPDATE utilisateurs SET developpeur = TRUE WHERE id = %s", [utilisateur_id])
            for sv in db.execute("SELECT id FROM serveurs WHERE actif").fetchall():
                db.execute(
                    """INSERT INTO membres (utilisateur_id, serveur_id, role) VALUES (%s, %s, 'admin')
                       ON CONFLICT (utilisateur_id, serveur_id) DO UPDATE
                       SET role = 'admin', groupe_id = NULL
                       WHERE membres.banni_le IS NULL""",  # un bannissement reste en place
                    [utilisateur_id, sv["id"]],
                )
            _oublier_devs()
            changements.pop("groupe_id", None)
        elif role is not None:
            if cible_dev:  # on lui retire le rôle de développeur : simple utilisateur sur les autres serveurs
                db.execute("UPDATE utilisateurs SET developpeur = FALSE WHERE id = %s", [utilisateur_id])
                db.execute(
                    "UPDATE membres SET role = 'utilisateur' WHERE utilisateur_id = %s AND serveur_id <> %s",
                    [utilisateur_id, serveur_id],
                )
                _oublier_devs()
                cible_dev = False
            changements["role"] = role
            if role == "admin":
                changements["groupe_id"] = None
        if role == "developpeur" or (role is None and cible_dev):
            role_final = "developpeur"
        else:
            role_final = role or cible["role"]
        if changements.get("groupe_id") is not None:
            if role_final in ("admin", "developpeur"):
                raise ValueError("Les admins et les développeurs n'ont pas d'équipe")
            if not db.execute(
                "SELECT 1 FROM groupes WHERE id = %s AND serveur_id = %s", [changements["groupe_id"], serveur_id]
            ).fetchone():
                raise LookupError("Cette équipe n'existe pas sur ce serveur")
        if changements.get("actif"):
            _verifier_levee(serveur_id, cible, par)
            changements["banni_le"] = None  # réactiver lève aussi un bannissement
        colonnes = [c for c in ("role", "groupe_id", "actif", "banni_le") if c in changements]
        if colonnes:
            db.execute(
                f"UPDATE membres SET {', '.join(f'{c} = %s' for c in colonnes)} WHERE serveur_id = %s AND utilisateur_id = %s",
                [changements[c] for c in colonnes] + [serveur_id, utilisateur_id],
            )
    return next(m for m in lister_membres(serveur_id) if m["id"] == utilisateur_id)


def bannir_membre(serveur_id: int, utilisateur_id: int, par: dict) -> dict:
    """Bannit la personne de ce serveur : plus d'accès (même en se reconnectant), plus d'équipe,
    et ses comptes suivis sur ce serveur partent dans la Corbeille (rien n'est effacé)."""
    with connexion_db() as db:
        cible = _cible(db, serveur_id, utilisateur_id)
        _verifier_autorite(serveur_id, cible, par)
        if est_developpeur(cible["discord_id"]) and not par.get("developpeur"):
            raise ValueError("Seul un développeur peut bannir un développeur")
        equipe_sans_tl = None
        if cible["role"] == "tl" and cible["groupe_id"]:
            autres_tl = db.execute(
                "SELECT count(*) AS n FROM membres WHERE groupe_id = %s AND role = 'tl' AND utilisateur_id <> %s AND actif",
                [cible["groupe_id"], utilisateur_id],
            ).fetchone()["n"]
            if not autres_tl:
                equipe_sans_tl = db.execute("SELECT nom FROM groupes WHERE id = %s", [cible["groupe_id"]]).fetchone()["nom"]
        # Ses comptes partent dans la Corbeille (rien n'est effacé : un admin peut les remettre ou les donner à un autre VA)
        comptes = db.execute(
            """UPDATE suivis SET actif = FALSE, retire_le = now(), retire_par = %s, retire_par_nom = %s,
                      motif = 'autre', motif_detail = 'Propriétaire banni du serveur'
               WHERE serveur_id = %s AND proprietaire_id = %s AND actif""",
            [par["id"], par.get("nom") or par.get("username"), serveur_id, utilisateur_id],
        ).rowcount
        niveau_avant = NIVEAUX["developpeur" if est_developpeur(cible["discord_id"]) else cible["role"]]
        db.execute(
            """UPDATE membres SET actif = FALSE, groupe_id = NULL, role = 'utilisateur', banni_le = %s, banni_niveau = %s
               WHERE serveur_id = %s AND utilisateur_id = %s""",
            [maintenant(), max(niveau_avant, _niveau(par, serveur_id)), serveur_id, utilisateur_id],
        )
        if est_developpeur(cible["discord_id"]):
            # Un développeur banni perd aussi ses droits de développeur (sinon il agirait encore sur ce serveur)
            db.execute("UPDATE utilisateurs SET developpeur = FALSE WHERE id = %s", [utilisateur_id])
            db.execute("UPDATE membres SET role = 'utilisateur' WHERE utilisateur_id = %s", [utilisateur_id])
    _oublier_devs()
    return {"comptes_corbeille": comptes, "equipe_sans_tl": equipe_sans_tl}


def lever_bannissement(serveur_id: int, utilisateur_id: int, par: dict) -> None:
    with connexion_db() as db:
        cible = _cible(db, serveur_id, utilisateur_id)
        _verifier_autorite(serveur_id, cible, par)
        _verifier_levee(serveur_id, cible, par)
        db.execute(
            "UPDATE membres SET actif = TRUE, banni_le = NULL, banni_niveau = NULL WHERE serveur_id = %s AND utilisateur_id = %s",
            [serveur_id, utilisateur_id],
        )


# --- Groupes d'un serveur -----------------------------------------------------
def lister_groupes(serveur_id: int) -> list[dict]:
    with connexion_db() as db:
        return db.execute(
            """SELECT g.*,
                      (SELECT count(*) FROM membres m WHERE m.groupe_id = g.id AND m.present) AS nb_membres,
                      (SELECT string_agg(coalesce(u.nom, u.username), ', ') FROM membres m
                       JOIN utilisateurs u ON u.id = m.utilisateur_id
                       WHERE m.groupe_id = g.id AND m.role = 'tl' AND m.present) AS tls
               FROM groupes g WHERE g.serveur_id = %s ORDER BY lower(g.nom)""",
            [serveur_id],
        ).fetchall()


def _nom_libre(db, serveur_id: int, nom: str, sauf_id: int = 0) -> str:
    nom = nom.strip()
    if not nom:
        raise ValueError("Le nom du groupe est vide")
    if db.execute(
        "SELECT 1 FROM groupes WHERE serveur_id = %s AND lower(nom) = lower(%s) AND id <> %s", [serveur_id, nom, sauf_id]
    ).fetchone():
        raise ValueError(f"Le groupe « {nom} » existe déjà sur ce serveur")
    return nom


def creer_groupe(serveur_id: int, nom: str) -> dict:
    with connexion_db() as db:
        nom = _nom_libre(db, serveur_id, nom)
        return db.execute("INSERT INTO groupes (serveur_id, nom) VALUES (%s, %s) RETURNING *", [serveur_id, nom]).fetchone()


def renommer_groupe(serveur_id: int, groupe_id: int, nom: str) -> dict:
    with connexion_db() as db:
        nom = _nom_libre(db, serveur_id, nom, groupe_id)
        row = db.execute(
            "UPDATE groupes SET nom = %s WHERE id = %s AND serveur_id = %s RETURNING *", [nom, groupe_id, serveur_id]
        ).fetchone()
    if row is None:
        raise LookupError("Groupe introuvable sur ce serveur")
    return row


def supprimer_groupe(serveur_id: int, groupe_id: int) -> None:
    """Supprime le groupe ; ses membres se retrouvent sans groupe (leurs comptes restent)."""
    with connexion_db() as db:
        if db.execute("DELETE FROM groupes WHERE id = %s AND serveur_id = %s", [groupe_id, serveur_id]).rowcount == 0:
            raise LookupError("Groupe introuvable sur ce serveur")
