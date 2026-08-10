# Artemis frontend — Svelte 5 + Vite dev server.
#
# Development only. It runs `vite dev`, not a production build: there is no
# deployment target chosen yet, so there is nothing to tune a production image
# against. See README.md.
FROM docker.io/library/node:22-alpine

WORKDIR /app

# package.json + package-lock.json first, so a source edit does not invalidate
# the dependency layer. `npm ci` needs the lockfile and installs exactly it.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173

# --host 0.0.0.0 is required: Vite binds 127.0.0.1 by default, which inside a
# container means the container's own loopback and is unreachable from the
# host. This is passed as an argument rather than set in vite.config.ts because
# that file belongs to Person 2 (frontend).
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
