# 基础镜像与 npm 源可按部署环境替换，见 compose.server.yaml；不传参数时使用官方源。
ARG NODE_IMAGE=node:22-alpine
ARG NGINX_IMAGE=nginx:alpine

FROM ${NODE_IMAGE} AS build
WORKDIR /app
COPY package.json package-lock.json ./
ARG NPM_REGISTRY
RUN if [ -n "$NPM_REGISTRY" ]; then npm config set registry "$NPM_REGISTRY"; fi && npm ci
COPY . .
RUN npm run build
RUN find /app/dist/assets -type f \( -name '*.js' -o -name '*.css' \) -exec gzip -k -9 {} \;
RUN chmod -R a+rX /app/dist

FROM ${NGINX_IMAGE}
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
