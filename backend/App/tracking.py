"""Outil en ligne de commande du tracking Instagram.

À lancer depuis backend/App :
    python tracking.py ajouter nasa --serveur <ID Discord du serveur>   suivre un compte sur un serveur
    python tracking.py retirer nasa --serveur <ID> [--supprimer]        arrêter de le suivre
    python tracking.py liste                     suivis de tous les serveurs

Les serveurs et les rôles se gèrent depuis le site ; cet outil voit tout (pas de rôle).
    python tracking.py relever [nasa] [--nb 30]  collecter (tous les comptes si aucun nom)
    python tracking.py resume nasa [--jours 30]  résumé des stats
    python tracking.py abonnes nasa [--jours 30] abonnés jour par jour
    python tracking.py posts nasa [--du 2026-11-01] [--au 2026-11-23] [--heures 18h-22h]
    python tracking.py parjour nasa [--jours 14] nb de posts par jour
    python tracking.py post <code ou lien>       évolution d'une publication
"""

import argparse
import sys
from datetime import date

from database import connexion_db
from Services import collecte, publications, stats, suivi
from Services.temps import lire_heure


def _nombre(n) -> str:
    return "-" if n is None else f"{n:,}".replace(",", " ")


def _connexion():
    from Core.instagram import connexion
    return connexion()


def _serveur(guild_id: str) -> int:
    with connexion_db() as db:
        sv = db.execute("SELECT id FROM serveurs WHERE guild_id = %s", [guild_id]).fetchone()
    if sv is None:
        raise ValueError(f"Serveur {guild_id} inconnu : ajoute-le d'abord depuis le site (page Serveurs)")
    return sv["id"]


def cmd_ajouter(a):
    c = suivi.ajouter_suivi(_connexion(), a.username, _serveur(a.serveur), proprietaire_id=None)
    print(f"Suivi sur {c['serveur_nom'] or a.serveur} : @{c['username']} ({c['nom']})"
          f"{' - compte privé' if c['prive'] else ''} (sans propriétaire : attribue-le depuis le site)")
    print("Lance 'python tracking.py relever' pour faire le premier relevé.")


def cmd_retirer(a):
    sid = _serveur(a.serveur)
    trouve = [s for s in suivi.lister_suivis(actifs_seulement=False, username=a.username) if s["serveur_id"] == sid]
    if not trouve:
        print(f"@{a.username} n'est pas suivi sur ce serveur")
        return
    suivi.retirer_suivi(trouve[0]["id"], supprimer=a.supprimer)
    print(f"@{a.username} " + ("supprimé de ce serveur" if a.supprimer else "mis en pause sur ce serveur (historique gardé)"))


def cmd_liste(a):
    suivis = suivi.lister_suivis(actifs_seulement=not a.tous)
    if not suivis:
        print("Aucun compte suivi.")
    for s in suivis:
        etat = "" if s["actif"] else " [pause]"
        proprio = s["proprietaire_nom"] or s["proprietaire_username"] or "sans propriétaire"
        print(f"@{s['username']:<28} {s['serveur_nom'] or s['serveur_id']:<20} {proprio:<20} "
              f"dernier relevé : {s['dernier_releve'] or 'jamais'}{etat}")


def cmd_relever(a):
    cl = _connexion()
    if a.username:
        resultats = [collecte.relever_compte(cl, a.username, a.nb)]
    else:
        resultats = collecte.relever_tous(cl, a.nb)
    for r in resultats:
        if "erreur" in r:
            print(f"@{r['username']} : ERREUR {r['erreur']}")
            continue
        ligne = f"@{r['username']} : {_nombre(r['abonnes'])} abonnés, {r['publications_lues']} publications lues"
        if r["erreur_publications"]:
            ligne += f" (publications inaccessibles : {r['erreur_publications']})"
        print(ligne)


def cmd_resume(a):
    r = stats.resume(a.username, a.jours)
    print(f"@{r['username']} sur {r['jours']} jours ({r['jours_de_releve']} jour(s) de relevé)")
    print(f"  Abonnés            : {_nombre(r['abonnes'])}  (gain : {_nombre(r['gain_abonnes'])})")
    print(f"  Abonnements        : {_nombre(r['abonnements'])}")
    print(f"  Publications total : {_nombre(r['publications_total'])}")
    print(f"  Posts sur période  : {r['publications_periode']}  ({r['publications_par_semaine']} / semaine) {r['par_type']}")
    print(f"  Moyennes par post  : {_nombre(r['moyenne_likes'])} likes, {_nombre(r['moyenne_commentaires'])} com., "
          f"{_nombre(r['moyenne_vues_videos'])} vues (vidéos)")
    print(f"  Engagement         : {r['engagement_pourcent'] if r['engagement_pourcent'] is not None else '-'} %")
    if r["derniere_publication"]:
        print(f"  Dernier post       : {r['derniere_publication']:%d/%m/%Y %H:%M}")
    m = r["meilleure_publication"]
    if m:
        print(f"  Meilleur post      : {m['lien']}  ({_nombre(m['likes'])} likes, {_nombre(m['commentaires'])} com.)")


