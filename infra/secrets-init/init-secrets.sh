#!/bin/sh
set -eu

SECRETS_DIR="${SECRETS_DIR:-/run/secrets}"
mkdir -p "$SECRETS_DIR"

echo "[secrets-init] Verificando secretos en $SECRETS_DIR..."

SECRETS="
mongo_root_password
mongo_reader_password
mongo_writer_password
rabbitmq_admin_password
catalog_service_password
recommender_service_password
user_service_password
llm_service_password
cleaning_agent_password
data_writer_password
catalog_token
recommender_token
user_service_token
cleaning_agent_token
llm_service_token
"

for secret in $SECRETS; do
    file="$SECRETS_DIR/$secret"
    if [ -f "$file" ]; then
        echo "[secrets-init] Secreto existente: $secret"
    else
        echo "[secrets-init] Generando nuevo secreto: $secret"
        openssl rand -hex 16 | tr -d '\r\n' > "$file"
        chmod 644 "$file"
    fi
done

echo "[secrets-init] Inicializacion de secretos completada exitosamente."
