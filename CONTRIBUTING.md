# Contribuer — Dinos Tracking

Dépôt privé : seules les personnes invitées par le propriétaire y travaillent (voir LICENSE).
Lire d'abord [AGENTS.md](AGENTS.md) : architecture, règles, commandes.

## Travailler

1. Ouvrir ou reprendre un ticket (formulaires : problème, amélioration, déploiement).
2. Créer une branche depuis `main` : `correction/...` ou `ajout/...`.
3. Faire le changement, avec un test dans `backend/tests/` quand c'est du backend.
4. Lancer les tests sur une **base de test vide** (`TEST_DATABASE_URL`) et `npm run build` dans `frontend`.
5. Ouvrir une pull request : la liste de vérifications s'affiche toute seule.

## Règles

- Jamais de secret committé : `.env`, `Core/sessions`, `Core/navigateur_profils`, clés, webhooks.
- Isolation entre serveurs dans chaque nouvelle route.
- Interface en français, textes courts, pas d'emoji.
- Messages de commit en français : une ligne de titre, puis le détail.
- API V1 : on ajoute, on ne casse pas. Un changement qui casse = une V2 à part.

## Versions

Trois chiffres (`1.0.0`) : refonte · nouveautés · corrections. À changer dans `frontend/src/lib/apropos.ts` (site, avec la
liste des nouveautés) et `VERSION` de `backend/App/Services/api_publique.py` (API, avec la page Versions).
