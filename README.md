# DCIC-Flix26

Plataforma de streaming y recomendación de películas del DCIC. Esqueleto distribuido de microservicios basado en eventos con Docker Compose.

---

## 📋 Requisitos previos

- **Docker** 24.0+ y **Docker Compose** v2.20+
- **Python** 3.10+ (opcional, para ejecutar la suite de verificación de redes en el host sin entrar a los contenedores)

---

## 🚀 Inicio rápido

### 1. Clonar y arrancar en frío

```bash
# Arrancar todos los servicios desde cero construyendo las imágenes
docker compose up --build -d
```

El arranque inicial es 100% desatendido:
1. `secrets-init` genera 11 contraseñas criptográficas seguras en el volumen `secrets_data`.
2. `mongo` importa automáticamente las 19.842 películas y 61.488 reseñas y crea los usuarios con roles `reader_user` (solo lectura) y `writer_user` (lectura y escritura).
3. `rabbitmq` inicializa y `broker-init` declara el exchange topic `system.events`, las 4 colas de datos y crea los usuarios para cada servicio.
4. Todos los microservicios arrancan en el orden correcto guiados por sus condiciones de salud (`service_healthy`).

### 2. Acceso a la aplicación

- **Frontend (SPA en React + Nginx):** [http://localhost:8080](http://localhost:8080)
- **Dashboard de estado:** [http://localhost:8080/](http://localhost:8080/)
- **Panel de auditoría:** [http://localhost:8080/audit](http://localhost:8080/audit)
- **Estado del API Gateway (vía proxy inverso):** [http://localhost:8080/api/status](http://localhost:8080/api/status)

> **Nota:** El puerto `8080` del frontend es el **único** puerto expuesto hacia el host en todo el sistema. Las bases de datos, el broker de mensajería y los servicios de dominio están totalmente aislados dentro de redes Docker internas.

---

## 🛑 Detención y persistencia

### Detener preservando volúmenes (segundo arranque rápido)

```bash
docker compose down
```

Al volver a ejecutar `docker compose up -d`:
- Las contraseñas en `secrets_data` persisten intactas (mismos hashes).
- Los datos de MongoDB en `mongo_data` y las colas de RabbitMQ en `rabbitmq_data` no se pierden ni se reimportan.

### Reinicio limpio desde cero

Para destruir los volúmenes, secretos y bases de datos y volver al estado inicial puro:

```bash
docker compose down -v
docker compose up --build -d
```

---

## 🔍 Verificación automatizada de redes y aislamiento

El proyecto incluye una suite automatizada multiplataforma con 57 aserciones de seguridad:

```bash
# Ejecutable directamente con Python
python scripts/verify_network.py

# O en entornos Linux / macOS / Git Bash
./scripts/verify-network.sh
```

La suite valida:
- **Capa estática:** inspecciona `docker compose config` verificando que cada servicio esté únicamente en las redes autorizadas y que ningún contenedor interno publique puertos en el host.
- **Sondas dinámicas:** ejecuta pruebas de resolución DNS y de conectividad TCP directa por IP (usando las IPs reales asignadas por Docker) para garantizar el aislamiento físico entre redes bridge.
- **Controles positivos y negativos:** verifica conectividad autorizada (p. ej. `llm-service` hacia internet) y aislamiento estricto (p. ej. `frontend` y servicios de dominio inalcanzables hacia MongoDB y RabbitMQ).

---

## 🏗️ Arquitectura y Topología de Redes

```
                   [ Host / Usuario ]
                           │
                     :8080 │ (Único puerto publicado)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ RED EDGE                                                    │
│   ┌─────────────────┐             ┌─────────────────────┐   │
│   │  flix-frontend  │ ──────────> │   flix-api-gateway  │   │
│   └─────────────────┘             └──────────┬──────────┘   │
└──────────────────────────────────────────────┼──────────────┘
                                               │
┌──────────────────────────────────────────────┼──────────────┐
│ RED BACKEND (internal)                       │              │
│   ┌───────────────────────────┬──────────────┴──────────┐   │
│   ▼                           ▼                         ▼   │
│ ┌───────────────────────┐   ┌───────────────────────┐   │   │
│ │ flix-catalog-service  │   │ flix-user-service     │   │   │
│ └──────────┬────────────┘   └──────────┬────────────┘   │   │
│            │                           │                │   │
│   ┌────────┴────────────┐   ┌──────────┴────────────┐   │   │
│   ▼                     │   ▼                       │   │   │
│ ┌───────────────────────┴─┐ ┌───────────────────────┴─┐ │   │
│ │ flix-recommender-service│ │ flix-llm-service        │ │   │
│ └──────────┬──────────────┘ └──────────┬────────────┬─┘ │   │
└────────────┼───────────────────────────┼────────────┼───┘   │
             │                           │            │       │
┌────────────┼───────────────────────────┼────────────┼───────┼┐
│ RED EGRESS │                           │            ▼       ││
│            │                           │     [ Internet ]   ││
└────────────┼───────────────────────────┼────────────────────┼┘
             │                           │                    │
┌────────────┼───────────────────────────┼────────────────────┴┐
│ RED MESSAGING (internal)               │                     │
│   ┌────────┴───────────────────────────┴────────────────┐    │
│   ▼                                                     ▼    │
│ ┌───────────────────────┐             ┌────────────────────┐ │
│ │  flix-cleaning-agent  │             │   flix-rabbitmq    │ │
│ └───────────────────────┘             └─────────┬──────────┘ │
│   ┌─────────────────────────────────────────────┤            │
│   ▼                                             ▼            │
│ ┌───────────────────────┐             ┌────────────────────┐ │
│ │   flix-data-reader    │             │  flix-data-writer  │ │
│ └──────────┬────────────┘             └─────────┬──────────┘ │
└────────────┼────────────────────────────────────┼────────────┘
             │                                    │
┌────────────┼────────────────────────────────────┼────────────┐
│ RED DATA (internal)                             │            │
│   ┌────────┴────────────────────────────────────┴───────┐    │
│   ▼                                                     ▼    │
│ ┌──────────────────────────────────────────────────────────┐ │
│ │                       flix-mongo                         │ │
│ └──────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
```

### Justificación de las redes

1. **`edge` (pública controlada):** Conecta el cliente externo con la SPA de frontend. Solo el frontend expone el puerto `8080` al host. El API Gateway vive en `edge` y `backend`, actuando como único punto de entrada a los servicios de dominio.
2. **`backend` (interna, sin salida):** Conecta el API Gateway con los microservicios de dominio (`catalog`, `recommender`, `user`, `llm`). Aislada de internet y de las bases de datos.
3. **`messaging` (interna, sin salida):** Espina dorsal de eventos asíncronos mediante RabbitMQ 4.0. Permite la comunicación desacoplada por eventos (`system.events`) entre servicios de dominio, el Cleaning-Agent y los adaptadores de datos.
4. **`data` (interna, sin salida):** Red de máxima seguridad para la base de datos MongoDB. **Únicamente** los contenedores `data-reader` y `data-writer` tienen acceso a ella; ningún servicio de dominio ni el gateway pueden alcanzarla.
5. **`egress` (salida a internet):** Dedicada exclusivamente al `llm-service` para consultar APIs externas de Modelos de Lenguaje. Ningún otro servicio del sistema tiene acceso a internet.

---

## 📊 Matriz de Servicios, Redes y Puertos

| Servicio | Contenedor | Redes | Volúmenes | Puertos expuestos |
| :--- | :--- | :--- | :--- | :---: |
| **frontend** | `flix-frontend` | `edge` | Ninguno | `8080:80` (host) |
| **api-gateway** | `flix-api-gateway` | `edge`, `backend` | Ninguno | Interno (8000) |
| **catalog-service** | `flix-catalog-service` | `backend`, `messaging` | `secrets_data` (ro) | Interno (8000) |
| **recommender-service**| `flix-recommender-service` | `backend`, `messaging` | `secrets_data` (ro) | Interno (8000) |
| **user-service** | `flix-user-service` | `backend`, `messaging` | `secrets_data` (ro) | Interno (8000) |
| **llm-service** | `flix-llm-service` | `backend`, `messaging`, `egress` | `secrets_data` (ro) | Interno (8000) |
| **cleaning-agent** | `flix-cleaning-agent` | `messaging` | `secrets_data` (ro) | Interno (8000) |
| **data-reader** | `flix-data-reader` | `messaging`, `data` | `secrets_data` (ro) | Interno (8000) |
| **data-writer** | `flix-data-writer` | `messaging`, `data` | `secrets_data` (ro) | Interno (8000) |
| **rabbitmq** | `flix-rabbitmq` | `messaging` | `rabbitmq_data`, `secrets_data` (ro) | Interno (5672) |
| **mongo** | `flix-mongo` | `data` | `mongo_data`, `secrets_data` (ro) | Interno (27017) |
| **secrets-init** *(efímero)* | `flix-secrets-init` | Todas (inicialización) | `secrets_data` (rw) | Ninguno |
| **broker-init** *(efímero)* | `flix-broker-init` | `messaging` | `secrets_data` (ro) | Ninguno |

---

## 📁 Estructura del Repositorio

```
dcic-flix26/
├── libs/
│   └── flix_common/          # Paquete Python compartido (secretos, logger, health, messaging)
├── services/
│   ├── api-gateway/          # Reverse proxy y agregador de estado del sistema
│   ├── catalog-service/      # Servicio de dominio de películas y catálogo
│   ├── recommender-service/  # Servicio de recomendación
│   ├── user-service/         # Servicio de usuarios y perfiles
│   ├── llm-service/          # Adaptador de modelos de lenguaje externos (egress)
│   ├── cleaning-agent/       # Agente asíncrono de limpieza y curación
│   ├── data-reader/          # Adaptador de lectura a MongoDB (rol solo lectura)
│   └── data-writer/          # Adaptador de escritura a MongoDB (rol lectura/escritura)
├── frontend/                 # SPA en React 18, TypeScript, Vite, Tailwind CSS y Nginx
├── infra/
│   ├── mongo/                # Scripts de inicialización y creación de usuarios de MongoDB
│   ├── rabbitmq/             # Topología (definitions.json) y script de broker-init
│   └── secrets-init/         # Generador criptográfico de secretos
├── dataset/                  # Dataset provisto de películas y reseñas comprimidas
├── scripts/
│   ├── verify_network.py     # Suite automatizada de verificación de aislamiento de red
│   └── verify-network.sh     # Wrapper ejecutable Unix/macOS/Git Bash
├── docker-compose.yml        # Orquestación declarativa completa
├── .env.example              # Variables de entorno opcionales (LLM_API_KEY)
├── .gitattributes            # Normalización estricta de saltos de línea LF
└── README.md                 # Este documento
```