def cmd_abonnes(a):
    lignes = stats.evolution_abonnes(a.username, a.jours)
    if not lignes:
        print("Pas encore de relevé pour ce compte.")
    for l in lignes:
        var = "" if l["variation"] is None else f"  ({l['variation']:+d})"
        print(f"{l['jour']}  {_nombre(l['abonnes']):>12} abonnés{var}")


def cmd_posts(a):
    hd = hf = None
    if a.heures:
        debut, _, fin = a.heures.partition("-")
        if not fin:
            sys.exit("Format des heures : 18h-22h (ou 18:30-22:00)")
        hd, hf = lire_heure(debut), lire_heure(fin)
    du = date.fromisoformat(a.du) if a.du else None
    au = date.fromisoformat(a.au) if a.au else None
    posts = publications.publications(a.username, du, au, hd, hf)
    print(f"{len(posts)} publication(s)")
    for p in posts:
        vues = f", {_nombre(p['vues'])} vues" if p["vues"] is not None else ""
        print(f"{p['publie_le_local']:%d/%m/%Y %H:%M}  {p['type']:<9} "
              f"{_nombre(p['likes'])} likes, {_nombre(p['commentaires'])} com.{vues}  {p['lien']}")


def cmd_parjour(a):
    for jour, n in publications.publications_par_jour(a.username, a.jours).items():
        print(f"{jour}  {'#' * n} {n}")


def cmd_post(a):
    lignes = publications.evolution_publication(a.code)
    if not lignes:
        print("Publication inconnue (elle n'a pas encore été relevée).")
    for l in lignes:
        vues = f", {_nombre(l['vues'])} vues" if l["vues"] is not None else ""
        print(f"{l['jour']}  {_nombre(l['likes'])} likes, {_nombre(l['commentaires'])} com.{vues}")


def main():
    parser = argparse.ArgumentParser(description="Tracking de comptes Instagram")
    sub = parser.add_subparsers(dest="commande", required=True)

    p = sub.add_parser("ajouter", help="suivre un compte sur un serveur"); p.add_argument("username")
    p.add_argument("--serveur", required=True, help="ID Discord du serveur"); p.set_defaults(f=cmd_ajouter)
    p = sub.add_parser("retirer", help="arrêter de suivre un compte sur un serveur"); p.add_argument("username")
    p.add_argument("--serveur", required=True, help="ID Discord du serveur")
    p.add_argument("--supprimer", action="store_true", help="effacer aussi tout l'historique"); p.set_defaults(f=cmd_retirer)
    p = sub.add_parser("liste", help="comptes suivis")
    p.add_argument("--tous", action="store_true", help="inclure les comptes en pause"); p.set_defaults(f=cmd_liste)
    p = sub.add_parser("relever", help="collecter les chiffres sur Instagram"); p.add_argument("username", nargs="?")
    p.add_argument("--nb", type=int, default=30, help="nb de publications à relire (défaut 30)"); p.set_defaults(f=cmd_relever)
    p = sub.add_parser("resume", help="résumé des stats"); p.add_argument("username")
    p.add_argument("--jours", type=int, default=30); p.set_defaults(f=cmd_resume)
    p = sub.add_parser("abonnes", help="abonnés jour par jour"); p.add_argument("username")
    p.add_argument("--jours", type=int, default=30); p.set_defaults(f=cmd_abonnes)
    p = sub.add_parser("posts", help="publications, filtrables par jours et par heures"); p.add_argument("username")
    p.add_argument("--du", help="AAAA-MM-JJ"); p.add_argument("--au", help="AAAA-MM-JJ")
    p.add_argument("--heures", help="plage horaire, ex. 18h-22h ou 22h-2h"); p.set_defaults(f=cmd_posts)
    p = sub.add_parser("parjour", help="nb de posts par jour"); p.add_argument("username")
    p.add_argument("--jours", type=int, default=14); p.set_defaults(f=cmd_parjour)
    p = sub.add_parser("post", help="évolution d'une publication"); p.add_argument("code", help="code ou lien du post")
    p.set_defaults(f=cmd_post)

    args = parser.parse_args()
    try:
        args.f(args)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
