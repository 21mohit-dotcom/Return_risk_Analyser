# Development image for the dashboard: runs the Vite dev server with live reload.
# docker compose mounts ./frontend/src into the container, so edits on your laptop
# show up in the browser at once. (Phase 5 builds static files for Vercel instead.)
FROM node:22-alpine
WORKDIR /app

# Install packages first, in their own layer: Docker reuses it until
# package.json or package-lock.json change, so rebuilds take seconds.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
