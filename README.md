# trdr

Page locale de signaux d'achat sur le Nasdaq 100 et sur ETH. Elle lit des cours publics et simule des règles
d'achat : aucun ordre n'est passé, il n'y a ni compte, ni clé, ni base de données, ni serveur à déployer.

## Lancer

```bash
cd front
npm install
npm run dev        # http://localhost:5173 (ETH : http://localhost:5173/?symbol=ETH)
```

Node 24. `npm run build` vérifie les types et construit `dist/`, `npm run preview` sert ce build en local.

## Ce que montre la page

Pour chaque marché :

- le cours en direct et un graphique (cours, moyenne mobile, RSI, signaux d'achat passés), sur la dernière semaine
  ou sur une période plus longue. Pour le Nasdaq, la semaine est tracée avec un cours toutes les 30 minutes ;
- une boîte « Signal d'achat » : y a-t-il un signal, et pour chaque règle la part d'achats gagnants dans le passé ;
- le suivi à blanc : les résultats des règles depuis qu'elles sont figées, sans argent ;
- les derniers achats simulés, et le rendement de chaque règle comparé au fait de garder le marché sans rien faire ;
- pour le Nasdaq, les derniers titres d'actualité de trois sources en anglais (Yahoo Finance, CNBC, Wall Street
  Journal), pour comprendre un mouvement avant de décider. Une pastille
  donne le ton de chaque titre (verte ou rouge, jusqu'à trois), estimé d'après ses mots, sans IA : un indice, pas un avis.

## Marchés et règles

Achat uniquement. Le signal se lit à la clôture d'une bougie.

**Nasdaq 100** (ETF QQQ, bougies journalières depuis 1999), achat des replis, sans stop ni objectif, exécution à
l'ouverture suivante :

- **Clôture basse** : achat si la clôture est dans les 20 % bas de l'amplitude du jour, vente dès qu'elle repasse la moitié ;
- **RSI court** : achat si le RSI 3 est sous 30, vente dès que la clôture dépasse sa moyenne 5 jours.

**ETH** (ETH/USDT, bougies de 4 h depuis 2021), achat des cassures :

- **Cassure** : clôture au-dessus de la moyenne 200, au-dessus de la bande de Bollinger haute (20, 1 écart-type) et
  RSI 14 au-dessus de 70. Ordre d'achat 0,5 % sous la clôture, valable 12 h. Vente au stop (-4 %), à l'objectif
  (+30 %) ou après 7 jours.

Les réglages sont figés : le suivi à blanc court depuis le 28 décembre 2026 (Nasdaq) et le 29 décembre 2026 (ETH).
Il est recalculé à partir des cours, il n'y a donc rien à laisser tourner, mais changer un réglage l'annule.

## Résultats passés

Au 29 décembre 2026, frais déduits, sans levier :

| Règle | Depuis | Achats gagnants | Résultat moyen | Trades |
|---|---|---|---|---|
| Nasdaq, clôture basse | 1999 | 63 % | +0,34 % | 1 022 |
| Nasdaq, RSI court | 1999 | 69 % | +0,54 % | 529 |
| ETH, cassure | 2021 | 41 % | +2,24 % | 93 |

À lire avec prudence :

- les règles ont été choisies en partie sur ces mêmes données, il faut s'attendre à moins bien ;
- gagner souvent ne veut pas dire gagner beaucoup : sur 3 ans, garder QQQ a rapporté plus que les deux règles du
  Nasdaq, qui réduisent surtout les pertes. La page affiche cette comparaison ;
- ETH gagne moins souvent mais plus gros, sur peu de trades et avec de fortes baisses en cours de route.

Écarté après tests : EUR/USD (26 868 réglages, aucun ne fait mieux que le hasard après coûts) et, sur le Nasdaq,
la cassure utilisée pour ETH.

## Sources des cours et des actualités

- **Yahoo Finance** (Nasdaq : cours journaliers, cours à 30 minutes de la semaine, actualités) : API publique non
  officielle, sans clé. Yahoo refuse les appels venant d'un navigateur : le serveur de Vite les relaie sous `/yahoo`
  (voir `front/vite.config.ts`), sans rien transmettre du navigateur. Le cours en direct vient du flux de Yahoo
  pendant la séance américaine.
- **Binance** (ETH) : API publique, lue directement par le navigateur, sans compte.
- **CNBC** (à la une) et **Wall Street Journal** (rubrique marchés) : flux RSS publics, lus directement par le
  navigateur. Seuls les titres sont affichés ; les articles du Wall Street Journal sont réservés aux abonnés.

La page ne fonctionne donc qu'avec `npm run dev` ou `npm run preview`. La publier demanderait un relais équivalent
côté serveur et une protection d'accès.

## Structure

```
front/
  index.html, vite.config.ts   page et relais Yahoo
  src/
    App.tsx                    page : cours, boîte de signal, actualités, achats simulés
    Chart.tsx                  graphique (SVG, sans librairie)
    nasdaq.ts, eth.ts          un marché par fichier : réglages, règles, simulation
    indicators.ts              moyenne mobile, Bollinger, RSI, rendements
    feeds.ts                   lecture de Yahoo Finance, de Binance et des flux RSS
    sentiment.ts               ton d'un titre d'actualité, d'après ses mots
    format.ts, types.ts, styles.css
AGENTS.md                      consignes pour les agents de code
```

## Historique

Jusqu'au commit `4ec7222`, le projet contenait un robot de trading en Python (Kraken, comptes test et réel,
notifications Telegram, actualités notées par IA, connexion Google) et un outil de signaux EUR/USD. Tout cela a
été retiré le 29 décembre 2026 au profit de cette page. Les calculs repris ici ont été comparés à l'ancienne
version Python : mêmes trades, au centime près.

## Suite prévue

Consolidation de l'existant, puis une aide par IA avec la clé de l'utilisateur (BYOK).
