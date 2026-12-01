# Dinos Tracking

Suivi de comptes Instagram publics pour des serveurs Discord partenaires : abonnés, publications, vues, stories,
alertes, messages Discord et API REST (« Dinos Tracking V1 »). Version **1.3.2**.

| Document | Pour |
|---|---|
| [DEPLOIEMENT-AGENT.md](DEPLOIEMENT-AGENT.md) | Déployer sur un VPS avec Docker, étape par étape |
| [INSTALLATION.md](INSTALLATION.md) | Tout installer à la main sur un serveur Linux (base, domaine, HTTPS, service) |
| [REGLAGES.md](REGLAGES.md) | Réglages de la collecte et leurs conséquences selon le nombre de comptes |
| [DEPLOIEMENT.md](DEPLOIEMENT.md) | Le détail du déploiement (VPS, Windows, HTTPS, sauvegardes) |
| [AGENTS.md](AGENTS.md) | Architecture, règles et commandes pour travailler sur le code |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Comment proposer un changement |
| [SECURITY.md](SECURITY.md) | Signaler une faille, réagir à une fuite de secret |
| [CONDITIONS-UTILISATION.md](CONDITIONS-UTILISATION.md) | Conditions d'utilisation du site |
| [CONFIDENTIALITE.md](CONFIDENTIALITE.md) | Ce que le site garde et combien de temps |
| [LICENSE](LICENSE) · [LICENCES-TIERCES.md](LICENCES-TIERCES.md) | Licence (logiciel privé) et logiciels utilisés |

Backend FastAPI + PostgreSQL (`backend/App`), interface React + shadcn + Tailwind (`frontend`), Docker + Caddy pour la mise
en ligne.
