"""Base PostgreSQL du tracking (multi-serveur Discord).

Adresse de la base : DATABASE_URL dans backend/App/.env
(TRACKING_DATABASE_URL la remplace si elle est définie : utilisé par les tests).

Chaque serveur Discord accepté est un espace séparé :

  serveurs ──< membres >── utilisateurs        une personne a un rôle PAR serveur
     │            │
     ├──< groupes ┘ (groupe_id du membre)      les groupes appartiennent à un serveur
     │
     └──< suivis >── comptes_instagram          un compte Instagram peut être suivi sur
              │                                  plusieurs serveurs (un propriétaire par serveur)
              └── proprietaire_id -> utilisateurs

Les chiffres Instagram (releves_comptes, publications, releves_publications) sont
rattachés au compte Instagram : récupérés une seule fois, partagés par tous les serveurs.
Un relevé refait le même jour remplace celui du jour. Les "jours" suivent le fuseau du site (réglé dans Contrôle).
"""

import os
import threading
from contextlib import contextmanager
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv(Path(__file__).resolve().parent / ".env")

SCHEMA = """
CREATE TABLE IF NOT EXISTS serveurs (
    id        SERIAL PRIMARY KEY,
    guild_id  TEXT NOT NULL UNIQUE,
    nom       TEXT,
    actif     BOOLEAN NOT NULL DEFAULT TRUE,
    ajoute_le TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS utilisateurs (
    id                 SERIAL PRIMARY KEY,
    discord_id         TEXT NOT NULL UNIQUE,
    username           TEXT,
    nom                TEXT,
    cree_le            TIMESTAMPTZ NOT NULL DEFAULT now(),
    derniere_connexion TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS groupes (
    id         SERIAL PRIMARY KEY,
    serveur_id INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    nom        TEXT NOT NULL,
    cree_le    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_groupes_nom ON groupes (serveur_id, lower(nom));

-- present : la personne est (encore) sur le serveur Discord (vérifié à la connexion)
-- actif   : un admin du serveur ne l'a pas désactivée
CREATE TABLE IF NOT EXISTS membres (
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    serveur_id     INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    role           TEXT NOT NULL DEFAULT 'utilisateur' CHECK (role IN ('admin', 'tl', 'utilisateur')),
    groupe_id      INTEGER REFERENCES groupes(id) ON DELETE SET NULL,
    present        BOOLEAN NOT NULL DEFAULT TRUE,
    actif          BOOLEAN NOT NULL DEFAULT TRUE,
    rejoint_le     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (utilisateur_id, serveur_id)
);
CREATE INDEX IF NOT EXISTS idx_membres_serveur ON membres (serveur_id, groupe_id);

CREATE TABLE IF NOT EXISTS comptes_instagram (
    id             SERIAL PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE,
    user_id        TEXT,
    nom            TEXT,
    prive          BOOLEAN,
    dernier_releve TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS suivis (
    id              SERIAL PRIMARY KEY,
    serveur_id      INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    compte_id       INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    proprietaire_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    actif           BOOLEAN NOT NULL DEFAULT TRUE,
    ajoute_le       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (serveur_id, compte_id)
);
CREATE INDEX IF NOT EXISTS idx_suivis_proprietaire ON suivis (proprietaire_id);

CREATE TABLE IF NOT EXISTS releves_comptes (
    compte_id    INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    jour         DATE NOT NULL,
    releve_le    TIMESTAMPTZ NOT NULL,
    abonnes      BIGINT,
    abonnements  BIGINT,
    publications BIGINT,
    PRIMARY KEY (compte_id, jour)
);

CREATE TABLE IF NOT EXISTS publications (
    pk           TEXT PRIMARY KEY,
    compte_id    INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    code         TEXT NOT NULL,
    type         TEXT NOT NULL,
    publie_le    TIMESTAMPTZ NOT NULL,
    legende      TEXT,
    likes        BIGINT,
    commentaires BIGINT,
    vues         BIGINT,
    maj_le       TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_publications_compte_date ON publications (compte_id, publie_le);
-- Alertes (« décolle », nouvelle pub) et Discord (hors norme) : toutes les 2 min, sans compte précis
CREATE INDEX IF NOT EXISTS idx_publications_publie_le ON publications (publie_le);

CREATE TABLE IF NOT EXISTS releves_publications (
    pk           TEXT NOT NULL REFERENCES publications(pk) ON DELETE CASCADE,
    jour         DATE NOT NULL,
    likes        BIGINT,
    commentaires BIGINT,
    vues         BIGINT,
    PRIMARY KEY (pk, jour)
);

-- Données de démonstration (script demo.py) : jamais envoyées à Instagram, supprimables d'un coup
ALTER TABLE utilisateurs      ADD COLUMN IF NOT EXISTS demo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS demo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE serveurs          ADD COLUMN IF NOT EXISTS demo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE groupes           ADD COLUMN IF NOT EXISTS demo BOOLEAN NOT NULL DEFAULT FALSE;

-- Photo de profil, miniature des posts (copiées chez nous : les liens d'Instagram expirent)
CREATE TABLE IF NOT EXISTS images (
    cle      TEXT PRIMARY KEY,
    type     TEXT NOT NULL,
    contenu  BYTEA NOT NULL,
    maj_le   TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS photo TEXT;            -- clé dans images
ALTER TABLE publications      ADD COLUMN IF NOT EXISTS miniature TEXT;        -- clé dans images
ALTER TABLE publications      ADD COLUMN IF NOT EXISTS miniature_url TEXT;    -- lien Instagram (pour la copier plus tard)
-- Dernier relevé raté (vide si le dernier a marché) : sert aux "urgents"
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS derniere_erreur TEXT;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS derniere_erreur_le TIMESTAMPTZ;
-- Rôle Développeur donné depuis le site (en plus de ceux du .env) ; bannissement par serveur
ALTER TABLE utilisateurs      ADD COLUMN IF NOT EXISTS developpeur BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE membres           ADD COLUMN IF NOT EXISTS banni_le TIMESTAMPTZ;
-- Niveau à atteindre pour lever un bannissement (celui de qui a banni, ou de la personne avant le ban) :
-- un admin ne peut pas défaire le bannissement d'un admin ou d'un développeur fait par un développeur
ALTER TABLE membres           ADD COLUMN IF NOT EXISTS banni_niveau SMALLINT;

-- Réglages du site (page Administration / Contrôle), en JSON
CREATE TABLE IF NOT EXISTS reglages (
    cle    TEXT PRIMARY KEY,
    valeur JSONB NOT NULL,
    maj_le TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Historique des relevés (page Contrôle)
CREATE TABLE IF NOT EXISTS historique_releves (
    id          SERIAL PRIMARY KEY,
    debut       TIMESTAMPTZ NOT NULL,
    fin         TIMESTAMPTZ,
    lance_par   TEXT,
    automatique BOOLEAN NOT NULL DEFAULT FALSE,
    comptes     INTEGER NOT NULL DEFAULT 0,
    erreurs     INTEGER NOT NULL DEFAULT 0,
    erreur      TEXT
);

-- Favoris : chaque personne a les siens
CREATE TABLE IF NOT EXISTS favoris (
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    compte_id      INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    ajoute_le      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (utilisateur_id, compte_id)
);
-- Proxys utilisés par les comptes relecteurs (mots de passe et lien de rotation chiffrés)
CREATE TABLE IF NOT EXISTS proxys (
    id              SERIAL PRIMARY KEY,
    nom             TEXT NOT NULL,
    hote            TEXT NOT NULL,
    port            INTEGER NOT NULL,
    identifiant     TEXT,
    mot_de_passe    TEXT,              -- chiffré
    lien_rotation   TEXT,              -- chiffré
    max_comptes     INTEGER NOT NULL DEFAULT 3,
    ip              TEXT,
    pays            TEXT,
    operateur       TEXT,
    ip_le           TIMESTAMPTZ,
    etat            TEXT NOT NULL DEFAULT 'nouveau',  -- nouveau, ok, test, rotation, erreur
    derniere_erreur TEXT,
    cree_le         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Comptes Instagram qui font les relevés (mot de passe et clé 2FA chiffrés)
CREATE TABLE IF NOT EXISTS relecteurs (
    id              SERIAL PRIMARY KEY,
    username        TEXT NOT NULL UNIQUE,
    mot_de_passe    TEXT,              -- chiffré
    totp            TEXT,              -- chiffré, facultatif
    proxy_id        INTEGER REFERENCES proxys(id) ON DELETE SET NULL,
    proxy_auto      BOOLEAN NOT NULL DEFAULT TRUE,
    actif           BOOLEAN NOT NULL DEFAULT TRUE,   -- FALSE = mis en pause à la main
    etat            TEXT NOT NULL DEFAULT 'nouveau', -- nouveau, connexion, connecte, code_demande, refuse, repos, erreur
    derniere_erreur TEXT,
    repos_jusqu     TIMESTAMPTZ,
    connecte_le     TIMESTAMPTZ,
    code            TEXT,              -- code tapé sur le site, en attente d'être utilisé
    code_demande_le TIMESTAMPTZ,
    ajoute_par      TEXT,
    via_lien        BOOLEAN NOT NULL DEFAULT FALSE,
    cree_le         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- File des relevés à faire : chaque relecteur y prend le prochain compte (sans doublon)
CREATE TABLE IF NOT EXISTS file_releves (
    compte_id   INTEGER PRIMARY KEY REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    tournee_id  INTEGER REFERENCES historique_releves(id) ON DELETE SET NULL,
    priorite    INTEGER NOT NULL DEFAULT 0,
    ajoute_le   TIMESTAMPTZ NOT NULL DEFAULT now(),
    reserve_par INTEGER REFERENCES relecteurs(id) ON DELETE SET NULL,
    reserve_le  TIMESTAMPTZ,
    essais      INTEGER NOT NULL DEFAULT 0
);
ALTER TABLE historique_releves ADD COLUMN IF NOT EXISTS total INTEGER NOT NULL DEFAULT 0;
ALTER TABLE historique_releves ADD COLUMN IF NOT EXISTS lance_par_id INTEGER;

-- Chaque relevé d'un compte (sert aux statistiques : comptes par heure, par relecteur)
CREATE TABLE IF NOT EXISTS journal_releves (
    id           SERIAL PRIMARY KEY,
    compte_id    INTEGER REFERENCES comptes_instagram(id) ON DELETE SET NULL,
    relecteur_id INTEGER REFERENCES relecteurs(id) ON DELETE SET NULL,
    proxy_id     INTEGER REFERENCES proxys(id) ON DELETE SET NULL,
    tournee_id   INTEGER REFERENCES historique_releves(id) ON DELETE SET NULL,
    debut        TIMESTAMPTZ NOT NULL,
    fin          TIMESTAMPTZ NOT NULL,
    ok           BOOLEAN NOT NULL,
    erreur       TEXT
);
CREATE INDEX IF NOT EXISTS idx_journal_fin ON journal_releves (fin);
-- Moniteur, état de la tournée, plafond par relecteur : lus à chaque rafraîchissement
CREATE INDEX IF NOT EXISTS idx_journal_tournee ON journal_releves (tournee_id);
-- Recherches fréquentes par compte (audit indépendant A15)
CREATE INDEX IF NOT EXISTS idx_suivis_compte ON suivis (compte_id);
-- Lectures Instagram faites hors tournée (recherche, ajout, import, lien de pub, API) : comptent dans le plafond du jour
CREATE TABLE IF NOT EXISTS lectures_relecteurs (
    id           BIGSERIAL PRIMARY KEY,
    relecteur_id INTEGER REFERENCES relecteurs(id) ON DELETE CASCADE,
    le           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_lectures_relecteur_le ON lectures_relecteurs (relecteur_id, le);
CREATE INDEX IF NOT EXISTS idx_journal_relecteur_fin ON journal_releves (relecteur_id, fin);
ALTER TABLE proxys ADD COLUMN IF NOT EXISTS type TEXT NOT NULL DEFAULT 'http';  -- http ou socks5

DROP TABLE IF EXISTS invitations;

-- Alertes personnalisées (Contrôle) et notifications (cloche)
CREATE TABLE IF NOT EXISTS alertes (
    id       SERIAL PRIMARY KEY,
    nom      TEXT NOT NULL,
    type     TEXT NOT NULL,
    params   JSONB NOT NULL DEFAULT '{}',
    couleur  TEXT NOT NULL DEFAULT '#E24B4A',
    roles    TEXT[] NOT NULL DEFAULT '{dev,admin,tl}',
    cible    JSONB NOT NULL DEFAULT '{"type": "tous"}',
    actif    BOOLEAN NOT NULL DEFAULT TRUE,
    ordre    INTEGER NOT NULL DEFAULT 0,
    cree_le  TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE alertes ADD COLUMN IF NOT EXISTS serveur_id INTEGER REFERENCES serveurs(id) ON DELETE CASCADE; -- NULL = tous
CREATE TABLE IF NOT EXISTS notifications (
    id        SERIAL PRIMARY KEY,
    alerte_id INTEGER NOT NULL REFERENCES alertes(id) ON DELETE CASCADE,
    compte_id INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    message   TEXT NOT NULL,
    cle       TEXT NOT NULL UNIQUE,
    cree_le   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_notifications_date ON notifications (cree_le);
-- Journal du site (Administration > Logs)
CREATE TABLE IF NOT EXISTS journal (
    id      SERIAL PRIMARY KEY,
    niveau  TEXT NOT NULL,
    source  TEXT NOT NULL,
    message TEXT NOT NULL,
    details TEXT,
    cree_le TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_journal_date ON journal (cree_le);
CREATE TABLE IF NOT EXISTS notifications_lues (
    utilisateur_id  INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    PRIMARY KEY (utilisateur_id, notification_id)
);
ALTER TABLE notifications_lues ADD COLUMN IF NOT EXISTS lu_le TIMESTAMPTZ NOT NULL DEFAULT now();

-- Données gardées pour l'analyse (Administration > Data) -----------------------------------
-- Chaque relevé est gardé, même plusieurs fois par jour (releves_* ne garde que le dernier du jour)
CREATE TABLE IF NOT EXISTS instantanes_comptes (
    compte_id    INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    releve_le    TIMESTAMPTZ NOT NULL,
    abonnes      BIGINT,
    abonnements  BIGINT,
    publications BIGINT,
    PRIMARY KEY (compte_id, releve_le)
);
-- Seulement les publications de moins de 30 jours (c'est là que les chiffres bougent)
CREATE TABLE IF NOT EXISTS instantanes_publications (
    pk           TEXT NOT NULL REFERENCES publications(pk) ON DELETE CASCADE,
    releve_le    TIMESTAMPTZ NOT NULL,
    age_minutes  INTEGER NOT NULL,     -- âge de la publication au moment du relevé
    likes        BIGINT,
    commentaires BIGINT,
    vues         BIGINT,
    PRIMARY KEY (pk, releve_le)
);
CREATE INDEX IF NOT EXISTS idx_instantanes_publications_date ON instantanes_publications (releve_le);
-- Profil : nouvelle ligne seulement quand quelque chose change (bio, nom, lien...)
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS biographie TEXT;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS lien_externe TEXT;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS categorie TEXT;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS verifie BOOLEAN;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS professionnel BOOLEAN;
CREATE TABLE IF NOT EXISTS historique_profils (
    id            SERIAL PRIMARY KEY,
    compte_id     INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    releve_le     TIMESTAMPTZ NOT NULL,
    username      TEXT,
    nom           TEXT,
    biographie    TEXT,
    lien_externe  TEXT,
    categorie     TEXT,
    verifie       BOOLEAN,
    professionnel BOOLEAN
);
CREATE INDEX IF NOT EXISTS idx_historique_profils ON historique_profils (compte_id, releve_le);
-- Publication : détails lus à chaque relevé
ALTER TABLE publications ADD COLUMN IF NOT EXISTS hashtags TEXT[];
ALTER TABLE publications ADD COLUMN IF NOT EXISTS mentions TEXT[];
ALTER TABLE publications ADD COLUMN IF NOT EXISTS longueur_legende INTEGER;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS duree_video REAL;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS nb_medias INTEGER;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS lieu TEXT;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS identifies TEXT[];
ALTER TABLE publications ADD COLUMN IF NOT EXISTS coauteurs TEXT[];
ALTER TABLE publications ADD COLUMN IF NOT EXISTS musique TEXT;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS son_original BOOLEAN;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS partenariat BOOLEAN;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS commentaires_coupes BOOLEAN;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS likes_caches BOOLEAN;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS texte_alternatif TEXT;
ALTER TABLE publications ADD COLUMN IF NOT EXISTS premier_vu_le TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_publications_premier_vu ON publications (premier_vu_le);
ALTER TABLE publications ADD COLUMN IF NOT EXISTS brut JSONB;      -- tout ce qu'Instagram a donné (sans les liens d'images)
CREATE INDEX IF NOT EXISTS idx_publications_hashtags ON publications USING gin (hashtags);
-- Légende modifiée après la publication : l'ancienne est gardée
CREATE TABLE IF NOT EXISTS historique_legendes (
    id          SERIAL PRIMARY KEY,
    pk          TEXT NOT NULL REFERENCES publications(pk) ON DELETE CASCADE,
    remplace_le TIMESTAMPTZ NOT NULL,
    legende     TEXT
);
-- Hashtags et mentions des publications déjà enregistrées
UPDATE publications SET
    hashtags = coalesce(ARRAY(SELECT DISTINCT lower(m[1]) FROM regexp_matches(coalesce(legende, ''), '#([[:alnum:]_]+)', 'g') m), '{}'),
    mentions = coalesce(ARRAY(SELECT DISTINCT lower(m[1]) FROM regexp_matches(coalesce(legende, ''), '@([[:alnum:]_.]*[[:alnum:]_])', 'g') m), '{}'),
    longueur_legende = length(coalesce(legende, '')),
    premier_vu_le = coalesce(premier_vu_le, maj_le)
WHERE hashtags IS NULL;
-- Premiers instantanés des comptes déjà relevés (à partir des relevés du jour), une seule fois
INSERT INTO instantanes_comptes (compte_id, releve_le, abonnes, abonnements, publications)
SELECT compte_id, releve_le, abonnes, abonnements, publications FROM releves_comptes
WHERE NOT EXISTS (SELECT 1 FROM instantanes_comptes)
ON CONFLICT DO NOTHING;

-- Notifications sur une personne (comptes minimum par VA) ou liées à un serveur (compte ajouté)
ALTER TABLE notifications ALTER COLUMN compte_id DROP NOT NULL;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS serveur_id INTEGER REFERENCES serveurs(id) ON DELETE CASCADE;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS utilisateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE CASCADE;
-- Envoyée (ou non) vers Discord : les anciennes sont marquées traitées, les nouvelles non
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS discord_traite BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE notifications ALTER COLUMN discord_traite SET DEFAULT FALSE;

-- Intégrations Discord, SERVEUR PAR SERVEUR : deux salons (admins, utilisateurs), chacun son webhook
CREATE TABLE IF NOT EXISTS discord_salons (
    serveur_id      INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    salon           TEXT NOT NULL CHECK (salon IN ('admins', 'utilisateurs')),
    url             TEXT NOT NULL,     -- chiffrée, jamais renvoyée au navigateur
    fin             TEXT,              -- 4 derniers caractères, pour l'affichage
    nom             TEXT,              -- nom du webhook sur Discord
    salon_id        TEXT,              -- salon Discord
    dernier_envoi   TIMESTAMPTZ,
    derniere_erreur TEXT,
    erreur_le       TIMESTAMPTZ,
    cree_le         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (serveur_id, salon)
);
-- Ce qui part dans chaque salon : resume, semaine, hors_norme, alerte:<id>
CREATE TABLE IF NOT EXISTS discord_routage (
    serveur_id   INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    cle          TEXT NOT NULL,
    admins       BOOLEAN NOT NULL DEFAULT FALSE,
    utilisateurs BOOLEAN NOT NULL DEFAULT FALSE,
    mention      BOOLEAN NOT NULL DEFAULT FALSE,
    params       JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (serveur_id, cle)
);
-- Qui est mentionné pour chaque message : {"proprietaire", "tl", "admins": bool, "roles": [id de rôle Discord]}
ALTER TABLE discord_routage ADD COLUMN IF NOT EXISTS mentions JSONB NOT NULL DEFAULT '{}';
UPDATE discord_routage SET mentions = '{"proprietaire": true}' WHERE mention AND mentions = '{}';
-- Rôles Discord qu'un serveur peut mentionner (le site ne peut pas les lire seul : on les ajoute à la main)
CREATE TABLE IF NOT EXISTS discord_roles (
    serveur_id INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    role_id    TEXT NOT NULL,
    nom        TEXT NOT NULL,
    PRIMARY KEY (serveur_id, role_id)
);
-- Déjà envoyé sur ce serveur (un message une seule fois)
CREATE TABLE IF NOT EXISTS discord_envoyes (
    serveur_id INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    cle        TEXT NOT NULL,
    envoye_le  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (serveur_id, cle)
);
-- Stories : regardées à chaque relevé (une story reste 24 h en ligne)
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS stories_actives INTEGER;     -- en ligne au dernier relevé
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS derniere_story  TIMESTAMPTZ; -- la plus récente jamais vue
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS stories_le      TIMESTAMPTZ; -- quand on a regardé (NULL = jamais)
CREATE TABLE IF NOT EXISTS stories (
    pk            TEXT PRIMARY KEY,
    compte_id     INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    publie_le     TIMESTAMPTZ NOT NULL,
    type          TEXT,              -- photo, video
    duree_video   REAL,
    liens         INTEGER NOT NULL DEFAULT 0,
    mentions      INTEGER NOT NULL DEFAULT 0,
    premier_vu_le TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_stories_compte ON stories (compte_id, publie_le);

-- Corbeille : un compte retiré garde toutes ses données ; on note quand, par qui et pourquoi
ALTER TABLE suivis ADD COLUMN IF NOT EXISTS retire_le      TIMESTAMPTZ;
ALTER TABLE suivis ADD COLUMN IF NOT EXISTS retire_par     INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL;
ALTER TABLE suivis ADD COLUMN IF NOT EXISTS retire_par_nom TEXT;   -- le nom au moment du retrait (ou « API · clé »)
ALTER TABLE suivis ADD COLUMN IF NOT EXISTS motif          TEXT;   -- banni, performance, abandonne, autre
ALTER TABLE suivis ADD COLUMN IF NOT EXISTS motif_detail   TEXT;

-- Pub qui décolle (alerte « decolle ») : la pub est liée à sa notification, et ses relevés sont relancés
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS pk TEXT;
CREATE TABLE IF NOT EXISTS relances_releves (
    id             SERIAL PRIMARY KEY,
    alerte_id      INTEGER NOT NULL REFERENCES alertes(id) ON DELETE CASCADE,
    pk             TEXT NOT NULL,
    compte_id      INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    vues_depart    BIGINT,
    minutes_depart INTEGER,           -- âge de la pub quand elle a passé le seuil
    prochain       TIMESTAMPTZ,       -- NULL = terminé
    faites         INTEGER NOT NULL DEFAULT 0,
    total          INTEGER NOT NULL,
    intervalle     INTEGER NOT NULL,  -- minutes entre deux relevés
    cree_le        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (alerte_id, pk)
);
CREATE INDEX IF NOT EXISTS idx_relances_prochain ON relances_releves (prochain) WHERE prochain IS NOT NULL;

-- API REST publique (/dinos-tracking-v1) : une clé = un outil d'UN serveur ; on ne garde que l'empreinte (SHA-256)
CREATE TABLE IF NOT EXISTS api_cles (
    id            SERIAL PRIMARY KEY,
    serveur_id    INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    nom           TEXT NOT NULL,
    empreinte     TEXT NOT NULL UNIQUE,
    fin           TEXT NOT NULL,      -- 4 derniers caractères, pour la reconnaître
    permissions   TEXT[] NOT NULL DEFAULT '{lecture}',
    actif         BOOLEAN NOT NULL DEFAULT TRUE,
    cree_par      INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    cree_le       TIMESTAMPTZ NOT NULL DEFAULT now(),
    dernier_appel TIMESTAMPTZ,
    appels        BIGINT NOT NULL DEFAULT 0
);
ALTER TABLE api_cles ADD COLUMN IF NOT EXISTS limites JSONB;  -- limites propres à la clé (sinon celles du site)
CREATE TABLE IF NOT EXISTS api_appels (
    id       BIGSERIAL PRIMARY KEY,
    cle_id   INTEGER REFERENCES api_cles(id) ON DELETE CASCADE,
    methode  TEXT NOT NULL,
    route    TEXT NOT NULL,      -- modèle de la route (/v1/comptes/{username}), jamais de secret
    statut   INTEGER NOT NULL,
    quantite INTEGER NOT NULL DEFAULT 0,  -- comptes ajoutés / relevés demandés (limites par action)
    duree_ms INTEGER,
    ip       TEXT,
    cree_le  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_api_appels_cle ON api_appels (cle_id, cree_le);
-- Relevés demandés par l'API (tout de suite ou programmés)
CREATE TABLE IF NOT EXISTS releves_programmes (
    id         SERIAL PRIMARY KEY,
    serveur_id INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    cle_id     INTEGER REFERENCES api_cles(id) ON DELETE SET NULL,
    compte_ids INTEGER[] NOT NULL,
    quand      TIMESTAMPTZ NOT NULL,
    etat       TEXT NOT NULL DEFAULT 'programme' CHECK (etat IN ('programme', 'lance', 'annule')),
    cree_le    TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE releves_programmes DROP COLUMN IF EXISTS tournee_id;  -- jamais remplie
CREATE INDEX IF NOT EXISTS idx_releves_programmes_quand ON releves_programmes (quand) WHERE etat = 'programme';

-- Messages en attente d'envoi
CREATE TABLE IF NOT EXISTS discord_file (
    id             SERIAL PRIMARY KEY,
    serveur_id     INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    salon          TEXT NOT NULL,
    contenu        JSONB NOT NULL,
    essais         INTEGER NOT NULL DEFAULT 0,
    prochain_essai TIMESTAMPTZ NOT NULL DEFAULT now(),
    cree_le        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Date de création du compte Instagram (« À propos de ce compte », ex. « mars 2019 »), lue une fois
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS cree_le TEXT;
ALTER TABLE comptes_instagram ADD COLUMN IF NOT EXISTS cree_le_essai TIMESTAMPTZ;

-- Pubs suivies : relevés de la publication seule à 1 h, 3 h, 24 h après sa sortie, puis relances si elle décolle
CREATE TABLE IF NOT EXISTS pubs_suivies (
    id              SERIAL PRIMARY KEY,
    pk              TEXT NOT NULL,
    code            TEXT,
    compte_id       INTEGER NOT NULL REFERENCES comptes_instagram(id) ON DELETE CASCADE,
    serveur_id      INTEGER NOT NULL REFERENCES serveurs(id) ON DELETE CASCADE,
    par_id          INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    publie_le       TIMESTAMPTZ NOT NULL,
    debut           TIMESTAMPTZ NOT NULL DEFAULT now(),
    fin_prevue      TIMESTAMPTZ NOT NULL,
    etat            TEXT NOT NULL DEFAULT 'actif',  -- actif, termine, arrete
    arrete_par      TEXT,
    fini_le         TIMESTAMPTZ,
    prochain        TIMESTAMPTZ,                    -- prochain relevé de la pub (NULL = plus rien de prévu)
    prochain_type   TEXT,                           -- depart, point, relance
    reserve_par     INTEGER,                        -- relecteur qui la relève en ce moment
    decolle_le      TIMESTAMPTZ,
    relances_faites INTEGER NOT NULL DEFAULT 0,
    erreurs         INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS pubs_suivies_une_active ON pubs_suivies (pk) WHERE etat = 'actif';  -- pas de doublon
CREATE INDEX IF NOT EXISTS pubs_suivies_prochain ON pubs_suivies (prochain) WHERE etat = 'actif';

-- Secrets réglés depuis le site (ex. jeton du bot Discord), chiffrés, jamais renvoyés au site
CREATE TABLE IF NOT EXISTS secrets (
    cle     TEXT PRIMARY KEY,
    valeur  TEXT NOT NULL,
    maj_le  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Photo de profil Discord (hash de l'avatar, image sur cdn.discordapp.com)
ALTER TABLE utilisateurs ADD COLUMN IF NOT EXISTS avatar TEXT;

-- Changements d'IP des proxys (Moniteur), gardés 30 jours
CREATE TABLE IF NOT EXISTS rotations_proxys (
    id        SERIAL PRIMARY KEY,
    proxy_id  INTEGER REFERENCES proxys(id) ON DELETE CASCADE,
    debut     TIMESTAMPTZ NOT NULL DEFAULT now(),
    fin       TIMESTAMPTZ,
    de        TEXT,
    a         TEXT,
    ok        BOOLEAN,
    cause     TEXT
);
CREATE INDEX IF NOT EXISTS rotations_proxys_proxy_debut ON rotations_proxys (proxy_id, debut DESC);
-- Recherches fréquentes par compte ou par alerte (audit indépendant A15)
CREATE INDEX IF NOT EXISTS idx_notifications_alerte ON notifications (alerte_id);
CREATE INDEX IF NOT EXISTS idx_notifications_compte ON notifications (compte_id);
CREATE INDEX IF NOT EXISTS idx_relances_compte ON relances_releves (compte_id);
CREATE INDEX IF NOT EXISTS idx_pubs_suivies_compte ON pubs_suivies (compte_id);
CREATE INDEX IF NOT EXISTS idx_historique_legendes_pk ON historique_legendes (pk);
"""

