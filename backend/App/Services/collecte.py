"""Collecte : va chercher les chiffres sur Instagram et les enregistre dans la base.

À lancer une fois par jour (ou plus) : chaque passage enregistre le relevé du
jour pour chaque compte suivi et met à jour ses dernières publications.

- 1er relevé d'un compte : jusqu'à « premier_releve_max » publications (200 par défaut, réglable),
  (Pas plus : lire des milliers de posts d'un coup risquerait de faire bloquer la session.)
- La photo de profil et les miniatures des posts sont copiées dans la base (table images) :
  les liens d'Instagram expirent au bout de quelques jours.
- Un relevé raté est noté sur le compte (derniere_erreur) : il apparaît dans les "urgents".
"""

import random
import re
from datetime import timedelta
import time

from instagrapi import Client
from psycopg.types.json import Jsonb
from instagrapi.exceptions import ChallengeRequired, FeedbackRequired, LoginRequired, PleaseWaitFewMinutes

from database import connexion_db
from Services import reglages
from Services.images import ranger_image, telecharger_image
from Services.suivi import Contexte, comptes_a_relever, trouver_compte
from Services.temps import jour_local, maintenant

# Erreurs qui touchent la session entière : inutile de continuer avec les autres comptes
# (« freiné » = le relecteur, pas le compte : le compte ne doit pas passer « Relevé raté »)
ERREURS_BLOQUANTES = (LoginRequired, ChallengeRequired, PleaseWaitFewMinutes, FeedbackRequired)
MINIATURES_MAX = 30         # miniatures copiées par relevé : les 30 plus récentes...
MINIATURES_JOURS = 8        # ... et toutes celles des 8 derniers jours (top de la semaine)
MINIATURES_PLAFOND = 150    # au plus par relevé
INSTANTANES_JOURS = 30      # chaque relevé est gardé pour les publications de moins de 30 jours

HASHTAG = re.compile(r"#(\w+)")
MENTION = re.compile(r"@([\w.]*\w)")
# Champs bruts qu'on ne garde pas : liens d'images/vidéos (ils expirent) et l'auteur (déjà connu)
SANS_LIENS = {"image_versions2": True, "video_url": True, "thumbnail_url": True, "dash_info": True, "user": True,
              "resources": {"__all__": {"thumbnail_url", "video_url", "image_versions2"}}}


def _uniques(valeurs) -> list[str]:
    vus: list[str] = []
    for v in valeurs:
        v = v.lower()
        if v not in vus:
            vus.append(v)
    return vus


def details_publication(m) -> dict:
    """Tout ce qui peut servir à l'analyse, lu sur la publication."""
    legende = m.caption_text or ""
    musique = m.clips_music_attribution_info
    try:
        brut = Jsonb(m.model_dump(mode="json", exclude=SANS_LIENS))
    except Exception:
        brut = None
    return {
        "hashtags": _uniques(HASHTAG.findall(legende)),
        "mentions": _uniques(MENTION.findall(legende)),
        "longueur_legende": len(legende),
        "duree_video": m.video_duration or None,
        "nb_medias": len(m.resources) if m.resources else 1,
        "lieu": m.location.name if m.location else None,
        "identifies": _uniques(t.user.username for t in (m.usertags or []) if t.user and t.user.username),
        "coauteurs": _uniques(u.username for u in (m.coauthor_producers or []) if u.username),
        "musique": " - ".join(x for x in (musique.artist_name, musique.song_name) if x) or None if musique else None,
        "son_original": musique.uses_original_audio if musique else None,
        "partenariat": bool(m.is_paid_partnership or m.sponsor_tags),
        "commentaires_coupes": m.comments_disabled,
        "likes_caches": m.like_and_view_counts_disabled,
        "texte_alternatif": m.accessibility_caption,
        "brut": brut,
    }


