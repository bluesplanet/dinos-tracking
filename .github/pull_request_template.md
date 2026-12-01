## Ce que ça change

<!-- En quelques lignes : quoi, et pourquoi. Lier le ticket : « Règle #12 ». -->

## Vérifications

- [ ] Tests passés sur une base de test vide (`backend/tests/test_*.py`, jamais sur la vraie base)
- [ ] Interface construite sans erreur (`npm run build` dans `frontend`)
- [ ] Isolation entre serveurs respectée (un admin ne voit et ne change que ses serveurs)
- [ ] Aucun secret dans le code ni dans les captures (`.env`, clés, webhooks, mots de passe)
- [ ] Textes de l'interface en français, courts
- [ ] Si la base change : migration faite au démarrage (`backend/App/database.py`), sans perte de données
- [ ] Si l'API change : rien de cassé dans la V1 ; journal des versions mis à jour
- [ ] Version mise à jour si besoin (`frontend/src/lib/apropos.ts`, `VERSION` de l'API)

## Captures

<!-- Pour un changement visible. -->
