"""Récupère le cookie 'sessionid' d'Instagram tout seul, via un vrai navigateur.

Chaque compte Instagram a son propre profil Chrome (navigateur_profils/<compte>/),
séparé de ton Chrome habituel. Instagram accepte la connexion parce que c'est un
vrai Chrome (les connexions par script sont refusées).

Ordre des essais :
1. Sans fenêtre, le profil est encore connecté      -> on lit le cookie.
2. Sans fenêtre, on tape nom + mot de passe (+ code 2FA si IG_TOTP_SEED est donné).
3. Si Instagram demande autre chose ("Est-ce bien vous ?", code par SMS/email...) :
   - depuis le site (comptes relecteurs) : le code est demandé sur le site (fournir_code),
     ou le propriétaire touche « C'était moi » dans son app ; pas de fenêtre ;
   - en ligne de commande : une fenêtre s'ouvre, pré-remplie, pour finir à la main.

Chaque compte peut passer par son propre proxy (même IP pour le navigateur et les relevés).

Ne partage pas navigateur_profils/ : il contient les sessions.
"""

import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from instagrapi import Client
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

DOSSIER_PROFILS = Path(__file__).resolve().parent / "navigateur_profils"
URL = "https://www.instagram.com/"
URL_LOGIN = URL + "accounts/login/"

CHAMP_IDENTIFIANT = 'input[name="email"], input[name="username"]'
CHAMP_MOT_DE_PASSE = 'input[name="pass"], input[name="password"]'
CHAMP_CODE_2FA = ('input[name="verificationCode"], input[autocomplete="one-time-code"], '
                  'input[inputmode="numeric"], input[name="code"], input[type="tel"], input[aria-label*="code" i]')
# Page « Approuvez sur un autre appareil » : avec une clé 2FA, on passe par l'application d'authentification
AUTRE_FACON = re.compile(r"essayer d.une autre (fa[cç]on|mani[eè]re)|try another way", re.I)
APP_AUTHENTIFICATION = re.compile(r"application d.authentification|authentication app", re.I)
CONTINUER = re.compile(r"^\s*(continuer|continue|suivant|next)\s*$", re.I)
APPROBATION = re.compile(r"approuv|autre appareil|another device|approve", re.I)
CODE_PAR = re.compile(r"e-?mail|sms|texto|whatsapp|message", re.I)  # recevoir un code (pas l'application)
ENVOYER_CODE = re.compile(r"envoyer le code|send (security )?code|obtenir un code|get code", re.I)
REFUS_COOKIES = re.compile(r"refuser|decline|only allow essential|cookies essentiels", re.I)
ERREUR_IDENTIFIANTS = re.compile(r"incorrect", re.I)


class IdentifiantsRefuses(Exception):
    """Instagram dit que le nom ou le mot de passe est faux : on n'insiste pas."""


def _proxy_chrome(proxy: dict) -> dict:
    """Chrome ne gère pas le SOCKS5 avec mot de passe : il passe alors par un relais local."""
    if proxy["server"].startswith("socks5") and proxy.get("username"):
        try:
            from .pont_socks import relais
        except ImportError:
            from pont_socks import relais
        hote, _, port = proxy["server"].split("://", 1)[1].rpartition(":")
        return relais(hote, int(port), proxy["username"], proxy.get("password"))  # avec son propre mot de passe
    return proxy


def _ouvrir(p, compte: str, headless: bool, proxy: dict | None = None):
    """Ouvre le profil du compte avec Chrome, sinon Edge, sinon le Chromium de Playwright
    (serveur Linux / Docker : `python -m playwright install --with-deps chromium`)."""
    profil = DOSSIER_PROFILS / compte
    options = {"proxy": _proxy_chrome(proxy)} if proxy else {}
    for channel in ("chrome", "msedge", None):
        try:
            return p.chromium.launch_persistent_context(
                str(profil), channel=channel, headless=headless, locale="fr-FR", **options
            )
        except PlaywrightError:
            continue
    raise RuntimeError("Impossible d'ouvrir Chrome, Edge ou Chromium (python -m playwright install chromium)")


