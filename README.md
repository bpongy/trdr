# trdr

Robot de trading sur ETH/USDT sur les cours Kraken, avec une interface web pour valider les signaux
et suivre les positions. Deux comptes, chacun avec son mode, ses signaux et ses positions :

- **test** (toujours actif) : Kraken n'ayant pas de compte virtuel spot, les ordres sont simulés par
  le robot (au meilleur prix du carnet, frais Kraken déduits), sans clé API ;
- **réel** (optionnel, `REAL_ENABLED=true` et clés Kraken dans le `.env`) : vrais ordres sur Kraken.

## Fonctionnement

- **Stratégie** : sur des bougies de 4 h, le robot achète les cassures dans une tendance haussière :
  clôture au-dessus de la moyenne mobile 200, au-dessus de la bande de Bollinger haute (20, 1 écart-type),
  et RSI 14 au-dessus de 70.
- **Achat** : ordre limite 0,5 % sous la clôture du signal, valable 12 h. S'il n'est pas atteint, le signal expire.
- **Sorties** : chaque position a un stop-loss (−4 %), un take-profit (+30 %) et une durée maximale (7 jours).
- **Taille** : montant fixe par trade (20 USDT) et nombre limité de positions ouvertes en même temps (1).
- **Deux modes**, par compte, à changer depuis l'interface :
  - `manual` (par défaut) : le robot propose un signal, l'ordre limite attend ta validation
    (les 12 h de validité courent dès le signal) ;
  - `auto` : le robot place l'ordre seul.
- **Compte réel** : l'ordre limite est un ordre « immediate or cancel » renvoyé à Kraken à chaque passage
  du robot (toutes les 60 secondes) : exécuté au prix limite au plus si le carnet le permet à cet instant,
  sinon annulé aussitôt, rien ne reste en attente chez Kraken. En contrepartie, l'achat paie les frais
  « taker » (0,4 %) et un cours passé sous la limite entre deux passages n'est pas saisi.
- **Telegram** ne sert qu'aux notifications (signal, achat, vente, erreur).

Toutes ces valeurs se règlent dans le `.env` (voir `.env.example`).

## Structure

```
backend/
  trdr/
    strategy.py, indicators.py   stratégie et indicateurs
    backtest.py                  backtest sur historique
    bot.py                       boucle du robot (seul processus qui passe les ordres)
    exchange.py                  cours Kraken, ordres simulés (test) ou réels (réel)
    notifier.py                  notifications Telegram
    api/                         API FastAPI et authentification
    models.py, db.py, config.py  tables, base, configuration
    migrations/                  migrations Alembic, appliquées au démarrage de l'API
  tests/
deploy/nginx/                    exemple de configuration Nginx
docker-compose.yml               db (PostgreSQL), api, bot, front
front/                           interface web (Vite + React), voir front/README.md
```

Le robot et l'API partagent le même code Python et la même base : l'API marque les signaux validés
et les positions à clôturer, le robot les traite à son passage suivant (toutes les 60 secondes).
L'API ne parle donc jamais à Kraken. La stratégie est évaluée une fois par bougie ; chaque compte actif
reçoit son propre signal et le traite selon son mode.

## Démarrage en local

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Créer le `.env` à partir de `.env.example` (dans `backend/` en local, à la racine pour Docker), puis :

```bash
python -m trdr.cli init-auth                    # mot de passe + clé Google Authenticator
uvicorn --factory trdr.api.main:create_app      # API sur http://127.0.0.1:8000, doc sur /api/docs
python -m trdr.bot                              # robot
```

En local, la base est un fichier SQLite (`trdr.db`).

Interface web (Node 24) :

```bash
cd front
npm install
npm run dev                                     # http://localhost:5173, relaie /api vers l'API locale
```

## Backtest

```bash
python -m trdr.backtest --days 365                     # télécharge l'historique public Bybit
python -m trdr.backtest --days 1500 --source binance   # ou d'une autre plateforme (nom ccxt)
python -m trdr.backtest --csv bougies.csv              # ou un fichier time,open,high,low,close,volume
```

