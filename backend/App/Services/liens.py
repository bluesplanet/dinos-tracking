"""Liens Instagram, partout les mêmes (site, Discord, API REST)."""


def lien_publication(code: str, type_: str | None = None) -> str:
    """Les reels s'ouvrent en /reel/, le reste (photos, vidéos, carrousels) en /p/."""
    return f"https://www.instagram.com/{'reel' if type_ == 'reel' else 'p'}/{code}/"


def lien_compte(username: str) -> str:
    return f"https://www.instagram.com/{username}/"
