"""Relais local HTTP -> SOCKS5 (avec identifiant et mot de passe).

Chrome (Playwright) ne sait pas utiliser un proxy SOCKS5 qui demande un mot de passe.
On ouvre donc, sur ce PC seulement (127.0.0.1, port choisi au hasard), un petit proxy HTTP
qui fait suivre chaque connexion au proxy SOCKS5 avec ses identifiants. Chrome passe par lui.

- Protégé : il demande un identifiant/mot de passe tiré au hasard (que seul le site connaît, et donne à
  Chrome), donc les autres programmes du PC ne peuvent pas se servir du proxy payant à sa place.
- Un relais par proxy (hôte + port + identifiant). Si le mot de passe du proxy change, l'ancien relais est fermé.
"""

import base64
import secrets
import select
import socket
import socketserver
import threading

import socks

_verrou = threading.Lock()
# (hôte, port, identifiant) -> {"mot_de_passe", "serveur", "port", "acces"}
_relais: dict[tuple, dict] = {}
UTILISATEUR = "relais"


def _relayer(a: socket.socket, b: socket.socket) -> None:
    try:
        while True:
            lisibles, _, erreurs = select.select([a, b], [], [a, b], 300)
            if erreurs or not lisibles:
                return
            for x in lisibles:
                donnees = x.recv(65536)
                if not donnees:
                    return
                (b if x is a else a).sendall(donnees)
    except OSError:
        return
    finally:
        for x in (a, b):
            try:
                x.close()
            except OSError:
                pass


def _autorise(entete: bytes, acces: str) -> bool:
    attendu = "Basic " + base64.b64encode(f"{UTILISATEUR}:{acces}".encode()).decode()
    for ligne in entete.split(b"\r\n")[1:]:
        nom, _, valeur = ligne.decode("latin-1").partition(":")
        if nom.strip().lower() == "proxy-authorization":
            return secrets.compare_digest(valeur.strip(), attendu)
    return False


def _fermer(r: dict) -> None:
    serveur = r["serveur"]
    threading.Thread(target=lambda: (serveur.shutdown(), serveur.server_close()), daemon=True).start()


def relais(hote: str, port: int, identifiant: str | None, mot_de_passe: str | None) -> dict:
    """Le proxy à donner à Chrome : {"server": "http://127.0.0.1:<port>", "username", "password"}."""
    cle = (hote, port, identifiant)
    with _verrou:
        r = _relais.get(cle)
        if r and r["mot_de_passe"] == mot_de_passe:
            return {"server": f"http://127.0.0.1:{r['port']}", "username": UTILISATEUR, "password": r["acces"]}
        if r:  # mot de passe changé : l'ancien relais s'arrête
            _fermer(r)
        acces = secrets.token_urlsafe(24)

        class Gestion(socketserver.BaseRequestHandler):
            def handle(self):
                client = self.request
                entete = b""
                while b"\r\n\r\n" not in entete:
                    morceau = client.recv(4096)
                    if not morceau or len(entete) > 65536:
                        return
                    entete += morceau
                if not _autorise(entete, acces):
                    client.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                                   b"Proxy-Authenticate: Basic realm=\"relais\"\r\nContent-Length: 0\r\n\r\n")
                    return
                premiere = entete.split(b"\r\n", 1)[0].decode("latin-1")
                parties = premiere.split(" ")
                if len(parties) < 2 or parties[0].upper() != "CONNECT":
                    client.sendall(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\n\r\n")
                    return
                cible_hote, _, cible_port = parties[1].rpartition(":")
                distant = socks.socksocket()
                distant.set_proxy(socks.SOCKS5, hote, port, rdns=True, username=identifiant, password=mot_de_passe)
                distant.settimeout(30)
                try:
                    distant.connect((cible_hote.strip("[]"), int(cible_port)))
                except Exception:
                    client.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
                    distant.close()
                    return
                distant.settimeout(None)
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                reste = entete.split(b"\r\n\r\n", 1)[1]
                if reste:
                    distant.sendall(reste)
                _relayer(client, distant)

        serveur = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Gestion)
        serveur.daemon_threads = True
        threading.Thread(target=serveur.serve_forever, daemon=True, name=f"relais-socks-{hote}").start()
        _relais[cle] = {"mot_de_passe": mot_de_passe, "serveur": serveur, "port": serveur.server_address[1], "acces": acces}
        return {"server": f"http://127.0.0.1:{_relais[cle]['port']}", "username": UTILISATEUR, "password": acces}
