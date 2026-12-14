# 1. build the static pages
FROM python:3.13-alpine AS build
ARG SITE_URL=https://medieval.tutla.net
ENV SITE_URL=$SITE_URL
WORKDIR /src
COPY data/library.json data/
COPY site site
RUN python site/build.py

# 2. serve them. The PNGs are not in the image: docker/assets.sh downloads the
#    release zips into the /data volume when the container first starts.
FROM nginx:1.31-alpine
RUN apk add --no-cache curl zip unzip libwebp-tools
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/assets.sh /docker-entrypoint.d/50-assets.sh
RUN chmod 755 /docker-entrypoint.d/50-assets.sh
COPY data/SHA256SUMS CREDITS.md data/library.json /opt/pack/
COPY thumbs /srv/site/thumbs
COPY --from=build /src/dist /srv/site
COPY --from=build /src/previews.txt /opt/previews.txt
VOLUME /data
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD curl -fsS -o /dev/null http://127.0.0.1/healthz || exit 1
