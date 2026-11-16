FROM alpine:3.20

RUN apk add --no-cache openssl

WORKDIR /app
COPY infra/secrets-init/init-secrets.sh /app/init-secrets.sh
RUN chmod +x /app/init-secrets.sh

ENTRYPOINT ["/app/init-secrets.sh"]
