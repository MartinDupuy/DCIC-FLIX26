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

echo "[broker-init] Creando usuarios de servicios y configurando permisos con minimo privilegio..."

SERVICE_USERS="
catalog_service
recommender_service
user_service
llm_service
cleaning_agent
data_reader
data_writer
"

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

    # Asignar permisos estrictos de minimo privilegio (configure='^$' para todos)
    case "$user" in
        data_reader)
            write_regex="^(data\.read\.responses)$"
            read_regex="^(data\.read\.requests)$"
            ;;
        data_writer)
            write_regex="^(data\.write\.responses|system\.events|interactions\.dlq)$"
            read_regex="^(data\.write\.requests|interactions)$"
            ;;
        cleaning_agent)
            write_regex="^(system\.events|llm\.requests|data\.read\.requests|data\.write\.requests)$"
            read_regex="^(llm\.responses|data\.read\.responses|data\.write\.responses)$"
            ;;
        llm_service)
            write_regex="^(llm\.responses)$"
            read_regex="^(llm\.requests)$"
            ;;
        catalog_service)
            write_regex="^(data\.read\.requests)$"
            read_regex="^(data\.read\.responses|lifecycle\.catalog)$"
            ;;
        recommender_service)
            write_regex="^(system\.events|data\.read\.requests)$"
            read_regex="^(data\.read\.responses|lifecycle\.recommender)$"
            ;;
        user_service)
            write_regex="^(interactions|data\.read\.requests)$"
            read_regex="^(data\.read\.responses)$"
            ;;
        *)
            echo "[broker-init] Error: Usuario desconocido $user"
            exit 1
            ;;
    esac

    perm_payload=$(jq -n \
        --arg conf "^$" \
        --arg w "$write_regex" \
        --arg r "$read_regex" \
        '{configure: $conf, write: $w, read: $r}')

    curl -s -f -u "admin:$ADMIN_PASS" -H "Content-Type: application/json" -X PUT \
        "http://$RABBITMQ_HOST:$RABBITMQ_PORT/api/permissions/%2F/$user" \
        -d "$perm_payload" > /dev/null
done

echo "[broker-init] Inicializacion de RabbitMQ finalizada exitosamente."
