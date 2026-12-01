# Interface — Dinos Tracking

React 19 + Tailwind v4 + [shadcn/ui](https://ui.shadcn.com). Site web avec connexion Discord.
Pour installer ou déployer tout le site : voir [`../DEPLOIEMENT.md`](../DEPLOIEMENT.md).

## Construire

```powershell
copy .env.example .env      # VITE_DISCORD_CLIENT_ID = Application ID Discord (public)
npm ci
$env:VITE_CONFIG_NATIVE_IGNORE_WARNING="true"; npm run build     # crée dist/, servi par le backend
```

Ajouter un composant shadcn : `npx shadcn@latest add <nom>`.

## Développer

1. Backend (depuis `backend\App`) sur le port 8020 :
   ```powershell
   ..\..\.venv\Scripts\python.exe -X utf8 -m uvicorn main:app --port 8020
   ```
2. `npm run dev` : interface sur http://localhost:5183, les appels `/api` et `/dinos-tracking-v1` partent vers le port 8020.
   (Ajouter `http://localhost:5183/` dans Discord → OAuth2 → Redirects pour s'y connecter.)