def _noter_profil(db, compte_id: int, user, instant) -> None:
    """Met à jour le profil, et garde une ligne d'historique quand il change."""
    profil = {
        "username": user.username,
        "nom": user.full_name,
        "biographie": user.biography,
        "lien_externe": str(user.external_url) if user.external_url else None,
        "categorie": user.category_name or user.business_category_name or user.category,
        "verifie": user.is_verified,
        "professionnel": bool(user.is_business or (user.account_type or 1) != 1),
    }
    dernier = db.execute(
        """SELECT username, nom, biographie, lien_externe, categorie, verifie, professionnel FROM historique_profils
           WHERE compte_id = %s ORDER BY releve_le DESC LIMIT 1""",
        [compte_id],
    ).fetchone()
    if dernier != profil:
        db.execute(
            """INSERT INTO historique_profils (compte_id, releve_le, username, nom, biographie, lien_externe, categorie, verifie, professionnel)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [compte_id, instant, *profil.values()],
        )
    db.execute(
        """UPDATE comptes_instagram SET biographie = %s, lien_externe = %s, categorie = %s, verifie = %s, professionnel = %s
           WHERE id = %s""",
        [profil["biographie"], profil["lien_externe"], profil["categorie"], profil["verifie"], profil["professionnel"], compte_id],
    )


def type_publication(media) -> str:
    if media.media_type == 2:
        return "reel" if media.product_type == "clips" else "video"
    return {1: "photo", 8: "carrousel"}.get(media.media_type, "autre")


def _url_miniature(media) -> str | None:
    if media.thumbnail_url:
        return str(media.thumbnail_url)
    if media.resources and media.resources[0].thumbnail_url:
        return str(media.resources[0].thumbnail_url)
    return None


def noter_erreur(username: str, erreur: str | None) -> None:
    """Note (ou efface, si None) l'erreur du dernier relevé d'un compte."""
    with connexion_db() as db:
        db.execute(
            "UPDATE comptes_instagram SET derniere_erreur = %s, derniere_erreur_le = %s WHERE username = %s",
            [erreur, maintenant() if erreur else None, username],
        )


def relever_compte(cl: Client, username: str, nb_publications: int = 30, ctx: Contexte | None = None) -> dict:
    """Relève un compte Instagram suivi (visible par `ctx`) : abonnés, photo, publications."""
    with connexion_db() as db:
        compte = trouver_compte(db, username, ctx)
    if compte["demo"]:
        raise ValueError(f"@{compte['username']} est un compte de démonstration : pas de relevé Instagram")
    try:
        return _relever(cl, compte, nb_publications)
    except ERREURS_BLOQUANTES:
        raise
    except Exception as e:
        noter_erreur(compte["username"], f"{type(e).__name__}: {e}"[:300])
        raise


def _nom_libre(db, compte: dict, user) -> str:
    """Le nom d'utilisateur à garder après un relevé (le compte a pu changer de nom sur Instagram).

    Si un AUTRE compte de la base porte déjà ce nom :
    - c'est un autre compte Instagram (il a quitté ce nom) : il prend « nom~id » jusqu'à son prochain relevé ;
    - c'est le même compte Instagram en double : on garde l'ancien nom et on prévient (doublon à retirer).
    """
    from Services import journal

    if user.username == compte["username"]:
        return user.username
    autre = db.execute("SELECT id, user_id FROM comptes_instagram WHERE username = %s AND id <> %s",
                       [user.username, compte["id"]]).fetchone()
    if autre is None:
        return user.username
    if autre["user_id"] == str(user.pk):
        journal.noter("avertissement", "releve", f"@{compte['username']} et @{user.username} sont le même compte Instagram "
                      "(suivi deux fois) : retire l'un des deux")
        return compte["username"]
    db.execute("UPDATE comptes_instagram SET username = %s WHERE id = %s", [f"{user.username}~{autre['id']}", autre["id"]])
    journal.noter("info", "releve", f"@{compte['username']} s'appelle maintenant @{user.username} ; l'ancien compte de ce nom "
                  f"devient @{user.username}~{autre['id']} jusqu'à son prochain relevé")
    return user.username


def _lire_creation(cl: Client, compte: dict, user_pk) -> None:
    """Date de création du compte Instagram (« À propos de ce compte », ex. « mars 2019 »), lue une seule fois.
    Si Instagram ne la donne pas, on réessaie au plus une fois par semaine. Une erreur ne fait pas rater le relevé."""
    if compte.get("cree_le"):
        return
    essai = compte.get("cree_le_essai")
    if essai and maintenant() - essai < timedelta(days=7):
        return
    with connexion_db() as db:  # essai noté avant l'appel : un blocage ne le fait pas retenter à chaque relevé
        db.execute("UPDATE comptes_instagram SET cree_le_essai = now() WHERE id = %s", [compte["id"]])
    try:
        date = _date_en_francais((cl.user_about_v1(str(user_pk)).date or "").strip()) or None
    except Exception:  # y compris un freinage d'Instagram : le relevé, lui, est déjà fait
        return
    if date:
        with connexion_db() as db:
            db.execute("UPDATE comptes_instagram SET cree_le = %s WHERE id = %s", [date, compte["id"]])


_MOIS = {"january": "janvier", "february": "février", "march": "mars", "april": "avril", "may": "mai", "june": "juin",
         "july": "juillet", "august": "août", "september": "septembre", "october": "octobre", "november": "novembre",
         "december": "décembre"}


def _date_en_francais(texte: str) -> str:
    """« March 2019 » (Instagram répond en anglais) -> « mars 2019 »."""
    mots = texte.split()
    return " ".join(_MOIS.get(m.lower(), m) for m in mots)


def _enregistrer_media(db, compte_id: int, m, instant, jour, ancienne: dict | None, miniature: str | None,
                       url_miniature: str | None, instantane: bool = True) -> int | None:
    """Écrit une publication relevée (chiffres, détails, instantané, relevé du jour). Renvoie ses vues."""
    type_ = type_publication(m)
    vues = (m.play_count or m.view_count or None) if type_ in ("reel", "video") else None
    db.execute(
        """INSERT INTO publications
               (pk, compte_id, code, type, publie_le, legende, likes, commentaires, vues, maj_le, miniature, miniature_url)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (pk) DO UPDATE SET
               legende = EXCLUDED.legende, likes = EXCLUDED.likes, commentaires = EXCLUDED.commentaires,
               vues = EXCLUDED.vues, maj_le = EXCLUDED.maj_le,
               miniature = COALESCE(EXCLUDED.miniature, publications.miniature),
               miniature_url = COALESCE(EXCLUDED.miniature_url, publications.miniature_url)""",
        [str(m.pk), compte_id, m.code, type_, m.taken_at, m.caption_text,
         m.like_count, m.comment_count, vues, instant, miniature, url_miniature],
    )
    # Détails pour l'analyse (hashtags, mentions, durée, musique...) et ancienne légende si elle a changé
    if ancienne and (ancienne["legende"] or "") != (m.caption_text or ""):
        db.execute("INSERT INTO historique_legendes (pk, remplace_le, legende) VALUES (%s, %s, %s)",
                   [str(m.pk), instant, ancienne["legende"]])
    d = details_publication(m)
    db.execute(
        f"""UPDATE publications SET {", ".join(f"{k} = %s" for k in d)},
                   premier_vu_le = coalesce(premier_vu_le, %s) WHERE pk = %s""",
        [*d.values(), instant, str(m.pk)],
    )
    if instantane:
        db.execute(
            """INSERT INTO instantanes_publications (pk, releve_le, age_minutes, likes, commentaires, vues)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            [str(m.pk), instant, max(0, int((instant - m.taken_at).total_seconds() // 60)),
             m.like_count, m.comment_count, vues],
        )
    db.execute(
        """INSERT INTO releves_publications (pk, jour, likes, commentaires, vues)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (pk, jour) DO UPDATE SET
               likes = EXCLUDED.likes, commentaires = EXCLUDED.commentaires, vues = EXCLUDED.vues""",
        [str(m.pk), jour, m.like_count, m.comment_count, vues],
    )
    return vues


def lire_publication(cl: Client, code_ou_pk: str):
    """Une publication Instagram (1 requête) à partir de son code (lien) ou de son identifiant."""
    pk = str(code_ou_pk)
    if not pk.isdigit():
        pk = str(cl.media_pk_from_code(pk))
    return cl.media_info(pk, use_cache=False)


def relever_publication(cl: Client, pk: str, compte_id: int) -> dict:
    """Relevé d'UNE publication (pub suivie) : 1 requête au lieu du compte entier. Renvoie {vues, likes, age_minutes}."""
    m = lire_publication(cl, pk)
    instant = maintenant()
    url_miniature = _url_miniature(m)
    with connexion_db() as db:
        a_miniature = db.execute("SELECT miniature IS NOT NULL AS a FROM publications WHERE pk = %s", [str(m.pk)]).fetchone()
    image = None if (a_miniature and a_miniature["a"]) else telecharger_image(url_miniature)  # hors transaction
    with connexion_db() as db:
        ancienne = db.execute("SELECT pk, legende, miniature FROM publications WHERE pk = %s", [str(m.pk)]).fetchone()
        miniature = None
        if not (ancienne and ancienne["miniature"]):
            miniature = ranger_image(db, f"post-{m.pk}", image)
        vues = _enregistrer_media(db, compte_id, m, instant, jour_local(instant), ancienne, miniature, url_miniature)
    return {"vues": vues, "likes": m.like_count, "commentaires": m.comment_count,
            "age_minutes": max(0, int((instant - m.taken_at).total_seconds() // 60))}


def _relever(cl: Client, compte: dict, nb_publications: int) -> dict:
    # Par l'identifiant si on l'a : ça marche même si le compte change de nom
    if compte["user_id"]:
        user = cl.user_info(compte["user_id"], use_cache=False)
    else:
        user = cl.user_info_by_username(compte["username"], use_cache=False)

    premier = compte["dernier_releve"] is None
    if not premier:
        # Un compte qui publie beaucoup : on relit toute sa dernière semaine (vues à jour, miniatures du top)
        with connexion_db() as db:
            semaine = db.execute(
                "SELECT count(*) AS n FROM publications WHERE compte_id = %s AND publie_le > now() - interval '8 days'",
                [compte["id"]],
            ).fetchone()["n"]
        nb_publications = min(max(nb_publications, semaine + 5), reglages.lire("premier_releve_max"))
        # Réglage « Relire les publications pendant N jours » : les plus vieilles gardent leurs derniers chiffres
        with connexion_db() as db:
            recentes = db.execute(
                "SELECT count(*) AS n FROM publications WHERE compte_id = %s AND publie_le > now() - make_interval(days => %s)",
                [compte["id"], int(reglages.lire("relire_jours"))],
            ).fetchone()["n"]
        nb_publications = max(3, min(nb_publications, recentes + 3))
    medias, erreur_publications = [], None
    try:
        medias = cl.user_medias(user.pk, reglages.lire("premier_releve_max") if premier else nb_publications)
    except ERREURS_BLOQUANTES:
        raise
    except Exception as e:  # compte privé non suivi, publications masquées...
        erreur_publications = f"{type(e).__name__}: {e}"

    # Stories en ligne (elles restent 24 h). Une erreur ici ne fait pas rater le relevé.
    stories = None
    if not user.is_private:
        try:
            stories = cl.user_stories(user.pk)
        except ERREURS_BLOQUANTES:
            raise
        except Exception:
            stories = None

    instant = maintenant()
    jour = jour_local(instant)

    # Images téléchargées AVANT d'ouvrir la transaction (jusqu'à 150 miniatures : la base n'attend pas Instagram)
    with connexion_db() as db:
        deja = {r["pk"] for r in db.execute(
            "SELECT pk FROM publications WHERE compte_id = %s AND miniature IS NOT NULL", [compte["id"]]).fetchall()}
    image_profil = telecharger_image(str(user.profile_pic_url_hd or user.profile_pic_url or "") or None)
    limite_instantanes = instant - timedelta(days=INSTANTANES_JOURS)
    recents = sorted(medias, key=lambda m: m.taken_at, reverse=True)
    limite_semaine = instant - timedelta(days=MINIATURES_JOURS)
    miniatures: dict[str, tuple[str, bytes] | None] = {}
    for rang, m in enumerate(recents):
        if (str(m.pk) not in deja and len(miniatures) < MINIATURES_PLAFOND
                and (rang < MINIATURES_MAX or m.taken_at >= limite_semaine)):
            miniatures[str(m.pk)] = telecharger_image(_url_miniature(m))

    with connexion_db() as db:
        photo = ranger_image(db, f"profil-{compte['id']}", image_profil)
        nom = _nom_libre(db, compte, user)
        db.execute(
            """UPDATE comptes_instagram SET username = %s, user_id = %s, nom = %s, prive = %s, dernier_releve = %s,
                      photo = COALESCE(%s, photo), derniere_erreur = NULL, derniere_erreur_le = NULL
               WHERE id = %s""",
            [nom, str(user.pk), user.full_name, user.is_private, instant, photo, compte["id"]],
        )
        db.execute(
            """INSERT INTO releves_comptes (compte_id, jour, releve_le, abonnes, abonnements, publications)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (compte_id, jour) DO UPDATE SET
                   releve_le = EXCLUDED.releve_le, abonnes = EXCLUDED.abonnes,
                   abonnements = EXCLUDED.abonnements, publications = EXCLUDED.publications""",
            [compte["id"], jour, instant, user.follower_count, user.following_count, user.media_count],
        )
        db.execute(
            """INSERT INTO instantanes_comptes (compte_id, releve_le, abonnes, abonnements, publications)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            [compte["id"], instant, user.follower_count, user.following_count, user.media_count],
        )
        _noter_profil(db, compte["id"], user, instant)
        connues = {
            r["pk"]: r for r in db.execute(
                "SELECT pk, legende, miniature FROM publications WHERE compte_id = %s", [compte["id"]]
            ).fetchall()
        }
        for m in recents:
            miniature = ranger_image(db, f"post-{m.pk}", miniatures[str(m.pk)]) if str(m.pk) in miniatures else None
            _enregistrer_media(db, compte["id"], m, instant, jour, connues.get(str(m.pk)), miniature, _url_miniature(m),
                               instantane=m.taken_at >= limite_instantanes)

        if stories is not None:
            _noter_stories(db, compte["id"], stories, instant)

    _lire_creation(cl, compte, user.pk)  # après le relevé : ne le fait jamais rater

    return {
        "username": user.username,
        "abonnes": user.follower_count,
        "publications_lues": len(medias),
        "erreur_publications": erreur_publications,
        "stories": None if stories is None else len(stories),
    }


def _noter_stories(db, compte_id: int, stories: list, instant) -> None:
    """Garde chaque story vue (historique) et l'état du compte : combien en ligne, la plus récente."""
    from datetime import timedelta

    en_ligne = [s for s in stories if s.taken_at and s.taken_at > instant - timedelta(hours=24)]
    for s in stories:
        if not s.taken_at:
            continue
        db.execute(
            """INSERT INTO stories (pk, compte_id, publie_le, type, duree_video, liens, mentions, premier_vu_le)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (pk) DO NOTHING""",
            [str(s.pk), compte_id, s.taken_at, "video" if s.media_type == 2 else "photo", s.video_duration or None,
             len(s.links or []), len(s.mentions or []), instant],
        )
    plus_recente = max((s.taken_at for s in stories if s.taken_at), default=None)
    db.execute(
        """UPDATE comptes_instagram SET stories_actives = %s, stories_le = %s,
                  derniere_story = greatest(derniere_story, %s::timestamptz) WHERE id = %s""",
        [len(en_ligne), instant, plus_recente, compte_id],
    )


def relever_tous(
    cl: Client,
    nb_publications: int = 30,
    pause: tuple[float, float] | None = None,
    ctx: Contexte | None = None,
) -> list[dict]:
    """Relève tous les comptes suivis visibles par `ctx` (tous si None), avec une pause entre chaque.

    Une erreur sur un compte n'arrête pas les autres, sauf si c'est la session
    elle-même qui a un problème (déconnectée, vérification demandée, trop de requêtes).
    """
    pause = pause or tuple(reglages.lire("pause_entre_comptes"))
    resultats = []
    comptes = comptes_a_relever(ctx)
    for i, username in enumerate(comptes):
        try:
            resultats.append(relever_compte(cl, username, nb_publications))
        except ERREURS_BLOQUANTES:
            raise
        except Exception as e:
            resultats.append({"username": username, "erreur": f"{type(e).__name__}: {e}"})
        if i < len(comptes) - 1:
            time.sleep(random.uniform(*pause))
    return resultats