def _lire_sessionid(context, exclure: str | None) -> str | None:
    for cookie in context.cookies(URL):
        if cookie["name"] == "sessionid" and cookie["value"] and cookie["value"] != exclure:
            return cookie["value"]
    return None


def _refuser_cookies(page) -> None:
    try:
        page.get_by_role("button", name=REFUS_COOKIES).first.click(timeout=3000)
    except PlaywrightError:
        pass  # pas de bandeau cookies


def _journal(page, identifiant: str) -> None:
    """Note dans le journal du serveur la page où en est la connexion (sans aucun secret)."""
    try:
        from urllib.parse import urlparse

        titre = page.locator("h1, h2").first.inner_text(timeout=500).strip().replace("\n", " ")[:80]
    except Exception:
        titre = ""
    try:
        champs = page.evaluate("""() => [...document.querySelectorAll('input')].map(i =>
            [i.name, i.type, i.inputMode, i.autocomplete, i.getAttribute('aria-label')].join('/'))""")
        boutons = page.evaluate("""() => [...document.querySelectorAll('button, [role=button]')]
            .map(b => (b.innerText || b.getAttribute('aria-label') || '').trim().slice(0, 30)).filter(Boolean)""")
    except Exception:
        champs, boutons = [], []
    boutons = [re.sub(r"\S*@\S*|[+\d][\d\s*.\-]{4,}", "***", b) for b in boutons]  # e-mail / téléphone masqués
    titre = re.sub(r"\S*@\S*|[+\d][\d\s*.\-]{4,}", "***", titre)
    print(f"Connexion @{identifiant} : {urlparse(page.url).path} « {titre} » champs={champs} boutons={boutons}", flush=True)


def _demande_approbation(page) -> bool:
    if "auth_platform" in page.url:
        return True
    try:
        return bool(page.get_by_text(APPROBATION).count())
    except PlaywrightError:
        return False


def _cliquer(page, motif, delai: int = 2500) -> bool:
    for cible in (page.get_by_role("button", name=motif), page.get_by_role("radio", name=motif),
                  page.get_by_role("link", name=motif), page.get_by_text(motif)):
        try:
            cible.first.click(timeout=delai)
            return True
        except PlaywrightError:
            continue
    return False


def _champ_code(page):
    """La case du code de vérification. Elle n'a parfois ni nom ni étiquette : sur la page du code 2FA, n'importe quel
    champ texte ; sur les pages auth_platform, seulement un champ fait pour un code (chiffres, 6 à 8 caractères)."""
    champ = page.locator(CHAMP_CODE_2FA)
    if champ.count():
        return champ
    if "two_step_verification" in page.url:
        return page.locator('input[type="text"], input[type="tel"], input[type="number"]')
    if "auth_platform" in page.url:
        return page.locator('input[inputmode="numeric"], input[type="tel"], input[type="number"], '
                            'input[maxlength="6"], input[maxlength="8"]')
    return champ


def _choisir_application_authentification(page) -> None:
    if _cliquer(page, AUTRE_FACON):
        page.wait_for_timeout(2000)
    if _cliquer(page, APP_AUTHENTIFICATION):
        page.wait_for_timeout(1000)
        _cliquer(page, CONTINUER, delai=1500)
        page.wait_for_timeout(2000)


def _choisir_code_recu(page, identifiant: str) -> None:
    """« Vérifiez vos notifications sur un autre appareil » sans clé 2FA : on demande plutôt un code (e-mail, SMS)."""
    if _cliquer(page, AUTRE_FACON):
        page.wait_for_timeout(2500)
        _journal(page, identifiant)  # note les choix proposés par Instagram
    choisi = False
    for cible in (page.get_by_role("radio", name=CODE_PAR), page.get_by_role("button", name=CODE_PAR)):
        try:  # seulement une option ou un bouton, jamais un texte d'explication
            cible.first.click(timeout=2500)
            choisi = True
            break
        except PlaywrightError:
            continue
    if choisi:
        page.wait_for_timeout(1000)
        _cliquer(page, CONTINUER, delai=1500)
        page.wait_for_timeout(2500)
        try:
            page.get_by_role("button", name=ENVOYER_CODE).first.click(timeout=1500)
        except PlaywrightError:
            pass


