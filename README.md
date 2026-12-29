# trdr

Robot de trading sur les cours Kraken, avec une interface web pour valider les signaux et suivre les
positions. Un ou plusieurs marchés (ETH/USDT par défaut, EUR/USD ou toute autre paire Kraken au comptant),
chacun avec ses réglages. Deux comptes, chacun avec ses signaux et ses positions :

- **test** (toujours actif, toujours en mode automatique) : Kraken n'ayant pas de compte virtuel spot,
  les ordres sont simulés par le robot (au meilleur prix du carnet, frais Kraken déduits), sans clé API ;
- **réel** (optionnel, `REAL_ENABLED=true` et clés Kraken dans le `.env`) : vrais ordres sur Kraken.

## Fonctionnement

- **Marchés** : `MARKETS` liste les paires Kraken suivies. Chaque marché a ses signaux, ses positions et
  ses réglages : ceux du `.env`, sauf ceux qu'il redéfinit dans `MARKETS` (stratégie, sorties, montant,
  frais, source de l'historique). Un marché en échec (réseau, paire indisponible) ne bloque pas les autres.
  Les valeurs ci-dessous sont celles d'ETH/USDT.
- **Stratégie** : sur des bougies de 4 h, le robot achète les cassures dans une tendance haussière :
  clôture au-dessus de la moyenne mobile 200, au-dessus de la bande de Bollinger haute (20, 1 écart-type),
  et RSI 14 au-dessus de 70.
- **Achat** : ordre limite 0,5 % sous la clôture du signal, valable 12 h. S'il n'est pas atteint, le signal expire.
- **Sorties** : chaque position a un stop-loss (−4 %), un take-profit (+30 %) et une durée maximale (7 jours).
- **Taille** : montant fixe par trade (20, en devise de cotation : USDT pour ETH/USDT, USD pour EUR/USD)
  et nombre limité de positions ouvertes en même temps sur un marché (1).
- **Deux modes** pour le compte réel, à changer depuis l'interface (le compte test est toujours en `auto`) :
  - `manual` (par défaut) : le robot propose un signal, l'ordre limite attend ta validation
    (les 12 h de validité courent dès le signal) ;
  - `auto` : le robot place l'ordre seul.
- **Compte réel** : l'ordre limite est un ordre « immediate or cancel » renvoyé à Kraken à chaque passage
  du robot (toutes les 60 secondes) : exécuté au prix limite au plus si le carnet le permet à cet instant,
  sinon annulé aussitôt, rien ne reste en attente chez Kraken. En contrepartie, l'achat paie les frais
  « taker » (0,4 %) et un cours passé sous la limite entre deux passages n'est pas saisi.
- **Telegram** ne sert qu'aux notifications (signal, achat, vente, erreur, actualité importante).
- **Actualités ETH** (processus `news`, séparé du robot) : toutes les 5 minutes, lecture des flux RSS
  (The Block, Decrypt, Cointelegraph, Ethereum Foundation) filtrés sur Ethereum. Chaque nouvel article est
  noté par une IA (API compatible OpenAI, `NEWS_AI_*`) : impact sur le cours de 0 à 10, sens, résumé en
  français. Alerte Telegram à partir de `NEWS_ALERT_MIN_IMPACT`, sur les articles de moins de 2 h, sans
  répéter un événement déjà signalé. Les notes sont gardées en base pour les comparer plus tard au cours.
  Information seulement : aucun ordre n'en dépend.
- **État du marché** : à chaque passage, le robot publie pour l'interface, marché par marché, le cours et
  les conditions d'achat sur la dernière bougie clôturée et sur la bougie en cours. Une fois par jour, il
  calcule sur l'historique depuis 2021 (`HISTORY_SOURCE`) les fréquences de gain avec ses propres sorties : achat sur signal,
  achat au cours à n'importe quel moment, et achat au cours dans une situation comparable à celle du
  moment (cours face à la SMA 200, RSI par tranche de 10).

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
    news.py                      actualités ETH notées par l'IA (processus séparé)
    watch.py, model.py, dips.py, data/    outil local de signaux, hors robot (page signaux.html)
    api/                         API FastAPI et authentification
    models.py, db.py, config.py  tables, base, configuration
    migrations/                  migrations Alembic, appliquées au démarrage de l'API
  tests/
deploy/nginx/                    exemple de configuration Nginx
docker-compose.yml               db (PostgreSQL), api, bot, news, front
front/                           interface web (Vite + React), voir front/README.md
```

Le robot et l'API partagent le même code Python et la même base : l'API marque les signaux validés
et les positions à clôturer, le robot les traite à son passage suivant (toutes les 60 secondes).
L'API ne parle donc jamais à Kraken. La stratégie est évaluée une fois par bougie et par marché ; chaque
compte actif reçoit son propre signal et le traite selon son mode.

## Démarrage en local

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Créer le `.env` à partir de `.env.example` (dans `backend/` en local, à la racine pour Docker), puis :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # valeur de JWT_SECRET
uvicorn --factory trdr.api.main:create_app      # API sur http://127.0.0.1:8000, doc sur /api/docs
python -m trdr.bot                              # robot
python -m trdr.news                             # actualités ETH
```

