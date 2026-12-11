# qcm\_alchemy — DEPLOY.md

## Architecture

```
navigateur → qcmqkzk.fr → SSL Gateway OVH (IP 91.134.128.44)
                │  termine le TLS, gère le certificat Let's Encrypt
                ▼
           VPS OVH Debian (IP 54.38.243.9), HTTP en clair sur le port 443
                │  ufw : entrant = SSH 44444 uniquement
                ▼
           Docker : app (gunicorn) + postgres + monitor
```

Le port 443 du VPS porte du HTTP simple : tout le TLS est fait par le SSL Gateway.

## Fichiers qui comptent


| Fichier              | Rôle                                                                             |
| -------------------- | -------------------------------------------------------------------------------- |
| `docker-compose.yml` | 3 services : `app`, `database` (postgres:17-alpine, sans port publié), `monitor` |
| `database.conf`      | HORS GIT. Variables `POSTGRES_*` + `DATABASE_URL`                                |
| `monitor/`           | Conteneur de rapport quotidien par mail (4h, heure de Paris)                     |
| `monitor/tokens/`    | HORS GIT. Jetons OAuth Gmail                                                     |


## Comprendre la connexion à la base

Deux mécanismes distincts, à ne pas confondre :

- **Postgres** utilise `POSTGRES_PASSWORD` du `database.conf`, mais **seulement à la première initialisation du volume**. Ensuite le mot de passe réel vit dans la base.
- **L'app** ignore `POSTGRES_PASSWORD`. Elle lit `DATABASE_URL` (dans `database.conf`), sinon retombe sur une URI de développement codée en dur dans `src/create_app.py`.

Changer le mot de passe de la base :

```bash
docker compose exec database psql -U <USER> -d <DB> \
  -c "ALTER USER <USER> WITH PASSWORD 'nouveau';"
```

et mettre à jour `POSTGRES_PASSWORD` **et** `DATABASE_URL` dans `database.conf`.

Recréer la base de zéro (elle est réinitialisée, comptes à refaire) :

```bash
docker compose down -v && docker compose up -d --build
```

## Déployer / redéployer

```bash
cd ~/qcm_alchemy
git pull
docker compose up -d --build
curl -H 'Host: qcmqkzk.fr' http://localhost:443/   # test local
```

## Réinstallation complète de l'OS (le grand ménage)

1. Sauvegarder hors du VPS : `database.conf`, `monitor/tokens/`, le dump si la base compte.
2. Réinstaller Debian via le panneau OVH (l'IP ne change pas).
3. Mettre en place : SSH sur 44444 (clé uniquement), ufw (deny entrant, allow 44444), Docker, git.
4. Cloner le dépôt, restaurer `database.conf` et `monitor/tokens/`, puis `docker compose up -d --build`.
5. Tester : `curl -H 'Host: qcmqkzk.fr' http://localhost:443/`, puis le site en navigateur.

## Monitor

Rapport mail chaque nuit à 4h (app en vie, charge/RAM/disque, nb de comptes, connexions SSH 24h). Sujet "tout va bien" ou "PROBLÈME". Le jeton Gmail se rafraîchit seul ; s'il expire, régénérer `token.json` sur une machine avec navigateur.

## Pièges connus

- `docker compose up` seul ne rebuild pas l'image : après un changement de code ou de fichier copié dans l'image, ajouter `--build`.
- Un hash de mot de passe scrypt fait \~162 caractères : la colonne doit faire au moins 255.
- Debian ≥ 12 : le port SSH se change via `systemctl edit ssh.socket` (override `ListenStream`), pas seulement `sshd_config`.
