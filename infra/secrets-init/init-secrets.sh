#!/bin/sh
set -eu
umask 077

MASTER_SECRETS_DIR="${MASTER_SECRETS_DIR:-/secrets/master}"
mkdir -p "$MASTER_SECRETS_DIR"

echo "[secrets-init] Verificando secretos maestros en $MASTER_SECRETS_DIR..."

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
    file="$MASTER_SECRETS_DIR/$secret"
    if [ -f "$file" ]; then
        echo "[secrets-init] Secreto existente: $secret"
    else
        echo "[secrets-init] Generando nuevo secreto: $secret"
        openssl rand -hex 16 | tr -d '\r\n' > "$file"
        chmod 600 "$file"
    fi
done

echo "[secrets-init] Distribuyendo secretos por servicio..."

distribute() {
    target_dir="$1"
    shift
    mkdir -p "$target_dir"
    chmod 755 "$target_dir"
    for sec in "$@"; do
        cp -f "$MASTER_SECRETS_DIR/$sec" "$target_dir/$sec"
        chmod 644 "$target_dir/$sec"
    done
}

distribute "/secrets/mongo" \
    mongo_root_password \
    mongo_reader_password \
    mongo_writer_password

distribute "/secrets/rabbitmq" \
    rabbitmq_admin_password

distribute "/secrets/broker_init" \
    rabbitmq_admin_password \
    catalog_service_password \
    recommender_service_password \
    user_service_password \
    llm_service_password \
    cleaning_agent_password \
    data_writer_password

distribute "/secrets/catalog" \
    catalog_service_password \
    catalog_token

distribute "/secrets/recommender" \
    recommender_service_password \
    recommender_token

distribute "/secrets/user" \
    user_service_password \
    user_service_token

distribute "/secrets/llm" \
    llm_service_password \
    llm_service_token

distribute "/secrets/gateway" \
    llm_service_token

distribute "/secrets/cleaning" \
    cleaning_agent_password \
    cleaning_agent_token

distribute "/secrets/reader" \
    mongo_reader_password \
    catalog_token \
    recommender_token \
    user_service_token \
    cleaning_agent_token

distribute "/secrets/writer" \
    mongo_writer_password \
    data_writer_password \
    cleaning_agent_token

# Retrocompatibilidad con /run/secrets si está montado
if [ -d "/run/secrets" ] && [ "${SECRETS_DIR:-/run/secrets}" = "/run/secrets" ]; then
    chmod 755 "/run/secrets" 2>/dev/null || true
    for secret in $SECRETS; do
        cp -f "$MASTER_SECRETS_DIR/$secret" "/run/secrets/$secret"
        chmod 644 "/run/secrets/$secret"
    done
fi

echo "[secrets-init] Inicializacion y segmentacion de secretos completada exitosamente."
