# Branche `server-only` : OpenOrbit en serveur dédié

Cette branche du fork (BKNadir/OpenOrbit-patch) fait tourner OpenOrbit **sans client du jeu**, par exemple dans
Docker sur Unraid. Les joueurs se connectent avec le **client OpenOrbit** (BKNadir/OpenOrbit-client), et chacun
s'identifie avec son compte **Discord**.

Elle contient tout `main` (accès à distance, connexion Discord, page Gérer, menus du jeu pour le client), plus le
**mode serveur dédié** du panneau.

## Ce que fait la branche

### Le panneau en mode serveur dédié

On le lance avec `panel.py --server-only` (ou `OO_SERVER_ONLY=1`).

- **Pas de client du jeu sur la machine** : pas de téléchargement du jeu, pas de BepInEx, pas de fenêtre, pas de mise
  à jour automatique (on met à jour l'image Docker), pas d'assistant de premier démarrage.
- La page Jouer devient **Serveur dédié**, avec les boutons Démarrer et Arrêter le serveur. Les serveurs démarrent
  avec le panneau, et `docker stop` les sauvegarde et les ferme proprement.
- Pages masquées : Jouer avec des amis, Mode automatique, et les menus en jeu du joueur de la machine. La page Client
  devient **Accès à distance**, activé dès le premier démarrage.
- `--host=0.0.0.0` (ou `OO_PANEL_HOST`) ouvre le panneau au réseau. Un **mot de passe** est alors obligatoire
  (`OO_PANEL_PASSWORD`) et demandé sur une page de connexion ; sans lui, le panneau refuse de démarrer.

### Les sauvegardes

- **La sauvegarde du serveur** (« Serveur ») se crée seule au premier démarrage et reste toujours active. Elle donne
  au serveur son monde et ses réglages du jeu, personne ne la joue, et elle n'apparaît pas dans Gérer.
- **Les joueurs créent leurs sauvegardes depuis le client OpenOrbit**, une fois connectés avec Discord : nom du
  pilote (libre sur le serveur) et firme. La sauvegarde est liée à leur compte. Le nombre par compte se règle dans
  Accès à distance (« Sauvegardes qu'un joueur peut créer », 1 par défaut, 0 pour l'interdire).
- Le joueur peut **renommer** ou **supprimer** ses sauvegardes ; une sauvegarde supprimée part dans la corbeille du
  serveur, récupérable depuis le panneau.
- **L'administrateur** peut aussi créer des sauvegardes (page Sauvegardes) et les attribuer à un compte Discord
  (page Gérer).

### La page Gérer (panneau seulement)

- Lier ou délier une sauvegarde à un compte Discord. Les joueurs qui se sont connectés récemment sont proposés
  (gardés en mémoire seulement, jusqu'au redémarrage) ; on peut aussi taper un ID Discord.
- **Mode auto** : un interrupteur par sauvegarde. Activé, le joueur voit « Mode automatique » dans la barre « En jeu »
  du client pendant sa partie et peut le régler et le lancer, pour sa propre sauvegarde seulement.

### Le client OpenOrbit

- Le style du panneau : une carte pour la sauvegarde choisie (blason, niveau, vaisseau, carte, ressources), un gros
  bouton JOUER, et les autres sauvegardes en liste avec « + Nouvelle sauvegarde ».
- Une barre « En jeu » : Jouer, Mode auto (si autorisé), Boutique, Hangar, Skylab, Enchères. Les menus s'affichent
  dans la page pendant une partie et agissent sur la sauvegarde jouée.

### Les images du jeu

L'éditeur de personnage, l'éditeur de mondes et les menus du jeu affichent les icônes du jeu. Ces images sont
produites par le plugin BepInEx quand le jeu tourne, ce qui est impossible sur un serveur sans client. Elles arrivent
donc autrement :

- **Toutes seules** : le premier joueur dont le client OpenOrbit a déjà les images (après une première partie) les
  envoie au serveur, une seule fois, tant que le serveur n'en a pas.
- **Par l'administrateur** : bouton « Importer les images du jeu (zip)… » là où elles manquent (par exemple dans
  l'éditeur de personnage). Le zip à donner est celui du dossier `BepInEx\openorbit\images` d'un client du jeu, par
  exemple `Documents\vibecoding\OpenOrbit\DarkOrbit_Version1.1.120\BepInEx\openorbit\images` sur le ROG (environ 110 Mo).

Le serveur les garde dans `/data/save/game_images`.

## Installation sur Unraid

### 1. La stack compose

```yaml
services:
  openorbit:
    build: https://github.com/BKNadir/OpenOrbit-patch.git#server-only
    image: openorbit-server:local
    container_name: openorbit
    restart: unless-stopped
    ports:
      - "8077:8077"            # le panneau, réseau local seulement
    environment:
      OO_PANEL_PASSWORD: "<mot de passe du panneau>"
      OO_LANG: fr
      TZ: Europe/Brussels
    volumes:
      - /mnt/user/appdata/openorbit:/data
    networks:
      - <réseau Docker de SWAG>

networks:
  <réseau Docker de SWAG>:
    external: true
```

- Le port 8443 (passerelle des joueurs) n'est pas publié : SWAG le joint par le réseau Docker.
- `/data` contient les sauvegardes, réglages, journaux et images du jeu.
- **Mise à jour** : reconstruire la stack (« Update » / « Rebuild » dans le plugin compose). L'image est
  reconstruite depuis la branche `server-only`.

Autre possibilité : l'image `ghcr.io/bknadir/openorbit-server:latest`, construite par le workflow
`.github/workflows/docker.yml` à chaque push sur `server-only` (à rendre publique sur GitHub la première fois), et
le modèle Unraid `docker/openorbit-server.xml`.

### 2. SWAG : l'adresse des joueurs

1. Le sous-domaine `openorbit` doit être couvert par le certificat de SWAG (`SUBDOMAINS` ou wildcard).
2. Copier `docker/openorbit.subdomain.conf` dans `/mnt/user/appdata/swag/nginx/proxy-confs/`, puis redémarrer SWAG.
3. Vérifier `https://openorbit.koinkoin.duckdns.org/api/info` : un JSON avec `"login": "discord"` quand Discord est
   configuré. La racine `/` répond « Not found » : c'est normal, la passerelle n'a pas de page d'accueil.

### 3. SWAG : le panneau d'administration (facultatif)

Sur un sous-domaine à part (`openorbit-admin`), protégé par Authelia en plus du mot de passe. Pas de chemin
`…/admin/` sur l'adresse des joueurs : le panneau et la passerelle utilisent les mêmes chemins (`/api/…`). La conf
et les étapes sont dans la note Obsidian « OpenOrbit - Panneau admin via SWAG ».

### 4. Discord

Sur discord.com/developers/applications :

1. **New Application**, nom « OpenOrbit », puis l'icône (`server/panel/ui/icon.png`) dans General Information.
2. **OAuth2** : copier le **Client ID** ; **Reset Secret** et copier le **Client Secret** (affiché une seule fois ;
   ce n'est pas la Public Key) ; dans **Redirects**, ajouter
   `https://openorbit.koinkoin.duckdns.org/auth/discord/callback`, puis **Save Changes**.

Rien d'autre (pas de bot, pas de scopes à cocher).

### 5. Le panneau

Page **Accès à distance** :

| Champ | Valeur |
|---|---|
| Nom du serveur | le nom vu par les joueurs |
| Port | 8443 |
| Mot de passe | vide (la connexion Discord suffit) |
| Adresse publique | `https://openorbit.koinkoin.duckdns.org` (sans `/` à la fin) |
| Client ID / Secret client | ceux de Discord |
| Sauvegardes qu'un joueur peut créer | 1 (0 pour l'interdire) |

Puis Serveur dédié : **Arrêter**, puis **Démarrer** le serveur, pour appliquer les réglages.

### 6. Premier test

1. Client OpenOrbit : adresse `openorbit.koinkoin.duckdns.org`, puis **Se connecter avec Discord**.
2. **Nouvelle sauvegarde** : nom du pilote et firme, puis **Créer**.
3. **JOUER**. Le client du jeu est téléchargé s'il manque.
4. Facultatif : page Gérer du panneau, activer **Mode auto** pour cette sauvegarde.

## En cas de problème

- **Discord affiche « Invalid redirect_uri »** : l'adresse publique et la redirection Discord ne sont pas identiques
  (https, sous-domaine, `/` en trop).
- **`/api/info` affiche `"login": null`** : un des trois champs Discord est vide, ou le serveur n'a pas été redémarré.
- **L'éditeur de personnage dit que les images ne sont pas prêtes** : importer le zip des images, ou jouer une
  partie avec le client OpenOrbit (il les envoie seul).
- **Le client ne joint pas le serveur** : vérifier SWAG (conf, certificat, réseau Docker partagé avec `openorbit`).

## Sans Docker

```
OO_PANEL_PASSWORD=... python3 -I server/panel/panel.py --server-only --no-window --host=0.0.0.0
```
