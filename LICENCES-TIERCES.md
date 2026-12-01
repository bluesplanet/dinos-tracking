# Licences des logiciels tiers — Dinos Tracking 1.3.2

Relevé le 24 novembre 2026 à partir de `backend/requirements.txt` et `frontend/package.json`.
Même liste, en plus court, dans le site : **Paramètres › À propos › Licences** (`frontend/src/lib/apropos.ts`).
À mettre à jour quand une dépendance est ajoutée ou change de version.

Aucune de ces licences n'oblige à publier le code de Dinos Tracking. psycopg (LGPL-3.0) est utilisé comme
bibliothèque, sans modification. La police Geist (OFL-1.1) est livrée telle quelle.

## Serveur (Python)

| Paquet | Version | Licence |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| curl_cffi | 0.17.0 | MIT |
| fastapi | 0.165.0 | MIT |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause |
| instagrapi | 3.2.19 | MIT |
| opentelemetry-api | 1.45.2 | Apache-2.0 |
| pillow | 13.0.0 | MIT-CMU |
| playwright | 1.65.2 | Apache-2.0 |
| psycopg, psycopg-binary | 3.3.9 | LGPL-3.0-only |
| psycopg-pool | 3.3.3 | LGPL-3.0-only |
| pycparser | 3.12 | BSD-3-Clause |
| pycryptodomex | 3.24.2 | BSD-2-Clause, domaine public |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| PySocks | 1.7.1 | BSD-3-Clause |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| requests | 2.34.2 | Apache-2.0 |
| socksio | 1.0.0 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| urllib3 | 2.8.0 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |
| websockets | 17.4 | BSD-3-Clause |

## Interface (JavaScript, livré dans le site)

| Paquet | Version | Licence |
|---|---|---|
| react, react-dom | 19.3.1 | MIT |
| radix-ui (et @radix-ui/*) | 1.8.1 | MIT |
| shadcn | 4.23.0 | MIT |
| recharts | 3.8.0 | MIT |
| d3-* (via recharts) | 3.x | ISC (d3-ease : BSD-3-Clause) |
| victory-vendor (via recharts) | — | MIT AND ISC AND BSD-3-Clause |
| lucide-react | 1.78.0 | ISC |
| sonner | 2.0.8 | MIT |
| next-themes | 0.4.6 | MIT |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| cn, clsx | 0.5.2 | MIT |
| tw-animate-css | 1.4.0 | MIT |
| tailwindcss (styles générés) | 4.3.5 | MIT |
| @fontsource-variable/geist | 5.3.0 | OFL-1.1 |

Outils de construction (non livrés) : vite, typescript, @vitejs/plugin-react — MIT / Apache-2.0.
Liste complète : `cd frontend && npm ls --omit=dev --all`.

## Hébergement

| Logiciel | Licence |
|---|---|
| PostgreSQL 18 (image Docker `postgres`) | PostgreSQL License |
| Caddy 2 (image Docker `caddy`) | Apache-2.0 |
| Python 3.12 | PSF-2.0 |
| Chromium (installé par Playwright) | BSD-3-Clause et autres |
