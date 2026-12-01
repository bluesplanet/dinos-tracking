// Version du site et licences des logiciels utilisés (affichées dans Paramètres > À propos).
// Les licences sont relevées dans backend/requirements.txt et frontend/package.json (voir LICENCES-TIERCES.md).
export const VERSION_SITE = "1.3.2"
export const DATE_VERSION = "1er décembre 2026"

export type Licence = [nom: string, version: string, licence: string, role: string]

export const LICENCES_INTERFACE: Licence[] = [
  ["React, React DOM", "19.3.1", "MIT", "Interface"],
  ["Radix UI", "1.8.1", "MIT", "Composants (menus, fenêtres)"],
  ["shadcn/ui", "4.23.0", "MIT", "Composants"],
  ["Tailwind CSS", "4.3.5", "MIT", "Styles"],
  ["tw-animate-css", "1.4.0", "MIT", "Animations"],
  ["Recharts", "3.8.0", "MIT", "Graphiques"],
  ["d3 (via Recharts)", "3.x", "ISC", "Calculs des graphiques"],
  ["lucide-react", "1.78.0", "ISC", "Icônes"],
  ["sonner", "2.0.8", "MIT", "Messages"],
  ["next-themes", "0.4.6", "MIT", "Thème clair / sombre"],
  ["class-variance-authority", "0.7.1", "Apache-2.0", "Styles des composants"],
  ["Geist (police)", "5.3.0", "OFL-1.1", "Police d'écriture"],
]

export const LICENCES_SERVEUR: Licence[] = [
  ["FastAPI", "0.165.0", "MIT", "Serveur web"],
  ["Starlette", "1.10.0", "BSD-3-Clause", "Serveur web"],
  ["Uvicorn", "0.54.0", "BSD-3-Clause", "Serveur web"],
  ["Pydantic", "2.14.4", "MIT", "Contrôle des données"],
  ["psycopg, psycopg-pool", "3.3.9", "LGPL-3.0", "Accès à PostgreSQL"],
  ["instagrapi", "3.2.19", "MIT", "Relevés Instagram"],
  ["Playwright", "1.65.2", "Apache-2.0", "Navigateur des relecteurs"],
  ["cryptography", "50.0.2", "Apache-2.0 ou BSD-3-Clause", "Chiffrement des secrets"],
  ["pycryptodomex", "3.24.2", "BSD-2-Clause, domaine public", "Chiffrement"],
  ["Pillow", "13.0.0", "MIT-CMU", "Images"],
  ["requests, urllib3", "2.34.2", "Apache-2.0, MIT", "Appels web"],
  ["httpx, httpcore", "0.28.1", "BSD-3-Clause", "Appels web"],
  ["curl_cffi", "0.17.0", "MIT", "Appels web"],
  ["websockets", "17.4", "BSD-3-Clause", "Temps réel"],
  ["PySocks, socksio", "1.7.1", "BSD-3-Clause, MIT", "Proxys"],
  ["python-dotenv", "1.2.4", "BSD-3-Clause", "Réglages"],
  ["certifi", "2026.11.20", "MPL-2.0", "Certificats HTTPS"],
  ["tzdata", "2026.6", "Apache-2.0", "Fuseaux horaires"],
  ["Autres (anyio, click, idna, h11...)", "", "MIT, BSD, PSF-2.0", "Dépendances"],
]

export const LICENCES_HEBERGEMENT: Licence[] = [
  ["PostgreSQL", "18", "PostgreSQL License", "Base de données"],
  ["Caddy", "2", "Apache-2.0", "HTTPS"],
  ["Chromium (via Playwright)", "", "BSD-3-Clause et autres", "Navigateur des relecteurs"],
  ["Python", "3.12", "PSF-2.0", "Langage du serveur"],
]
