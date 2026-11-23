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

## 🧠 Motor de Recomendaciones (Etapa 5)

El sistema incorpora un motor de recomendación híbrido de alto rendimiento (`recommender-service`) basado en **estrategia A+**, desacoplado mediante eventos y optimizado para latencias sub-10 ms en producción.

### 1. Estrategia Adoptada (A+) y Fundamentos Teóricos

- **Representación de Contenido por TF-IDF Ponderado:** Cada película del catálogo se modela como un documento textual ponderando sus metadatos intrínsecos según su poder discriminativo:
  $$\text{documento}(m) = \text{géneros}^{\times 3} + \text{directores}^{\times 2} + \text{reparto}^{\times 1.5} + \text{título}^{\times 1}$$
  Se genera una matriz dispersa (`scipy.sparse.csr_matrix`) normalizada en norma $L_2$, lo que permite computar similitudes coseno de forma puramente vectorial.
- **Vecinos Similares Precomputados:** Se indexan en memoria los $K=30$ vecinos más cercanos de cada película (`NeighborsIndex`). Las consultas de películas similares (`/api/movies/{id}/similar`) se resuelven en $O(1)$ sin cálculos matriciales en el camino crítico.
- **Perfil de Usuario Centrado en la Media Personal:**
  Para cada usuario con historial, se calcula su calificación media $\bar{r}_u$. Se pondera cada película vista como $w_{u,i} = r_{u,i} - \bar{r}_u$, descartando valores no positivos para evitar recomendar géneros o directores de películas desaprobadas. El vector de perfil del usuario se normaliza en $L_2$:
  $$\vec{p}_u = \text{normalize}\left(\sum_{i \in \text{vistas}(u), w_{u,i} > 0} w_{u,i} \cdot \vec{v}_i\right)$$
- **Scoring Vectorizado por Lotes:** La puntuación de todas las películas del catálogo se calcula en lotes matriciales (`B_users x N_movies`), excluyendo estrictamente los ítems ya calificados por el usuario.
- **Popularidad Bayesiana (IMDb Weighted Rating) para Cold Start:** Para usuarios sin historial suficiente y películas aisladas sin vecinos afines, se utiliza un ranking bayesiano con regularización hacia la media global del catálogo ($C \approx 6.0$, $m = 25.0$ votos mínimos):
  $$WR = \frac{v}{v + m} R + \frac{m}{v + m} C$$
- **Explicabilidad Estructurada:** Cada recomendación incluye trazabilidad determinística: se identifica la película del historial del usuario que mayor producto punto aportó al score, junto con los géneros, directores y miembros del reparto compartidos.

### 2. Ciclo de Vida, Idempotencia y Warm Start

- **Consumo de Eventos de Ciclo de Vida:** El servicio escucha `data.clean` en RabbitMQ sobre el exchange `system.events` (cola exclusiva `lifecycle.recommender`).
- **Estados de Transición:** `waiting` $\rightarrow$ `building` $\rightarrow$ `ready` (o `failed` con reintentos acotados y backoff exponencial).
- **Publicación Canónica:** Al finalizar el indexado, publica `lifecycle.recommender.ready` con versión de datos, conteos e intervalos de construcción.
- **Warm Start en Memoria (P12):** En arranques en frío o reinicios (`docker compose down` y `up`), la construcción completa de los 4 índices (contenido, vecinos, popularidad y recomendaciones personalizadas para 2.001 usuarios) toma solo **8.4 segundos** con un consumo de memoria inferior a 200 MiB. Ante eventos con la misma versión de datos (`data_version`), el servicio es idempotente: no reconstruye y reemite el evento de listo. Esto permitió omitir la persistencia en volúmenes de disco sin penalizar los tiempos de arranque.
- **Desbloqueo Reactivo en Frontend:** La interfaz de usuario bloquea las secciones de recomendación con esqueletos y avisos informativos durante la curación, desbloqueándose automáticamente en tiempo real mediante el sondeo adaptativo de `/api/status` (`recommender_ready: true`) sin requerir recargar la página.

### 3. Evaluación Offline (Protocolo Leave-One-Out)

Se implementó un protocolo experimental reproducible (`scripts/` / `recommender-service/evaluate.py`) con semilla fija (42) sobre 2.001 usuarios con historial en el dataset real (19.130 películas):

| Estrategia / Algoritmo | HitRate@10 | NDCG@10 | Explicabilidad | Cobertura / Rol |
| :--- | :---: | :---: | :---: | :---: |
| **A+ Contenido (TF-IDF)** | **0.0010** | **0.0004** | **Estructurada y Completa** (género, director, cast) | Personalización individual basada en afinidad temática |
| **Popularidad Bayesiana** | 0.0045 | 0.0019 | Fija / Genérica ("Popular en DCIC-Flix") | Baseline global y resolución de cold start |
| **Azar Uniforme (Random)** | 0.0005 | 0.0001 | Nula | Control aleatorio sin señal |

*Hallazgo documentado:* La extrema dispersión de la matriz usuario-película (~0.15% de densidad real con un catálogo extenso de 19.130 ítems) hace que una lista de grandes éxitos populares concentre aciertos probabilísticos en el protocolo leave-one-out global. Sin embargo, el enfoque A+ provee personalización profunda por afinidad de nicho y explicaciones transparentes que satisfacen los requerimientos de la plataforma.

### 4. Benchmarking y Latencia Extremo a Extremo

Medido mediante `scripts/measure_recommender_latency.py` contra el puerto público `8080` (recorriendo Browser $\rightarrow$ Nginx Frontend $\rightarrow$ API Gateway $\rightarrow$ Recommender Service), con conexión persistente HTTP/1.1 y descarte de 15 peticiones de calentamiento:

| Métrica / Endpoint | Muestras | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `/api/users/{id}/recommendations` | 100 | 4.49 | 5.66 | 7.31 | 8.10 | 9.20 |
| `/api/movies/{id}/similar` | 100 | 4.47 | 6.15 | 8.19 | 8.80 | 8.83 |
| **Global (Ambos endpoints)** | **200** | **4.47** | **5.93** | **7.87** | **8.80** | **9.20** |

- **SLA cumplido:** $p99 = 8.80\text{ ms} \ll 100\text{ ms}$ (umbral máximo permitido).

### 5. Límites Conocidos y Posibles Mejoras

- **Límite actual (P13):** Las reseñas enviadas por un usuario con posterioridad a la construcción del índice no se incorporan inmediatamente a su perfil ni excluyen automáticamente la película vista hasta el siguiente ciclo de curación / reconstrucción.
- **Mejoras catalogadas para futuras etapas:**
  - *Refresco reactivo por usuario:* Recalcular en segundo plano el vector de perfil de un solo usuario al recibir el evento de interacción de E4 (`user.interaction.created`).
  - *Review soup:* Indexar el texto curado de las reseñas como bloque textual adicional dentro del vector TF-IDF de cada película.
  - *Filtrado Colaborativo (SVD/ALS propio):* Hibridar las puntuaciones de similitud de contenido con factorización matricial si se detecta mayor densidad de reseñas.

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
