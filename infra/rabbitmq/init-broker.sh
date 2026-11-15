#!/bin/sh
set -eu

RABBITMQ_HOST="${RABBITMQ_HOST:-rabbitmq}"
RABBITMQ_PORT="${RABBITMQ_PORT:-15672}"
SECRETS_DIR="${SECRETS_DIR:-/run/secrets}"

echo "[broker-init] Leyendo credenciales de administrador..."
ADMIN_PASS=$(cat "$SECRETS_DIR/rabbitmq_admin_password" | tr -d '\r\n')

echo "[broker-init] Esperando a que RabbitMQ responda en http://$RABBITMQ_HOST:$RABBITMQ_PORT..."
until curl -s -f -u "admin:$ADMIN_PASS" "http://$RABBITMQ_HOST:$RABBITMQ_PORT/api/overview" > /dev/null; do
    sleep 2
done

echo "[broker-init] Importando topologia desde definitions.json..."
curl -s -f -u "admin:$ADMIN_PASS" -H "Content-Type: application/json" -X POST \
    "http://$RABBITMQ_HOST:$RABBITMQ_PORT/api/definitions" \
    -d @/app/definitions.json

echo "[broker-init] Creando usuarios de servicios y configurando permisos..."

SERVICE_USERS="
catalog_service
recommender_service
user_service
llm_service
cleaning_agent
data_reader
data_writer
"

RESOURCE_REGEX="^(system\.events|raw-data|cleaned-data|recommendations|catalog-updates)$"
PERM_PAYLOAD=$(jq -n \
    --arg conf "^$" \
    --arg res "$RESOURCE_REGEX" \
    '{configure: $conf, write: $res, read: $res}')

for user in $SERVICE_USERS; do
    secret_file="$SECRETS_DIR/${user}_password"
    if [ ! -f "$secret_file" ]; then
        echo "[broker-init] Error: No se encontro el archivo de secreto $secret_file"
        exit 1
    fi
    pass=$(cat "$secret_file" | tr -d '\r\n')

    echo "[broker-init] Configurando usuario: $user"
    user_payload=$(jq -n --arg p "$pass" '{password: $p, tags: ""}')

    # Crear o actualizar usuario
    curl -s -f -u "admin:$ADMIN_PASS" -H "Content-Type: application/json" -X PUT \
        "http://$RABBITMQ_HOST:$RABBITMQ_PORT/api/users/$user" \
        -d "$user_payload" > /dev/null

    # Configurar permisos restringidos: configure='^$' (no puede crear colas), write y read acotados
    curl -s -f -u "admin:$ADMIN_PASS" -H "Content-Type: application/json" -X PUT \
        "http://$RABBITMQ_HOST:$RABBITMQ_PORT/api/permissions/%2F/$user" \
        -d "$PERM_PAYLOAD" > /dev/null
done

echo "[broker-init] Inicializacion de RabbitMQ finalizada exitosamente."
