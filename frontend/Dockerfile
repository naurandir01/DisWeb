FROM node:26-alpine AS build

WORKDIR /build

# Manifests seuls d'abord : la couche npm ci est réutilisée tant que les
# dépendances ne changent pas.
COPY package.json package-lock.json ./

# `npm ci` (et non `npm install --force`) : install reproductible,
# strictement conforme au lockfile.
# Note : si le démon Docker supporte BuildKit, on peut ajouter le cache
# npm en préfixant par `--mount=type=cache,target=/root/.npm`.
RUN npm ci

COPY . .

RUN npm run build

FROM nginx:stable-alpine

COPY --from=build /build/dist /usr/share/nginx/html

EXPOSE 80
ENTRYPOINT ["nginx", "-g", "daemon off;"]