def _choisir_moyen(page, identifiant: str) -> None:
    """« Choisissez un moyen de confirmer qu'il s'agit de vous » : on coche l'e-mail (sinon le 1er choix) et on continue.
    Le code reçu est ensuite tapé sur le site."""
    options = page.get_by_role("radio")
    n = options.count()
    if not n:
        return
    choix = 0
    for k in range(n):
        try:
            texte = options.nth(k).evaluate("e => (e.closest('label') || e.parentElement || e).innerText || ''")
        except PlaywrightError:
            texte = ""
        if "@" in texte or re.search(r"e-?mail", texte, re.I):
            choix = k
            break
    print(f"Connexion @{identifiant} : {n} moyen(s) de vérification proposé(s), choix n°{choix + 1}", flush=True)
    try:
        options.nth(choix).check(force=True, timeout=2000)
    except PlaywrightError:
        try:
            options.nth(choix).click(force=True, timeout=2000)
        except PlaywrightError:
            pass
    page.wait_for_timeout(800)
    if not _cliquer(page, CONTINUER, delai=2000):
        page.keyboard.press("Enter")
    page.wait_for_timeout(2500)


def _connexion(page, context, identifiant, mot_de_passe, totp_seed, exclure, delai,
               fournir_code: Callable[[], str | None] | None = None) -> str | None:
    """Tape les identifiants puis attend le cookie. Renvoie None si pas connecté à temps."""
    page.goto(URL_LOGIN, wait_until="domcontentloaded")
    _refuser_cookies(page)
    sessionid = _lire_sessionid(context, exclure)
    if sessionid:
        return sessionid

    if mot_de_passe:
        champ = page.locator(CHAMP_IDENTIFIANT).first
        champ.wait_for(timeout=20000)
        champ.fill(identifiant)
        page.locator(CHAMP_MOT_DE_PASSE).first.fill(mot_de_passe)
        page.keyboard.press("Enter")

    code_envoye = False
    code_le = 0.0
    code_manuel_le = 0.0
    envoi_demande = False
    autre_facon_le = 0.0
    autre_facon_essais = 0
    journal_le = 0.0
    choix_le = 0.0
    choix_essais = 0
    debut = time.monotonic()
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if time.monotonic() - journal_le > 15:
            _journal(page, identifiant)
            journal_le = time.monotonic()
        sessionid = _lire_sessionid(context, exclure)
        if sessionid:
            page.wait_for_timeout(2000)  # laisse Instagram finir d'écrire ses cookies
            return sessionid

        # Vraie page de connexion (pas /accounts/login/two_step_verification, la page du code 2FA)
        sur_page_login = urlparse(page.url).path.rstrip("/") == "/accounts/login"
        if sur_page_login and page.get_by_text(ERREUR_IDENTIFIANTS).count():
            raise IdentifiantsRefuses(
                f"Instagram refuse le nom ou le mot de passe de {identifiant}. Vérifie que c'est "
                "le nom d'utilisateur (@...) et pas le nom affiché sur le profil."
            )

        champ_code = _champ_code(page)
        if code_envoye and champ_code.count() and time.monotonic() - code_le > 35:
            code_envoye = False  # code refusé ou expiré : on en tape un nouveau
        if totp_seed and not code_envoye and not sur_page_login and champ_code.count():
            champ_code.first.fill(Client.totp_generate_code(totp_seed))
            if not _cliquer(page, CONTINUER, delai=1500):
                page.keyboard.press("Enter")
            code_envoye = True
            code_le = time.monotonic()
        elif ("challengepicker" in page.url and choix_essais < 3 and time.monotonic() - choix_le > 15
              and (not totp_seed or autre_facon_essais >= 3)):
            # « Choisissez un moyen de confirmer qu'il s'agit de vous » (sans clé 2FA) : e-mail, puis code tapé sur le site
            choix_le = time.monotonic()
            choix_essais += 1
            _choisir_moyen(page, identifiant)
        elif (totp_seed and not sur_page_login and not champ_code.count() and autre_facon_essais < 3
              and time.monotonic() - autre_facon_le > 12 and _demande_approbation(page)):
            # « Approuvez sur un autre appareil » -> « Essayer d'une autre façon » -> application d'authentification
            autre_facon_le = time.monotonic()
            autre_facon_essais += 1
            _choisir_application_authentification(page)
        elif fournir_code and not sur_page_login:
            # Vérification d'Instagram : on demande d'abord l'envoi du code, puis on attend
            # que quelqu'un le tape sur le site (ou touche « C'était moi » dans l'app).
            if not envoi_demande:
                try:
                    page.get_by_role("button", name=ENVOYER_CODE).first.click(timeout=1500)
                except PlaywrightError:
                    pass
                envoi_demande = True
            # Pas de validation dans l'app après 25 s : on passe à un code reçu par e-mail / SMS
            if (not champ_code.count() and autre_facon_essais < 3 and time.monotonic() - debut > 25
                    and time.monotonic() - autre_facon_le > 20 and _demande_approbation(page)):
                autre_facon_le = time.monotonic()
                autre_facon_essais += 1
                _choisir_code_recu(page, identifiant)
                champ_code = _champ_code(page)
            if champ_code.count() and time.monotonic() - code_manuel_le > 15:
                code = fournir_code()
                if code:
                    champ_code.first.fill(code)
                    if not _cliquer(page, CONTINUER, delai=1500):
                        page.keyboard.press("Enter")
                    code_manuel_le = time.monotonic()

        time.sleep(1)
    return None


