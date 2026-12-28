# Front

Interface web du robot : connexion par compte Google, état du marché choisi (pourquoi le robot n'achète
pas, fréquences de gain), bascule manuel / automatique du compte réel, validation des signaux,
suivi et clôture des positions de tous les marchés. Une seule page, rafraîchie toutes les 30 secondes.

Vite + React + TypeScript, sans librairie d'interface. L'API est décrite dans le README principal.

## Développement

```bash
cd front
npm install
npm run dev        # http://localhost:5173, les appels /api sont relayés vers http://127.0.0.1:8000
npm run build      # vérifie les types puis génère dist/
```

`http://localhost:5173/signaux.html` est l'outil local de signaux (`python -m trdr.watch`, voir le README
principal) : seconde page, absente du build, ses appels `/watch` sont relayés vers `http://127.0.0.1:8010`.

## Déploiement

Le `Dockerfile` construit le front puis le sert avec Nginx (service `front` du `docker-compose.yml`,
sur `127.0.0.1:8080`). Le Nginx du serveur le publie à la racine du domaine (voir `deploy/nginx`).
