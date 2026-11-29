FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
RUN find /app/dist/assets -type f \( -name '*.js' -o -name '*.css' \) -exec gzip -k -9 {} \;
RUN chmod -R a+rX /app/dist

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