def recuperer_sessionid(
    identifiant: str,
    mot_de_passe: str | None = None,
    totp_seed: str | None = None,
    exclure: str | None = None,
    attente_max: int = 300,
    proxy: dict | None = None,
    fournir_code: Callable[[], str | None] | None = None,
) -> str:
    """Renvoie un sessionid valide pour le compte Instagram donné.

    exclure : un sessionid déjà connu comme mort, à ne pas renvoyer.
    attente_max : secondes laissées pour finir la connexion (code, « C'était moi »...).
    proxy : {"server": "http://hote:port", "username": ..., "password": ...} ou None.
    fournir_code : si donné (site), pas de fenêtre : on attend un code tapé sur le site.
    """
    with sync_playwright() as p:
        # 1 + 2. Sans fenêtre : profil déjà connecté, ou connexion automatique
        context = _ouvrir(p, identifiant, headless=True, proxy=proxy)
        try:
            page = context.new_page()
            sessionid = _connexion(page, context, identifiant, mot_de_passe, totp_seed,
                                   exclure, delai=attente_max if fournir_code else 45,
                                   fournir_code=fournir_code)
        finally:
            context.close()
        if sessionid:
            print(f"Session récupérée automatiquement pour @{identifiant}")
            return sessionid
        if fournir_code:
            raise TimeoutError(f"Pas de connexion à Instagram pour @{identifiant} : aucun code reçu à temps")

        # 3. Instagram demande une vérification : fenêtre visible pour le propriétaire
        print(f"Instagram demande une vérification pour @{identifiant}. Une fenêtre s'ouvre : "
              f"termine la connexion dedans (tu as {attente_max // 60} min).")
        context = _ouvrir(p, identifiant, headless=False, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            sessionid = _connexion(page, context, identifiant, mot_de_passe, totp_seed,
                                   exclure, delai=attente_max)
        except PlaywrightError:
            raise RuntimeError("La fenêtre a été fermée avant la connexion") from None
        finally:
            try:
                context.close()
            except PlaywrightError:
                pass
    if not sessionid:
        raise TimeoutError(f"Pas de connexion à Instagram pour @{identifiant} dans le temps imparti")
    print(f"Connexion terminée, session récupérée pour @{identifiant}")
    return sessionid
