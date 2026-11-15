FROM rabbitmq:4-management

USER root

RUN apt-get update && apt-get install -y --no-install-recommends curl jq && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY infra/rabbitmq/definitions.json /app/definitions.json
COPY infra/rabbitmq/init-broker.sh /app/init-broker.sh
RUN chmod +x /app/init-broker.sh

ENTRYPOINT ["/app/init-broker.sh"]
