ARG NODE_BASE_IMAGE=abashiri-shared-images.azurecr.io/base/node:22-alpine
ARG NGINX_BASE_IMAGE=abashiri-shared-images.azurecr.io/base/nginx-unprivileged:1.27-alpine
FROM ${NODE_BASE_IMAGE} AS build

WORKDIR /app
ARG VITE_API_URL=/
ENV VITE_API_URL=$VITE_API_URL
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM ${NGINX_BASE_IMAGE}

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
EXPOSE 8080
