# Etape 7 : image de l'interface web (Next.js).
# Construite par :  docker compose build frontend
FROM node:22-slim

ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
RUN chown node:node /app
USER node

# 1) Les dependances d'abord (gardees en cache si package-lock.json ne change pas).
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci

# 2) Le code, puis la construction du site.
COPY --chown=node:node . .
# Adresse de l'API vue par le NAVIGATEUR : elle est inscrite dans le site au moment du build.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN npm run build

ENV NODE_ENV=production
EXPOSE 3000
CMD ["node_modules/.bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