_schemas_crees: set[str] = set()


def url_base() -> str:
    url = os.getenv("TRACKING_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL manquant dans backend/App/.env")
    return url


_pools: dict[str, ConnectionPool] = {}
_verrou_pools = threading.Lock()


def _pool(url: str) -> ConnectionPool:
    """Un pool de connexions par base : les connexions sont gardées ouvertes et réutilisées
    (au lieu d'en ouvrir une nouvelle à chaque requête). Au plus 25 connexions en même temps."""
    with _verrou_pools:
        pool = _pools.get(url)
        if pool is None:
            if url not in _schemas_crees:
                with psycopg.connect(url) as db:  # le schéma, une fois par base
                    db.execute(SCHEMA)
                _schemas_crees.add(url)
            pool = ConnectionPool(url, min_size=2, max_size=25, timeout=30, kwargs={"row_factory": dict_row},
                                  check=ConnectionPool.check_connection, open=True, name="tracking")
            _pools[url] = pool
        return pool


@contextmanager
def connexion_db():
    """Prend une connexion du pool, valide les écritures à la fin (ou annule en cas d'erreur), puis la rend.

    Les lignes lues sont des dict. Les paramètres SQL s'écrivent %s.
    """
    with _pool(url_base()).connection() as db:  # commit/rollback auto
        yield db


def vider_base() -> None:
    """Efface TOUTES les tables (réservé aux tests)."""
    with connexion_db() as db:
        db.execute("""TRUNCATE stories, discord_roles, releves_programmes, api_appels, api_cles, relances_releves, discord_file, discord_envoyes, discord_routage, discord_salons, instantanes_publications, instantanes_comptes, historique_profils, historique_legendes, journal, notifications_lues, notifications, alertes, journal_releves, file_releves, relecteurs, proxys, historique_releves, reglages, favoris, images, releves_publications, publications, releves_comptes, suivis,
                      comptes_instagram, membres, groupes, utilisateurs, serveurs RESTART IDENTITY CASCADE""")
