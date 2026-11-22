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
1. `secrets-init` genera 14 secretos criptográficos seguros en el volumen maestro `secrets_master` y los distribuye a volúmenes dedicados por servicio siguiendo el principio de mínimo privilegio.
2. `mongo` importa automáticamente las 19.842 películas y 61.488 reseñas y crea los usuarios con roles `reader_user` (solo lectura) y `writer_user` (lectura y escritura).
3. `rabbitmq` inicializa y `broker-init` configura los exchanges (`system.events`, `interactions`, `llm`), las 6 colas de mensajería y ciclo de vida, y crea los usuarios para cada servicio con mínimo privilegio.
4. Todos los microservicios arrancan en el orden correcto guiados por sus condiciones de salud (`service_healthy`).

### 2. Acceso a la aplicación

- **Frontend (SPA en React + Nginx):** [http://localhost:8080](http://localhost:8080)
- **Dashboard de estado:** [http://localhost:8080/](http://localhost:8080/)
- **Panel de auditoría:** [http://localhost:8080/audit](http://localhost:8080/audit)
- **Estado del API Gateway (vía proxy inverso):** [http://localhost:8080/api/status](http://localhost:8080/api/status)

> **Nota:** El puerto `8080` del frontend es el **único** puerto expuesto hacia el host en todo el sistema. Las bases de datos, el broker de mensajería y los servicios de dominio están totalmente aislados dentro de redes Docker internas.

---

## 🤖 Configuración del Proveedor LLM y Degradación Elegante

La plataforma integra **Google Gemini** para la imputación semántica de calificaciones faltantes en reseñas (§5.2):

1. **Configuración opcional:** Para habilitar la inferencia semántica real con Gemini, copie `.env.example` a `.env` y defina su clave de API:
   ```bash
   cp .env.example .env
   # Editar .env y definir LLM_API_KEY=su_clave_aqui
   ```
2. **Degradación elegante ante ausencia de clave o fallas:** Si no se suministra un archivo `.env` o si `LLM_API_KEY` se deja vacía:
   - El sistema arranca de forma **100% desatendida y saludable** (`docker compose up --build`).
   - `llm-service` reporta en `/health` que la clave no está configurada (`api_key_configured: false`) y se mantiene operativo.
   - `cleaning-agent` activa su *circuit breaker* de inmediato y degrada la imputación de calificaciones al clasificador léxico local de contingencia.
   - En el panel de auditoría ([http://localhost:8080/audit](http://localhost:8080/audit)), todas las imputaciones quedan registradas y discriminadas con `imputation_method: "fallback"` (o `"llm"` cuando hay clave activa).

---

## 🛑 Detención y persistencia

### Detener preservando volúmenes (segundo arranque rápido)

```bash
docker compose down
```

Al volver a ejecutar `docker compose up -d`:
- Las contraseñas en los volúmenes de secretos (`secrets_master`, `secrets_mongo`, etc.) persisten intactas (mismos hashes).
- Los datos de MongoDB en `mongo_data` y las colas de RabbitMQ en `rabbitmq_data` no se pierden ni se reimportan.

### Reinicio limpio desde cero

Para destruir los volúmenes, secretos y bases de datos y volver al estado inicial puro:

```bash
docker compose down -v
docker compose up --build -d
```

---

## 🔍 Verificación automatizada de redes y aislamiento

El proyecto incluye una suite automatizada multiplataforma de verificación de aislamiento de redes y segregación de secretos:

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

```mermaid
flowchart TD
    subgraph Host["Host (Usuario)"]
        Browser["Navegador Web (:8080)"]
    end

    subgraph EdgeNet["Red edge"]
        Frontend["frontend (Nginx :80)"]
        Gateway["api-gateway (:8000)"]
    end

    subgraph BackendNet["Red backend"]
        Catalog["catalog-service (:8000)"]
        Recommender["recommender-service (:8000)"]
        UserService["user-service (:8000)"]
        LlmService["llm-service (:8000)"]
    end

    subgraph MessagingNet["Red messaging"]
        RabbitMQ[("RabbitMQ 4.0 (:5672)")]
        CleaningAgent["cleaning-agent"]
        DataReaderMsg["data-reader"]
        DataWriterMsg["data-writer"]
    end

    subgraph DataNet["Red data"]
        Mongo[("MongoDB 7.0 (:27017)")]
    end

    subgraph EgressNet["Red egress"]
        Internet["Internet (Gemini API)"]
    end

    Browser -->|HTTP :8080| Frontend
    Frontend -->|Proxy /api| Gateway
    Gateway -->|HTTP Interno| Catalog
    Gateway -->|HTTP Interno| Recommender
    Gateway -->|HTTP Interno| UserService
    Gateway -->|HTTP Interno| LlmService

    Catalog -.->|lifecycle.catalog| RabbitMQ
    Recommender -.->|lifecycle.recommender| RabbitMQ
    UserService -.->|interactions| RabbitMQ
    CleaningAgent -.->|system.events / llm.requests| RabbitMQ
    LlmService -.->|llm.responses| RabbitMQ
    DataWriterMsg -.->|system.events| RabbitMQ

    CleaningAgent -->|HTTP /movies, /reviews| DataReaderMsg
    CleaningAgent -->|HTTP /reviews, /audit| DataWriterMsg
    Catalog -->|HTTP /movies, /genres, /audit| DataReaderMsg

    DataReaderMsg -->|Solo Lectura| Mongo
    DataWriterMsg -->|Lectura / Escritura| Mongo

    LlmService -->|HTTPS Egress| Internet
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
| **catalog-service** | `flix-catalog-service` | `backend`, `messaging` | `secrets_catalog` (ro) | Interno (8000) |
| **recommender-service**| `flix-recommender-service` | `backend`, `messaging` | `secrets_recommender` (ro) | Interno (8000) |
| **user-service** | `flix-user-service` | `backend`, `messaging` | `secrets_user` (ro) | Interno (8000) |
| **llm-service** | `flix-llm-service` | `backend`, `messaging`, `egress` | `secrets_llm` (ro) | Interno (8000) |
| **cleaning-agent** | `flix-cleaning-agent` | `messaging` | `secrets_cleaning` (ro) | Interno (8000) |
| **data-reader** | `flix-data-reader` | `messaging`, `data` | `secrets_reader` (ro) | Interno (8000) |
| **data-writer** | `flix-data-writer` | `messaging`, `data` | `secrets_writer` (ro) | Interno (8000) |
| **rabbitmq** | `flix-rabbitmq` | `messaging` | `rabbitmq_data`, `secrets_rabbitmq` (ro) | Interno (5672) |
| **mongo** | `flix-mongo` | `data` | `mongo_data`, `secrets_mongo` (ro) | Interno (27017) |
| **secrets-init** *(efímero)* | `flix-secrets-init` | Ninguna (`network_mode: none`) | `secrets_master`, 10 volúmenes de servicio (rw) | Ninguno |
| **broker-init** *(efímero)* | `flix-broker-init` | `messaging` | `secrets_broker_init` (ro) | Ninguno |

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
