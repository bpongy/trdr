# Consignes pour les agents de code

## Le projet

Page locale de signaux d'achat (Nasdaq 100 et ETH), en lecture seule. Vite + React + TypeScript dans `front/`,
sans backend. Le README décrit les règles, les sources et la structure.

## Lancer et vérifier

```bash
cd front
npm install
npm run dev      # http://localhost:5173, ETH : ?symbol=ETH
npm run build    # types (tsc) puis build : la seule vérification automatique
```

Il n'y a pas de tests. Après un changement : `npm run build`, puis charger la page sur les deux marchés et
regarder la console du navigateur.

## Limites à ne pas franchir

- Aucun ordre, aucun compte, aucune clé de plateforme, aucune notification envoyée. La page lit des cours publics,
  rien d'autre.
- Achat uniquement : pas de vente à découvert, de marge ni de levier.
- Ne pas changer les réglages des règles (constantes en tête de `front/src/nasdaq.ts` et `front/src/eth.ts`) sans
  demande : le suivi à blanc repart de zéro.
- Une nouvelle règle ne s'affiche que si elle fait mieux que des achats placés au hasard, tient sur une période
  qui n'a pas servi à la choisir, et est comparée au fait de garder le marché.
- Les appels à Yahoo passent par le relais `/yahoo` de `front/vite.config.ts`, qui ne transmet ni cookie ni
  origine. Ne pas l'ouvrir à d'autres hôtes.
- Clé d'IA de l'utilisateur (BYOK, à venir) : jamais dans le dépôt, envoyée seulement au fournisseur choisi.

## Conventions

- Textes de l'interface en français simple, sans jargon de trading inutile.
- Pas de librairie pour ce que le navigateur fait déjà : le graphique est en SVG, les indicateurs sont dans
  `indicators.ts`.
- Un marché par fichier, qui expose un objet `Market` (`types.ts`). Ajouter un marché : un fichier et une ligne
  dans `MARKETS` (`App.tsx`).
- Commentaires et commits en français. Pas de commit ni de push sans demande.
