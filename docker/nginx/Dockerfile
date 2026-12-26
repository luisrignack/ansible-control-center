# Imagen base fijada por digest (L2).
ARG NGINX_IMAGE=nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
FROM ${NGINX_IMAGE}

ARG APP_VERSION=0.0.0
ARG APP_COMMIT=

LABEL org.opencontainers.image.title="Plataforma de automatización de tareas Nginx" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${APP_COMMIT}" \
      org.opencontainers.image.source="https://github.com/luisrignack/ansible-control-center"

RUN apk add --no-cache openssl curl \
    && install -d -o nginx -g nginx -m 0700 /etc/nginx/certs

COPY nginx.conf /etc/nginx/nginx.conf
COPY default.conf /etc/nginx/conf.d/default.conf
COPY self-signed.sh /usr/local/bin/self-signed.sh
COPY entrypoint.sh /usr/local/bin/entrypoint.sh

RUN chmod +x /usr/local/bin/self-signed.sh /usr/local/bin/entrypoint.sh

# Proceso sin privilegios (uid/gid 101 en Alpine). Los puertos 8080/8443 no
# requieren CAP_NET_BIND_SERVICE y el host los publica como 80/443.
USER nginx

EXPOSE 8080 8443

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fk https://127.0.0.1:8443/healthz || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