Connexion : dans la console Google Cloud, créer un client OAuth « Application Web » avec pour origines
JavaScript autorisées `https://vps732052.ovh.net`, `http://localhost:5173` et `http://localhost`, sans URI
de redirection, puis renseigner `GOOGLE_CLIENT_ID` dans le `.env` (le secret client ne sert pas). Le seul
compte admis est `SUPER_ADMIN_EMAIL` dans `backend/trdr/api/auth.py`.

En local, la base est un fichier SQLite (`trdr.db`).

Interface web (Node 24) :

```bash
cd front
npm install
npm run dev                                     # http://localhost:5173, relaie /api vers l'API locale
```

## Backtest

```bash
python -m trdr.backtest --days 365                     # premier marché de MARKETS, historique public
python -m trdr.backtest --symbol EUR/USD --days 2000   # autre marché, avec ses réglages de MARKETS
python -m trdr.backtest --days 1500 --source binance   # historique d'une autre plateforme (nom ccxt)
python -m trdr.backtest --csv bougies.csv              # ou un fichier time,open,high,low,close,volume
```

Le backtest utilise les réglages du marché (`.env` et `MARKETS`). L'ordre limite est exécuté si le plus bas d'une bougie l'atteint
avant l'expiration du signal ; les frais sont de 0,25 % à l'achat (`MAKER_FEE_PCT`) et 0,4 % à la vente (`FEE_PCT`).

Résultats sur ETH/USDT (historique Binance, frais Kraken) : environ un trade toutes les 3 semaines,
+167 % sur 2021-2023 et +102 % sur 2024-2026 (rendement cumulé en réinvestissant tout le capital à chaque trade),
4 trades sur 10 gagnants, perte maximale de 40 %. Les réglages ont été choisis sur ces mêmes données :
il faut s'attendre à moins bien en conditions réelles.

