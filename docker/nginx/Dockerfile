# Imagen base configurable: en redes sin salida a Docker Hub se apunta a un
# registro interno (por ejemplo nexus.etecsa.cu:5000/library/nginx:1.27-alpine)
# con NGINX_IMAGE, sin tocar el Dockerfile.
ARG NGINX_IMAGE=nginx:1.27-alpine
FROM ${NGINX_IMAGE}

ARG APP_VERSION=0.0.0
ARG APP_COMMIT=

LABEL org.opencontainers.image.title="Ansible Control Center Nginx" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${APP_COMMIT}" \
      org.opencontainers.image.source="https://github.com/luisrignack/ansible-control-center"

RUN apk add --no-cache openssl curl

COPY default.conf /etc/nginx/conf.d/default.conf
COPY self-signed.sh /docker-entrypoint.d/40-self-signed.sh

RUN chmod +x /docker-entrypoint.d/40-self-signed.sh

EXPOSE 80 443

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fk https://127.0.0.1/healthz || exit 1
