"""Services du tracking Instagram.

- suivi.py        : ajouter / retirer / lister les comptes suivis
- collecte.py     : aller chercher les chiffres sur Instagram et les enregistrer
- publications.py : lire les publications (par date, par plage horaire, par jour)
- stats.py        : évolution des abonnés, moyennes, engagement, meilleur post

Seuls suivi.ajouter_compte et collecte.* parlent à Instagram. Tout le reste lit
la base locale : rapide, et sans risque pour le compte.
"""
