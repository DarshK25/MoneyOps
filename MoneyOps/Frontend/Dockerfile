# ─────────────────────────────────────────────────────────────
#  Frontend Dockerfile — React/Vite (production build)
# ─────────────────────────────────────────────────────────────

# Stage 1: Build
FROM node:20-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci && npm install --no-save @rollup/rollup-linux-x64-musl@$(node -p "require('/app/node_modules/rollup/package.json').version")
COPY . .
RUN npm run build

# Stage 2: Serve with nginx
FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