Résultats sur EUR/USD (historique Bitstamp 4 h, mèches bornées à 0,5 %, frais Kraken des paires de devises :
0,2 % à l'achat et à la vente) : aucun réglage de cette stratégie n'est rentable. Sur 3 648 combinaisons
(RSI, bande, décalage de l'ordre, stop-loss, take-profit, durée), aucune n'est positive à l'achat sur
2021-2023, et la vente à découvert (testée en miroir, non développée) ne dépasse pas l'équilibre. Sans
frais, l'espérance par trade est proche de zéro. L'aller-retour coûte 0,4 % sur une paire qui varie
d'environ 1 % par semaine.

## Outil de signaux (local)

Page de consultation indépendante du robot : aucun ordre, aucun compte, aucune base, pas de Kraken.

```bash
cd backend && python -m trdr.watch    # serveur local, http://127.0.0.1:8010
cd front && npm run dev               # page : http://localhost:5173/signaux.html
```

Cours EUR/USD de Yahoo Finance (API publique non officielle, sans clé, marché fermé le week-end). La page
s'abonne au flux en direct de Yahoo (environ un cours par seconde) ; s'il se tait, elle relit toutes les
30 secondes le cours de l'API, mis à jour une fois par minute. Elle affiche ce cours, le graphique des bougies de 4 h
avec SMA 200, bandes de Bollinger et RSI, et pour chaque sens, achat et vente à découvert : les conditions
du moment, l'ordre ou la position simulés en cours, et le taux de réussite des signaux passés depuis 2010.

L'historique embarqué (`backend/trdr/data/eurusd_4h.csv.gz`, bougies Dukascopy de janvier 2010 à novembre 2026)
est prolongé par les 2 dernières années de Yahoo : il faudra le compléter avant novembre 2028.

Nasdaq 100 (`backend/trdr/dips.py`) : cours de l'ETF QQQ, bougies journalières depuis 1999 chez Yahoo, achat seul. Deux
règles achètent les replis, signal à la clôture et ordre à l'ouverture suivante, sans stop ni objectif :

- **clôture basse** : achat si la clôture est dans les 20 % bas de l'amplitude du jour, vente dès qu'elle repasse la moitié ;
- **RSI court** : achat si le RSI 3 est sous 30, vente dès que la clôture dépasse sa moyenne 5 jours.

Elles sont suivies à blanc depuis le 28 décembre 2026, comme le modèle ci-dessous : changer leurs réglages annule le
suivi. La page les compare à l'achat-conservation, qui a rapporté plus sur les trois dernières années.

Modèle combiné (`backend/trdr/model.py`) : une régression sur tous les indicateurs, réentraînée chaque 1er janvier
sur le passé seul, qui prend une position de 21 bougies quand sa prévision est forte. Il est suivi à blanc depuis
le 28 décembre 2026. Le suivi est recalculé à partir des cours, il n'y a donc rien à laisser tourner, mais changer
les réglages du modèle l'annule. Backtest 2014-2026 : 51 % de trades gagnants, +0,11 % en moyenne, mais échec du même
modèle sur AUD/USD : piste à confirmer, pas un avantage établi.

La vente à découvert est la stratégie d'achat appliquée au cours inversé : sa moyenne et sa bande diffèrent
de quelques dix-millièmes de celles du graphique. Marchés et réglages dans `WATCHED` (`backend/trdr/watch.py`) :
ordre à 0,2 % de la clôture, stop à 0,8 %, objectif à 2 %, 14 jours au plus. Les résultats
comptent 1 pip (0,01 %) par aller-retour, sans les frais de portage : avec les frais de Kraken, voir les résultats
EUR/USD ci-dessus. La page et son
serveur ne font pas partie du déploiement.

## API

Connexion : `POST /api/auth/google` avec `{"credential": "<jeton d'identité Google>"}` renvoie un jeton à
passer ensuite dans l'en-tête `Authorization: Bearer <jeton>`.

| Méthode | Chemin | Rôle |
| --- | --- | --- |
| GET | `/api/health` | état du service (sans authentification) |
| GET | `/api/auth/config` | identifiant client Google pour le bouton de connexion (sans authentification) |
| GET | `/api/status` | marchés suivis avec leurs réglages, et pour chaque compte : actif ou non, mode, signaux en attente |
| GET | `/api/market` | pour chaque marché : état publié par le robot et fréquences de gain |
| PUT | `/api/settings/mode` | `{"account": "real", "mode": "manual" ou "auto"}` (compte test toujours en `auto`) |
| GET | `/api/signals` | derniers signaux (`?account=test` par défaut, ou `real`) |
| POST | `/api/signals/{id}/approve` | valider un signal |
| POST | `/api/signals/{id}/reject` | ignorer un signal |
| GET | `/api/positions` | positions (`?account=`, `?status=open` ou `closed`) |
| POST | `/api/positions/{id}/close` | demander la clôture d'une position |
| GET | `/api/news` | dernières actualités ETH et leur note (`?limit=20`) |

## Déploiement (Docker)

Serveur : `vps732052.ovh.net` (interface sur https://vps732052.ovh.net/, API sur https://vps732052.ovh.net/api/).

```bash
cp .env.example .env    # compléter : POSTGRES_PASSWORD, GOOGLE_CLIENT_ID, JWT_SECRET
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

- Connexion par compte Google : l'API vérifie la signature et le destinataire du jeton d'identité, et
  n'accepte que le compte super admin fixé dans le code.
- Sans `GOOGLE_CLIENT_ID` et `JWT_SECRET`, l'API refuse toutes les connexions.
- Clé API Kraken du compte réel : uniquement « Query Funds » et « Create & Modify Orders », jamais de
  retrait. Le `.env` qui la contient ne quitte pas le serveur.

## Limites connues

- Le stop-loss et le take-profit sont surveillés par le robot (toutes les 60 secondes), sur le meilleur
  prix acheteur : si le robot est arrêté, les sorties ne sont plus déclenchées.
- Achat uniquement : pas de vente à découvert, y compris sur EUR/USD.
- EUR/USD chez Kraken : carnet mince, des transactions isolées s'écartent de plusieurs pour cent du cours.
  Les bougies de l'historique en gardent la trace (d'où `WICK_CAP_PCT` en backtest). Sur le compte réel,
  les achats se paient en USD (pas en USDT) : il faut un solde USD.
- Si le robot est coupé pendant un achat, le signal reste à l'état `executing` et une alerte est envoyée
  au redémarrage.
- Compte réel : la simulation ne tient pas compte du solde ; si le solde USDT est insuffisant, l'achat
  échoue et le signal passe en `failed`. Si le robot est coupé pendant un achat réel, vérifier chez Kraken
  qu'aucune position orpheline n'existe.
- Kraken ne fournit que ses 720 dernières bougies : le backtest prend son historique ailleurs
  (`HISTORY_SOURCE` : Bybit pour ETH/USDT, depuis mi-2021, écart moyen de 0,04 % avec Kraken ; Bitstamp pour
  EUR/USD, écart moyen de 0,01 % sur les clôtures). Les mèches peuvent différer un peu plus entre plateformes
  et déclencher ponctuellement un stop-loss d'un côté et pas de l'autre.
- La simulation ne tient pas compte du solde ni de la profondeur du carnet : à 20 USDT par ordre, l'écart
  avec un ordre réel est négligeable.
