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

---

## 🧠 Curación, Recomendaciones y Ciclo de Vida

- **Curación idempotente (`cleaning-agent`):** Pipeline de 6 fases (*auditar antes de escribir*, checkpoints en `curation_state`, `$setOnInsert` en `audit_log`). Deduplica por `(título normalizado, año)` y sinopsis (si falta sinopsis, exige coincidencia de `imdb.id` o `directors`). Purga placeholders sintéticos del dataset histórico (`1.491` reseñas); en vivo, `user-service` y el frontend validan longitud (`10–1000`), solo símbolos y frases vacías.
- **Motor de recomendaciones (`recommender-service`):**
  - Estrategia **A+ Contenido Puro** ($w_{\text{content}}=1.0, w_{\text{pop}}=0.0, w_{\text{svd}}=0.0$) con atenuación $0.5$ para reseñas imputadas y popularidad bayesiana para *cold start*. Latencia medida en gateway: $p99 = 8.80\text{ ms}$.
  - **Warm start con artefactos persistidos:** `ArtifactStore` guarda matrices `npz` y manifiesto SHA-256 en `recommender_artifacts` (carga en **3.771 s** sin recalcular TF-IDF/vecinos, con reconstrucción automática ante cambio de versión o corrupción).
  - **Perfil incremental en línea:** Consume `lifecycle.review.persisted` (deduplicando por `event_id`) y actualiza el perfil y top-N del usuario afectado sin reentrenamiento global.
  - **Diagnóstico y experimento offline:** `diagnostics.py --offline --signal` confirma ausencia de señal de preferencias en el dataset provisto ($p = 0.7612$, $r = 0.0034$). `PureSVD` se conserva desactivado en producción (`w_svd=0.0`) y reproducible offline vía `evaluate.py --offline --svd-grid` / `--report`.
- **Ciclo de vida:** `cleaning` $\rightarrow$ `indexing` $\rightarrow$ `ready` (`CatalogStateMachine` exige `recommender_ready=True`, conciliado vía `lifecycle.recommender.ready` y `recommender_probe.py`).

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
