# DCIC-Flix26

Plataforma distribuida de catálogo, streaming y recomendación de películas basada en microservicios y eventos con Docker Compose.

---

## 📋 Requisitos previos

- **Docker** 24.0+ y **Docker Compose** v2.20+
- **Recursos para el LLM local por defecto (`ollama/ollama:0.40.18` + `qwen2.5:1.5b`):**
  - **RAM:** mínimo **4 GiB** libres para Docker (consumo medido de `flix-ollama`: **3.11 GiB**, liberado tras inactividad con `OLLAMA_KEEP_ALIVE=30s`).
  - **Disco:** ~**2 GiB** libres para la imagen y el volumen persistente `ollama_models` (`qwen2.5:1.5b` ~986 MB).
  - **Red:** conexión a internet únicamente en el **primer arranque en frío** sin `.env` para descargar el modelo (no requerida en arranques posteriores).
- **Python** 3.10+ (opcional, para ejecutar en el host los scripts de verificación y evaluación).

---

## 🚀 Inicio rápido

```bash
# Arranque completo desde cero (sin necesidad de .env)
docker compose up --build -d
```

- **Frontend (SPA React + Nginx):** [http://localhost:8080](http://localhost:8080) *(único puerto expuesto al host)*
- **Panel de auditoría:** [http://localhost:8080/audit](http://localhost:8080/audit)
- **Estado del sistema:** [http://localhost:8080/api/status](http://localhost:8080/api/status)

### Detención y persistencia
- `docker compose down`: detiene los contenedores preservando `mongo_data`, `rabbitmq_data`, `ollama_models`, `recommender_artifacts` y los volúmenes de secretos (*warm start*).
- `docker compose down -v`: elimina todos los volúmenes; el próximo arranque repite la descarga del modelo, curación e indexación (*cold start*).

---

## 🤖 Proveedor LLM y Degradación Elegante

1. **Ollama local por defecto (sin `.env` ni `LLM_API_KEY`):**
   - `llm-service` selecciona automáticamente `ollama` (`qwen2.5:1.5b`). En el primer arranque descarga el modelo en segundo plano a `ollama_models` (mostrando *"Preparando modelo"* en el banner de la UI) sin bloquear el catálogo.
   - En arranques posteriores reutiliza el volumen sin volver a descargar. *(Nota: la calidad de traducción y chat con el SLM de 1.5B es menor que con Gemini).*
2. **Cambio opcional a Google Gemini:**
   ```bash
   cp .env.example .env
   # Definir LLM_API_KEY=<clave> en .env
   docker compose down -v && docker compose up --build -d
   ```
   Con `LLM_API_KEY` definida, `llm-service` cambia automáticamente a `gemini`. La clave entra únicamente a `llm-service` y nunca se expone al navegador ni a otros servicios.
3. **Topes, contingencia y `/audit`:**
   - `cleaning-agent` acota espera por lote (`LLM_BATCH_TIMEOUT=240s`, `LLM_BATCH_SIZE=10`) y presupuesto global (`LLM_TOTAL_BUDGET_SEC=300s`). Si el presupuesto vence o `ollama`/internet fallan (`MODEL_NOT_READY`), el *circuit breaker* delega al clasificador léxico (`imputation_method: "fallback"`) para garantizar el paso a `ready`.
   - `/audit` separa **Imputadas por LLM** (`llm_provider`, `llm_model`, `llm_justification`), **Clasificador léxico** (`fallback`) y **Sin resolver** (`unresolvable_rating`).

---

## 🏗️ Arquitectura y Topología de Redes

```mermaid
flowchart TD
    Browser["Navegador (:8080)"] -->|HTTP| Frontend["frontend (edge)"]
    Frontend -->|/api| Gateway["api-gateway (edge, backend)"]

    Gateway --> Catalog["catalog-service (backend, messaging)"]
    Gateway --> Recommender["recommender-service (backend, messaging)"]
    Gateway --> UserService["user-service (backend, messaging)"]
    Gateway --> LlmService["llm-service (backend, messaging, egress)"]

    Catalog -.-> RabbitMQ[("rabbitmq (messaging)")]
    Recommender -.-> RabbitMQ
    UserService -.-> RabbitMQ
    CleaningAgent["cleaning-agent (messaging)"] -.-> RabbitMQ
    LlmService -.-> RabbitMQ
    DataWriter["data-writer (messaging, data)"] -.-> RabbitMQ

    Catalog --> DataReader["data-reader (messaging, data)"]
    CleaningAgent --> DataReader
    CleaningAgent --> DataWriter

    DataReader -->|Solo lectura| Mongo[("mongo (data)")]
    DataWriter -->|Lectura/Escritura| Mongo

    LlmService -->|HTTP :11434| Ollama["ollama (egress)"]
    LlmService -->|HTTPS| Internet["Gemini API (egress)"]
```

| Servicio | Redes | Volúmenes | Puerto |
| :--- | :--- | :--- | :---: |
| `frontend` | `edge` | — | `8080:80` |
| `api-gateway` | `edge`, `backend` | `secrets_gateway` (ro) | Interno `8000` |
| `catalog-service` | `backend`, `messaging` | `secrets_catalog` (ro) | Interno `8000` |
| `recommender-service` | `backend`, `messaging` | `secrets_recommender` (ro), `recommender_artifacts` | Interno `8000` |
| `user-service` | `backend`, `messaging` | `secrets_user` (ro) | Interno `8000` |
| `llm-service` | `backend`, `messaging`, `egress` | `secrets_llm` (ro) | Interno `8000` |
| `ollama` | `egress` | `ollama_models` | Interno `11434` |
| `cleaning-agent` | `messaging` | `secrets_cleaning` (ro) | Interno `8000` |
| `data-reader` | `messaging`, `data` | `secrets_reader` (ro) | Interno `8000` |
| `data-writer` | `messaging`, `data` | `secrets_writer` (ro) | Interno `8000` |
| `rabbitmq` | `messaging` | `rabbitmq_data`, `secrets_rabbitmq` (ro) | Interno `5672` |
| `mongo` | `data` | `mongo_data`, `secrets_mongo` (ro) | Interno `27017` |
| `secrets-init` / `broker-init` | `none` / `messaging` | `secrets_*` | — |

### Justificación de las redes

- **`edge` (`flix_edge`):** Única red puente con exposición al host (`8080:80` en `frontend`). Aísla la superficie HTTP pública para que ningún microservicio ni base de datos sea alcanzable directamente desde fuera de Docker.
- **`backend` (`flix_backend`, `internal: true`):** Red interna sin salida a internet para tráfico HTTP síncrono entre `api-gateway` y los servicios de negocio (`catalog-service`, `recommender-service`, `user-service`, `llm-service`).
- **`messaging` (`flix_messaging`, `internal: true`):** Bus de eventos asíncronos sobre RabbitMQ que desacopla `cleaning-agent` y los productores/consumidores de ciclo de vida (`catalog`, `recommender`, `user`, `llm`, `data-reader`, `data-writer`) sin exponer el broker al exterior.
- **`data` (`flix_data`, `internal: true`):** Segmento aislado que restringe el acceso a MongoDB (`mongo`) exclusivamente a `data-reader` (solo lectura) y `data-writer` (lectura/escritura), aplicando mínimo privilegio y separando la capa de persistencia del resto del backend.
- **`egress` (`flix_egress`):** Única red con salida externa, conectada únicamente a `llm-service` y `ollama` para permitir la descarga de modelos locales (`11434`) y las llamadas HTTPS hacia la API de Gemini sin otorgar acceso a internet a MongoDB, RabbitMQ ni a los servicios internos.

---

## 🧠 Curación, Recomendaciones y Ciclo de Vida

- **Curación idempotente (`cleaning-agent`):** Pipeline de 6 fases (*auditar antes de escribir*, checkpoints en `curation_state`, `$setOnInsert` en `audit_log`). Deduplica por `(título normalizado, año)` y sinopsis (si falta sinopsis, exige coincidencia de `imdb.id` o `directors`). Purga placeholders sintéticos del dataset histórico (`1.491` reseñas); en vivo, `user-service` y el frontend validan longitud (`10–1000`), solo símbolos y frases vacías.
- **Ruta oculta de auditoría (`/audit`):** Ruta no enlazada en la barra de navegación principal (`RielNavegacion` en `frontend/src/App.tsx`), accesible directamente por URL en `http://localhost:8080/audit`. Expone **métricas macro** consolidadas (`TableroAuditoria` sobre `/api/audit/summary`) y una **tabla de detalle paginada y filtrable** por tipo de anomalía y entidad (`ComparativaAntesDespues` sobre `/api/audit/details`), permitiendo inspeccionar cada registro saneado (incluidas imputaciones LLM, fallback léxico y casos sin resolver).
- **Motor de recomendaciones (`recommender-service`):**
  - **Representación y perfilado (Estrategia A+ Contenido Puro):** Indexa el catálogo con `TfidfVectorizer` por bloques ponderados (`genres: 2.5`, `directors: 1.5`, `cast: 1.0`, `plot: 1.0`, `w_meta=1.0`, `w_reviews=0.0`). Para cada usuario construye un vector de perfil normalizado L2 ponderando cada película vista por su desvío positivo respecto a la media personal (`rating - mean_rating`) y aplicando atenuación `0.5` a reseñas imputadas; ordena ítems no vistos por similitud coseno y completa con popularidad bayesiana en *cold start*. Cada recomendación incluye atributos de explicabilidad (`source_movie_title`, `shared_genres`, `shared_directors`, `shared_cast`). Latencia medida en gateway: $p99 = 8.80\text{ ms}$.
  - **Protocolo de evaluación offline (`evaluate.py`) y justificación del modelo:** Se evalúa sin fuga de datos reteniendo la última reseña positiva original (`rating >= 4.0`, no imputada) de usuarios con al menos 5 reseñas de entrenamiento, divididos determinísticamente en mitades `tune` (par) y `report` (impar) según `HitRate@10`, `NDCG@10` y `Coverage@10` (con límite de caída relativa del `-20%`). Con base en esa evidencia se adoptó **Contenido Puro** ($w_{\text{content}}=1.0, w_{\text{pop}}=0.0, w_{\text{svd}}=0.0$) y se descartaron/deshabilitaron en producción: (1) fusión RRF con popularidad (colapsaba `Coverage@10` hacia ítems populares); (2) *review soup* (`w_reviews=0.0`, introducía ruido textual); y (3) `PureSVD` (`w_svd=0.0`), luego de que `diagnostics.py --offline --signal` confirmara ausencia de señal colaborativa en el dataset provisto ($p = 0.7612$, $r = 0.0034$). `PureSVD` sigue reproducible offline vía `evaluate.py --offline --svd-grid` / `--report`.
  - **Warm start con artefactos persistidos:** `ArtifactStore` guarda matrices `npz` y manifiesto SHA-256 en `recommender_artifacts` (carga en **3.771 s** sin recalcular TF-IDF/vecinos, con reconstrucción automática ante cambio de versión o corrupción).
  - **Perfil incremental en línea:** Consume `lifecycle.review.persisted` (deduplicando por `event_id`) y actualiza el perfil y top-N del usuario afectado sin reentrenamiento global.
- **Ciclo de vida:** `cleaning` $\rightarrow$ `indexing` $\rightarrow$ `ready` (`CatalogStateMachine` exige `recommender_ready=True`, conciliado vía `lifecycle.recommender.ready` y `recommender_probe.py`).

---

## 💬 Integraciones con LLM en la Interfaz

- **Asistente conversacional cinéfilo (`ChatCinefilo` $\rightarrow$ `/api/chat` $\rightarrow$ `ChatOrchestrator`):** Widget flotante no-modal presente en toda la SPA que mantiene contexto conversacional multi-turno y ejecuta un pipeline lineal de 3 pasos:
  1. *Planificador (`planner_prompt`):* Clasifica la intención (`recommend`, `compare`, `other`) y extrae títulos, géneros, rango de años y rating mínimo; si es charla general (`other`), responde directo sin consultar catálogo.
  2. *Recuperación (`CatalogClient`):* Consulta `catalog-service` por títulos y filtros estructurados, acotando hasta 6 candidatos reales en contexto.
  3. *Generador y anti-alucinaciones (`chat_generator_prompt`):* Redacta la respuesta en el idioma activo y `parse_generator_response` valida determinísticamente que todo `movie_id` devuelto pertenezca al catálogo recuperado (con fallback automático a los candidatos reales si una recomendación queda sin `picks`), protegido además por rate limiting local (`ChatRateLimiter`).
- **Traducción multilingüe (`SelectorIdioma` / `DetallePelicula` $\rightarrow$ `/api/translate` $\rightarrow$ `Translator`):** Permite cambiar el idioma de la interfaz y traducir bajo demanda sinopsis y reseñas mediante `/api/translate`. Agrupa textos en lotes (`_create_batches`), reutiliza traducciones en caché LRU en memoria (`TranslationCache`), verifica preservación de términos protegidos (`check_protected_terms` con reintento unitario ante omisión), ofrece botón por bloque para alternar entre texto original y traducido, y degrada al texto original sin bloquear la UI si el proveedor LLM no está disponible.

---

## 🔍 Verificación y Evidencia

```bash
python scripts/verify_network.py                              # Aislamiento de redes y secretos (83/83)
python scripts/smoke_status_flow.py --observe --timeout 600   # Ciclo de vida hasta ready
python scripts/smoke_cleaning_pipeline.py --require-llm       # Imputaciones LLM en /audit
python scripts/smoke_recommender_warm_start.py                # Carga de artefactos en warm start
python scripts/smoke_incremental_profile.py                   # Reflejo incremental tras POST /api/interactions
python scripts/smoke_chat_flow.py                             # Chat cinéfilo (6/6)
python scripts/smoke_translation_flow.py                      # Traducción y aislamiento de claves
```

| Corrida | Escenario | Tiempo medido | Resultado |
| :--- | :--- | :---: | :--- |
| **A-Local** | Arranque en frío sin `.env` (`ollama` `qwen2.5:1.5b`) | **336.17 s** (`--observe`; **374.14 s** totales) | Aprobada (`llm: 132`, `83/83` red, `3.11 GiB` RAM) |
| **B** | Arranque en frío con `LLM_API_KEY` (Gemini) | **178.82 s** (`--observe`; `184.05 s` curación) | Aprobada (`1.320` LLM, chat 6/6, traducción OK) |
| **C** | Segundo arranque (`recommender_artifacts` + `ollama_models`) | **29.89 s** totales (`3.771 s` carga de artefactos) | Aprobada (`HTTP 200` inmediato, `19.153` películas) |
| **D** | Caídas (`ollama`, `llm-service`, `catalog`, `data-writer`, `data-reader`) | Fallback `14.36–56.83 s` | Aprobada |

Detalle completo de mediciones en [docs/evidencia/arranque.md](docs/evidencia/arranque.md).

---

## 📁 Estructura del Repositorio

```
dcic-flix26/
├── libs/flix_common/         # Contratos Pydantic, cliente HTTP, secretos, logger y mensajería
├── services/                 # Microservicios: api-gateway, catalog, recommender, user, llm, cleaning-agent, data-reader, data-writer
├── frontend/                 # SPA React 18, TypeScript, Vite, Tailwind y Nginx
├── infra/                    # Inicialización de MongoDB, RabbitMQ (definitions.json) y secretos
├── dataset/                  # Dataset comprimido de películas y reseñas
├── scripts/                  # Suites de verificación de red, ciclo de vida, smokes y latencia
├── docs/evidencia/           # Evidencia de arranque y tolerancia a fallos
├── docker-compose.yml        # Orquestación completa
└── .env.example              # Variables opcionales (LLM_API_KEY / LLM_PROVIDER / LLM_MODEL)
```
