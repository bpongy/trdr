# Construit le front puis le sert en statique. Le HTTPS et le routage vers l'API
# restent assurés par le Nginx du serveur (voir deploy/nginx).
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
