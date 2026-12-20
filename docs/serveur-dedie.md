# OpenOrbit en serveur dédié (Unraid, Docker)

Branche `server-only` du fork. Le panneau tourne **sans client du jeu** : pas de téléchargement du jeu, pas de BepInEx,
pas de fenêtre. Les joueurs se connectent avec le **client OpenOrbit**, par l'accès à distance, avec la
**connexion Discord**.

## Ce que fait le mode serveur dédié

- `panel.py --server-only` (ou `OO_SERVER_ONLY=1`) :
  - la page **Serveur dédié** remplace Jouer, avec les boutons Démarrer et Arrêter le serveur ;
  - les serveurs démarrent avec le panneau, avec la sauvegarde active ;
  - l'accès à distance est activé au premier démarrage ;
  - le panneau ne fait pas de mise à jour automatique (on met à jour l'image Docker) ;
  - `docker stop` sauvegarde et ferme proprement les serveurs.
- Pages masquées : Jouer avec des amis, Mode automatique, et les menus en jeu (Boutique, Hangar, Skylab, Enchères) du
  joueur de l'ordinateur. La page Client devient **Accès à distance**.
- `--host=0.0.0.0` (ou `OO_PANEL_HOST`) ouvre le panneau au réseau. Un **mot de passe** est alors obligatoire
  (`OO_PANEL_PASSWORD`) et il est demandé sur une page de connexion. Sans mot de passe, le panneau refuse de démarrer.

## Les sauvegardes

- **La sauvegarde du serveur** (« Serveur ») est créée toute seule au premier démarrage et reste toujours active. Elle
  donne au serveur **son monde et ses réglages du jeu** (page Réglages du jeu), mais personne ne la joue.
- **Les joueurs créent leurs sauvegardes depuis le client OpenOrbit**, une fois connectés avec Discord. Chaque sauvegarde
  est liée automatiquement à leur compte. Le nombre de sauvegardes par compte se règle dans Accès à distance
  (« Sauvegardes qu'un joueur peut créer », 1 par défaut, 0 pour l'interdire).
- **L'administrateur** peut aussi en créer (page Sauvegardes) et les attribuer à un compte Discord (page **Gérer**).

## Installation sur Unraid

### 1. L'image

Deux possibilités :

- **GitHub** : à chaque push sur `server-only`, le workflow `.github/workflows/docker.yml` construit
  `ghcr.io/bknadir/openorbit-server:latest`. Au premier build, l'image est privée : rends-la publique sur GitHub
  (Packages > openorbit-server > Package settings > Change visibility).
- **Sur Unraid directement** (terminal) :
  `docker build -t openorbit-server https://github.com/BKNadir/openorbit-patch.git#server-only`
  puis mets `openorbit-server` comme dépôt (Repository) dans le modèle.

### 2. Le conteneur

Copie `docker/openorbit-server.xml` dans `/boot/config/plugins/dockerMan/templates-user/`, puis va dans
Docker > Add Container et choisis le modèle `openorbit-server`.

| Réglage | Valeur |
|---|---|
| Réseau | le même réseau Docker que SWAG (dans le modèle : `proxynet`, à adapter) |
| Nom du conteneur | `openorbit` (c'est le nom utilisé par la conf SWAG) |
| Port 8077 | le panneau, **réseau local seulement** : ne l'ouvre pas sur la box |
| Port 8443 | la passerelle des joueurs ; SWAG la joint par le réseau Docker |
| `/data` | `/mnt/user/appdata/openorbit` : sauvegardes, réglages, journaux, images du jeu |
| `OO_PANEL_PASSWORD` | obligatoire |
| `TZ` | `Europe/Brussels` (les événements du jeu suivent l'heure locale) |

Le panneau s'ouvre sur `http://<ip-unraid>:8077/`.

### 3. SWAG et l'adresse publique

1. Ajoute le sous-domaine `openorbit` à SWAG (variable `SUBDOMAINS`) s'il n'est pas couvert par un wildcard.
2. Copie `docker/openorbit.subdomain.conf` dans `/mnt/user/appdata/swag/nginx/proxy-confs/`, puis redémarre SWAG.
3. Vérifie que `https://openorbit.koinkoin.duckdns.org/api/info` répond avec un petit JSON.

### 4. Discord

1. Sur discord.com/developers : New Application, puis OAuth2. Copie le **Client ID**, fais **Reset Secret**
   et copie le secret. Dans **Redirects**, ajoute `https://openorbit.koinkoin.duckdns.org/auth/discord/callback`.
2. Dans le panneau, page **Accès à distance** : renseigne l'adresse publique `https://openorbit.koinkoin.duckdns.org`,
   le Client ID et le secret.
3. Arrête puis redémarre le serveur (page Serveur dédié) pour appliquer les réglages.

### 5. Premier test

1. Dans le client OpenOrbit, entre l'adresse `openorbit.koinkoin.duckdns.org`, puis clique **Se connecter avec
   Discord**.
2. Sous « Sauvegardes du serveur », **Nouvelle sauvegarde** : nom du pilote et firme, puis **Créer**.
3. **Jouer**.

## Sans Docker

```
OO_PANEL_PASSWORD=... python3 -I server/panel/panel.py --server-only --no-window --host=0.0.0.0
```
