# Sécurité — Dinos Tracking

## Signaler une faille

**Ne pas ouvrir de ticket.** Prévenir directement le propriétaire du dépôt (message privé sur Discord ou sur GitHub),
avec : ce qui est touché, comment le reproduire, et ce qu'un attaquant pourrait faire. Réponse sous quelques jours.

Ne pas tester une faille sur les données d'un autre serveur ni sur le site en ligne au-delà du strict nécessaire.

## Si un secret a fuité

| Secret | Quoi faire tout de suite |
|---|---|
| Clé d'API (`it_live_...`) | Administration › Intégrations › API REST › couper la clé, en créer une autre |
| Webhook Discord | Le supprimer dans Discord (Paramètres du salon › Intégrations), en brancher un nouveau dans le site |
| Jeton du bot Discord | Discord Developer Portal › Bot › Reset Token, puis le coller dans Administration › Intégrations › Bot Discord |
| `DISCORD_CLIENT_SECRET` | Discord Developer Portal › OAuth2 › Reset Secret, puis `FORCER=1 bash scripts/vps/configurer.sh` et `docker compose up -d` |
| Mot de passe d'un relecteur Instagram | Le changer sur Instagram, puis dans Administration › Comptes |
| `TRACKING_CLE_CHIFFREMENT` | Changer tous les mots de passe des relecteurs, proxys et webhooks, et le jeton du bot Discord : ils peuvent être lus avec la base |
| Mot de passe de la base | Le changer dans PostgreSQL et dans les deux `.env` |

## Ce qui est en place

- Secrets de la base chiffrés (relecteurs, proxys, webhooks) ; clés d'API gardées sous forme d'empreinte.
- Chaque serveur ne voit que ses données ; une clé d'API n'agit que sur son serveur.
- Accès réservé aux membres non bannis des serveurs partenaires (développeurs compris), revérifié toutes les 10 min par défaut (réglable) ;
  immédiat avec le bot Discord facultatif.
- HTTPS par Caddy, pare-feu (22, 80, 443), mises à jour de sécurité automatiques sur le VPS.
- Le site refuse de démarrer si la clé de chiffrement manque alors que la base contient des secrets.

Versions suivies : seule la dernière version publiée (actuellement 1.3.2) reçoit des correctifs.
