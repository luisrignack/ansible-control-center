#!/bin/sh
# Entrypoint de Nginx sin privilegios.
# Genera el certificado autofirmado si falta y prepara los temporales en /tmp.
set -eu

mkdir -p /tmp/client_body /tmp/proxy /tmp/fastcgi /tmp/uwsgi /tmp/scgi

if ! /usr/local/bin/self-signed.sh; then
    echo "[nginx] No se pudo preparar el certificado TLS en /etc/nginx/certs." >&2
    echo "[nginx] Con el contenedor sin privilegios, ./certs del host debe ser" >&2
    echo "[nginx] escribible por uid 101 (por ejemplo: sudo chown -R 101:101 certs)." >&2
    exit 1
fi

exec "$@"