Le backtest utilise les paramètres du `.env`. L'ordre limite est exécuté si le plus bas d'une bougie l'atteint
avant l'expiration du signal ; les frais sont de 0,25 % à l'achat (`MAKER_FEE_PCT`) et 0,4 % à la vente (`FEE_PCT`).

Résultats sur ETH/USDT (historique Binance, frais Kraken) : environ un trade toutes les 3 semaines,
+167 % sur 2021-2023 et +102 % sur 2024-2026 (rendement cumulé en réinvestissant tout le capital à chaque trade),
4 trades sur 10 gagnants, perte maximale de 40 %. Les réglages ont été choisis sur ces mêmes données :
il faut s'attendre à moins bien en conditions réelles.

## API

Connexion : `POST /api/auth/login` avec `{"password": "...", "code": "123456"}` renvoie un jeton à passer
ensuite dans l'en-tête `Authorization: Bearer <jeton>`.

| Méthode | Chemin | Rôle |
| --- | --- | --- |
| GET | `/api/health` | état du service (sans authentification) |
| GET | `/api/status` | marché, et pour chaque compte : actif ou non, mode, positions ouvertes, signaux en attente |
| PUT | `/api/settings/mode` | `{"account": "test" ou "real", "mode": "manual" ou "auto"}` |
| GET | `/api/signals` | derniers signaux (`?account=test` par défaut, ou `real`) |
| POST | `/api/signals/{id}/approve` | valider un signal |
| POST | `/api/signals/{id}/reject` | ignorer un signal |
| GET | `/api/positions` | positions (`?account=`, `?status=open` ou `closed`) |
| POST | `/api/positions/{id}/close` | demander la clôture d'une position |

## Déploiement (Docker)

Serveur : `vps732052.ovh.net` (interface sur https://vps732052.ovh.net/, API sur https://vps732052.ovh.net/api/).

```bash
cp .env.example .env    # compléter, y compris POSTGRES_PASSWORD
docker compose run --rm api python -m trdr.cli init-auth    # puis coller les trois lignes dans .env
docker compose up -d --build
```

L'API écoute sur `127.0.0.1:8000` et le front sur `127.0.0.1:8080`. Le HTTPS est assuré par le Nginx
du serveur : voir `deploy/nginx/trdr.conf.example`.

### Migrations

Les tables sont gérées par Alembic (`backend/trdr/migrations/`). L'API applique les migrations manquantes
au démarrage ; une base créée avant Alembic est reprise telle quelle. À la main :

```bash
cd backend
alembic upgrade head                                   # base du .env
alembic revision -m "description"                      # nouvelle migration, à écrire
```

## Sécurité

- Connexion par mot de passe et code Google Authenticator ; un code ne sert qu'une fois,
  et cinq échecs bloquent la connexion pendant 15 minutes.
- Sans les trois variables d'authentification, l'API refuse toutes les connexions.
- Clé API Kraken du compte réel : uniquement « Query Funds » et « Create & Modify Orders », jamais de
  retrait. Le `.env` qui la contient ne quitte pas le serveur.

## Limites connues

- Le stop-loss et le take-profit sont surveillés par le robot (toutes les 60 secondes) : si le robot est
  arrêté, les sorties ne sont plus déclenchées.
- Si le robot est coupé pendant un achat, le signal reste à l'état `executing` et une alerte est envoyée
  au redémarrage.
- Compte réel : la simulation ne tient pas compte du solde ; si le solde USDT est insuffisant, l'achat
  échoue et le signal passe en `failed`. Si le robot est coupé pendant un achat réel, vérifier chez Kraken
  qu'aucune position orpheline n'existe.
- Kraken ne fournit que ses 720 dernières bougies : le backtest prend son historique chez Bybit (ETH/USDT
  depuis mi-2021, écart moyen de 0,04 % avec Kraken). Les mèches peuvent différer un peu plus entre plateformes
  et déclencher ponctuellement un stop-loss d'un côté et pas de l'autre.
- La simulation ne tient pas compte du solde ni de la profondeur du carnet : à 20 USDT par ordre, l'écart
  avec un ordre réel est négligeable.
