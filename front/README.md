# Front

Interface web du robot : connexion (mot de passe + Google Authenticator), bascule manuel / automatique,
validation des signaux, suivi et clôture des positions. Une seule page, rafraîchie toutes les 30 secondes.

Vite + React + TypeScript, sans librairie d'interface. L'API est décrite dans le README principal.

## Développement

```bash
cd front
npm install
npm run dev        # http://localhost:5173, les appels /api sont relayés vers http://127.0.0.1:8000
npm run build      # vérifie les types puis génère dist/
```

## Déploiement

Le `Dockerfile` construit le front puis le sert avec Nginx (service `front` du `docker-compose.yml`,
sur `127.0.0.1:8080`). Le Nginx du serveur le publie à la racine du domaine (voir `deploy/nginx`).
