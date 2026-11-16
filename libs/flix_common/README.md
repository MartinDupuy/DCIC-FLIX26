# flix_common

Paquete común compartido por los microservicios de **DCIC-Flix26**.

Incluye:
- `secrets`: Lectura de secretos desde archivos montados (`/run/secrets/`).
- `logger`: Configuración homogénea de logs para stdout.
- `health`: Helper y modelos para endpoints de `/health`.
- `messaging`: Constantes de RabbitMQ y modelo base de mensaje (`BaseMessage`).
