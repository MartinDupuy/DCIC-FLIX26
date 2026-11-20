# Plan E1: Capa de Datos (Data Layer)

**Rama:** `feat/data-layer`  
**Servicios involucrados:** `services/data-reader`, `services/data-writer`, `libs/flix_common`, `infra/secrets-init`, `infra/rabbitmq`  
**Objetivo:** Que ningún otro microservicio acceda directamente a MongoDB y que todo acceso a datos quede mediado por `data-reader` (lecturas HTTP REST autenticadas con token) y `data-writer` (mutaciones HTTP REST masivas/acotadas con token e ingesta asíncrona de interacciones por RabbitMQ).  
**Dependencia:** Etapa E0 (Contratos) finalizada y mergeada en `main` (`39b0bc3`).

> [!IMPORTANT]
> A partir de la simplificación arquitectónica aprobada en E0 (`fix/contratos`), el acceso a datos se realiza mediante **HTTP interno tipado sobre la red `messaging` con autenticación por Bearer Token** generado en `secrets-init` y validado con `hmac.compare_digest`. RabbitMQ se reserva estrictamente para eventos (`system.events`), canal de inferencia LLM (`llm.requests`/`llm.responses`), e ingesta de interacciones (`interactions`, `interactions.dlq`). `data-reader` no se conecta al broker; `data-writer` mantiene endpoints HTTP de mutación masiva y un consumidor en background de `interactions` con gating condicionado al estado de curación.

---

## 1. Verificaciones Técnicas Previas (Resultados sobre el Repositorio Real)

| Elemento verificado | Hallazgo en el repositorio | Decisión adoptada |
|---|---|---|
| **Conexión de `data-reader` a RabbitMQ** | En `services/data-reader/main.py` y `init-broker.sh` ya se removió `data_reader`. `scripts/verify_network.py` solo prueba socket TCP l4 hacia el puerto 5672 porque ambos están en `messaging`. | Eliminar `pika` de `requirements.txt` del reader. Mantener el aislamiento estricto en código y verificar rechazo 401/403 en HTTP. |
| **Tipos en dataset: `movies._id` y `reviews.movie_id`** | Inspección de 61.488 reseñas y 19.842 películas: el 100% de `movie_id` en `reviews` son `{"$oid": ...}`, idénticos a `_id` en `movies`. Al importar con `mongoimport`, ambos se convierten en MongoDB `ObjectId`. | Las búsquedas y joins de integridad referencial usan `ObjectId(movie_id)`. Búsqueda tolerante usando `{"$in": [ObjectId(id), str(id)]}` si la cadena es hex válida. |
| **Campos de usuarios en reseñas** | Inspección de 61.488 reseñas: 0 reseñas con `user_name` nulo/ausente, 0 reseñas con `user_email` nulo/ausente. | La agregación de usuarios sobre `reviews` es segura y completa; no hay usuarios anónimos ni sin email en el dataset base. |
| **Anomalías de tipos en `movies`** | `year` contiene `int`, `str` y `NoneType`. `genres` contiene `list`, `str` (delimitado) y `NoneType`. | Los modelos de lectura toleran datos crudos (`year: int | str | None`, `genres: list[str] | str | None`). Los filtros de consulta toleran estos formatos antes de la curación. |
| **Índices en `mongo-init.sh`** | `mongo-init.sh` crea índices simples `{title: 1}`, `{year: 1}` en movies, y `{movie_id: 1}`, `{user_id: 1}`, `{movie_id: 1, user_id: 1}` (no único) en reviews. | El índice sobre `(movie_id, user_id)` **no es único** en la base original (por eso hay duplicados a curar). Un índice único solo se puede crear tras la deduplicación del agente. |
| **Configuración de DLQ en `definitions.json`** | Cola `interactions` declarada en `definitions.json` sin `x-dead-letter-exchange` en sus `arguments`. Colas son classic durables (no quorum). | Configurar argumentos DLX estándar usando exchange por defecto: `"x-dead-letter-exchange": ""` y `"x-dead-letter-routing-key": "interactions.dlq"`. Nota: requiere `down -v` en entornos con volúmenes existentes por PRECONDITION_FAILED de RabbitMQ. |
| **Campos en `AuditEntry` de E0** | Posee `entry_id`, `anomaly_type`, `entity_type`, `entity_id`, `description`, `before`, `after`, `llm_justification`, `timestamp`. | Se añade `run_id: str = "initial"` como campo puramente informativo. La clave única de idempotencia en Mongo es estrictamente `(entity_type, entity_id, anomaly_type)`. |

---

## 2. Requisitos del enunciado que cubre

- **§3 Aislamiento y mínimo privilegio:** solo `data-reader` (rol `read`) y `data-writer` (rol `readWrite`) tienen acceso a la red `data` y conexión a MongoDB (`peliculas-proyectos`).
- **§3 Autenticación y control de acceso interservicio:** protección de endpoints internos en la red `messaging` con tokens de servicio generados por `secrets-init` y validados con `hmac.compare_digest`.
- **§3 Acceso mediado a la base:** todo acceso a los datos pasa por `data-reader` y `data-writer`.
- **§3 Ingesta asincrónica y persistencia confiable:** base del consumidor en `data-writer` que absorbe ráfagas de interacciones desde `interactions`, garantizando integridad referencial y DLQ sin descarte silencioso.
- **§4.A.3 y §7.6 Gating de interacciones por curación:** el consumidor de `data-writer` no persiste votos mientras el sistema no esté en estado `completed`.
- **§4.B Warm start:** lectura rápida del singleton persistido `curation_state` (`_id: "curation"`) para omitir la curación en arranques posteriores.
- **§5 Soporte de operaciones masivas eficientes:** actualización masiva (`bulk-update`), actualización por filtro (`update-by-filter`), borrado genérico por IDs, y auditoría idempotente con modelos tipados cerrados.

---

## 3. Decisiones Técnicas Aprobadas para E1

### E1-D01: Autenticación interna por Bearer Tokens en la red `messaging`
- `secrets-init` genera tokens criptográficos por servicio: `catalog_token`, `recommender_token`, `user_service_token`, `cleaning_agent_token`, `llm_service_token`.
- Idempotencia por archivo: si los archivos ya existen, no se regeneran ni se alteran sus hashes.
- `data-writer` exige `Authorization: Bearer <token>` validado con `hmac.compare_digest`. Los endpoints masivos y de auditoría (`/bulk-update`, `/entities/delete`, `/audit/*`, `/curation-state`) **solo aceptan `cleaning_agent_token`**.
- `data-reader` valida que el token pertenezca a un servicio autorizado. Peticiones sin token o inválidas devuelven `401 Unauthorized` / `403 Forbidden`.

### E1-D02: Paginación por cursor para curación y offset para catálogo
- **Cursor pagination:** `GET /movies` y `GET /reviews` para el agente soportan `after_id: str | None` y `limit: int` (orden fijo `_id: 1`). Respuesta tipada `CursorPage[T]` con `items`, `next_cursor` y `has_more`.
- **Offset pagination:** Soportada para el catálogo (`page: int`, `page_size: int`) con orden determinístico por año/título y `OffsetPage[T]`.
- **Tope unificado:** Constante compartida `MAX_BATCH_SIZE = 500` para operaciones por lote y límite máximo de paginación de 200 items.

### E1-D03: Auditoría idempotente, orden de escritura y caché de métricas
- **Orden estricto:** El agente escribe primero la auditoría (con estado `before`) y luego ejecuta la mutación.
- **Auditoría idempotente:** Índice único en `audit_log` sobre `(entity_type, entity_id, anomaly_type)`. `run_id` es informativo. Los endpoints `POST /audit` y `POST /audit/batch` realizan `update_one(..., {"$set": entry}, upsert=True)`.
- **Resumen optimizado:** `/audit/summary` lee de contadores consolidados con caché TTL de 5 s ($O(1)$) en lugar de recalcular `$group` en cada polling de la UI.
- **Singleton de curación:** `curation_state` se almacena con `_id: "curation"`. `GET /curation-state` devuelve siempre HTTP 200 con `{completed: false, phase: "pending", ...}` por defecto.

### E1-D04: Modelos de mutación cerrados y depuración de endpoints muertos
- **Modelos cerrados:**
  - `BulkUpdateMoviesParams`: items con `id: str`, `set: MovieUpdateFields` (campos permitidos), `unset: list[str] | None`.
  - `BulkUpdateReviewsParams`: items con `id: str`, `set: ReviewUpdateFields` (campos permitidos).
  - `UpdateReviewsByFilterParams`: `{old_movie_id: str, canonical_movie_id: str}` específico para reapuntar reseñas tras deduplicar películas.
- **Depuración:** Se eliminan `POST /movies`, `POST /movies/batch` y `POST /reviews/batch` de `data-writer`. El dataset se carga en la inicialización y el agente no inserta películas ni reseñas nuevas.
- **Filtros en conteos:** `/movies/count` acepta `MovieFilter` y `/reviews/count` acepta filtros por `movie_id` y `user_id`.
- **Proyecciones:** Listados devuelven `MovieSummary` (tolerante a tipos crudos y sin `fullplot`); detalle completo en `/movies/{id}`.

### E1-D05: Gating por curación, integridad referencial y DLQ en el consumidor
- **Gating de curación:** Si `curation_state.completed == False`, el worker no procesa votos; los mensajes quedan en la cola hasta que el agente termine.
- **Integridad referencial:** Comprueba que `movie_id` exista en `movies`. Si no existe, se rechaza y desvía a `interactions.dlq` con motivo y emite ACK.
- **Idempotencia:** Upsert en `reviews` por `(user_id, movie_id)`, actualizando calificación, comentario y fecha; deduplicación de reentregas por `idempotency_key`.
- **Worker RabbitMQ:** Hilo dedicado con conexión `BlockingConnection` propia, `basic_qos(prefetch_count=10)` y reconexión con backoff.

### E1-D06: Proyección agregada y búsqueda de usuarios
- `data-reader` implementa `GET /users` mediante agregación sobre `reviews` agrupando por `user_id` (`user_name`, `user_email`, `reviews_count`), con caché en memoria invalidada al completarse la curación. Soporta parámetro `query: str | None` para búsqueda por prefijo de `user_id` o `user_name` (§7.3).

---

## 4. Arquitectura de Endpoints y Contratos

### Endpoints de `data-reader` (`http://data-reader:8000`)
*Requieren cabecera `Authorization: Bearer <service_token>`*

| Método | Ruta | Parámetros / Modelo | Respuesta |
|---|---|---|---|
| `GET` | `/health` | Ninguno (público interno) | `HealthCheckResponse` (rol `read`) |
| `GET` | `/movies` | Query: `MovieFilter`, `after_id`, `limit`, `page`, `page_size` | `CursorPage[MovieSummary]` o `OffsetPage[MovieSummary]` |
| `POST`| `/movies/batch` | Body: `MoviesBatchParams` (`movie_ids: list[str]`) | `list[MovieSummary]` |
| `GET` | `/movies/count` | Query: `MovieFilter` | `{"count": int}` |
| `GET` | `/movies/{movie_id}` | Path: `movie_id` | `MovieDetail` (o 404) |
| `GET` | `/genres` | Ninguno | `list[str]` (ordenados, tolerante a datos sucios) |
| `GET` | `/reviews` | Query: `after_id`, `limit`, `rating_is_null` | `CursorPage[ReviewItem]` |
| `POST`| `/reviews/batch` | Body: `ReviewsBatchParams` (`filter`, `after_id`, `limit`) | `CursorPage[ReviewItem]` |
| `GET` | `/reviews/count` | Query: `movie_id: str | None`, `user_id: str | None` | `{"count": int}` |
| `GET` | `/movies/{movie_id}/reviews`| Path: `movie_id`, Query: `page`, `page_size`, `sort_by`, `sort_dir` | `OffsetPage[ReviewItem]` |
| `GET` | `/users/{user_id}/reviews` | Path: `user_id`, Query: `page`, `page_size` | `OffsetPage[ReviewItem]` |
| `GET` | `/users` | Query: `query: str | None`, `page`, `page_size` | `OffsetPage[UserSummary]` |
| `GET` | `/users/{user_id}` | Path: `user_id` | `UserSummary` (o 404) |
| `GET` | `/curation-state` | Ninguno | `CurationState` (status 200 siempre) |
| `GET` | `/audit/summary` | Ninguno | `AuditSummaryResponse` (lectura de contadores $O(1)$) |
| `GET` | `/audit/details` | Query: `AuditDetailsParams` (`anomaly_type`, `entity_type`, paginación) | `OffsetPage[AuditEntry]` |

### Endpoints de `data-writer` (`http://data-writer:8000`)
*Requieren cabecera `Authorization: Bearer <cleaning_agent_token>`*

| Método | Ruta | Parámetros / Modelo | Respuesta |
|---|---|---|---|
| `GET` | `/health` | Ninguno (público interno) | `HealthCheckResponse` (Mongo `readWrite` + RabbitMQ) |
| `PATCH`| `/movies/{movie_id}` | Path: `movie_id`, Body: `UpdateMovieFieldsParams` | `{"id": str, "updated": bool}` |
| `POST`| `/movies/bulk-update` | Body: `BulkUpdateMoviesParams` (máx 500) | `{"matched_count": int, "modified_count": int}` |
| `PATCH`| `/reviews/{review_id}` | Path: `review_id`, Body: `UpdateReviewFieldsParams` | `{"id": str, "updated": bool}` |
| `POST`| `/reviews/bulk-update` | Body: `BulkUpdateReviewsParams` (máx 500) | `{"matched_count": int, "modified_count": int}` |
| `POST`| `/reviews/update-by-filter` | Body: `UpdateReviewsByFilterParams` | `{"matched_count": int, "modified_count": int}` |
| `POST`| `/entities/delete` | Body: `DeleteEntitiesParams` (`entity_type: EntityType`, `ids: list[str]`) | `{"deleted_count": int}` |
| `POST`| `/curation-state` | Body: `CurationState` (upsert en `_id: "curation"`) | `{"status": "ok"}` |
| `POST`| `/audit` | Body: `AuditEntry` (upsert idempotente) | `{"entry_id": str, "saved": bool}` |
| `POST`| `/audit/batch` | Body: `list[AuditEntry]` (máx 500) | `{"saved_count": int}` |

---

## 5. Desglose de Commits y Criterios de Aceptación (Tests)

### Commit 1: `feat(infra): tokens de servicio en secrets-init y dlx en rabbitmq` [x]
- **Commit:** `2177940` (en `feat/data-layer`)
- **Archivos modificados:**
  - `infra/secrets-init/init-secrets.sh`: agregar tokens por servicio (`catalog_token`, `recommender_token`, `user_service_token`, `cleaning_agent_token`, `llm_service_token`) con generación idempotente archivo por archivo.
  - `infra/rabbitmq/definitions.json`: configurar `"x-dead-letter-exchange": ""` y `"x-dead-letter-routing-key": "interactions.dlq"` en los argumentos de la cola `interactions`.
- **Comprobación superada:**
  - Ejecución de `init-secrets.sh`: genera los 5 tokens nuevos sin modificar los hashes de los secretos existentes.
  - Segunda ejecución de `init-secrets.sh`: no modifica ningún archivo.
  - Validación de `definitions.json`: sintaxis JSON válida y argumentos DLX configurados.
  - Comprobación en Docker: `docker compose up --build secrets-init rabbitmq broker-init` levanta sin errores.

### Commit 2: `feat(common): contratos de capa de datos, modelos tipados y tolerancia a datos crudos` [x]
- **Commit:** `178f854` (en `feat/data-layer`)
- **Archivos modificados:**
  - `libs/flix_common/src/flix_common/contracts/audit.py`: enum `AnomalyType`, `run_id` informativo y `AuditSummaryResponse`.
  - `libs/flix_common/src/flix_common/contracts/data_reader.py`: alias de tipos crudos (`RawYear`, `RawRuntime`, `RawGenres`, `RawRating`, `RawDate`), proyecciones livianas (`MovieSummary`, `ReviewItem`, `UserSummary`), paginación por cursor y offset con `total_pages` computado.
  - `libs/flix_common/src/flix_common/contracts/data_writer.py`: modelos de mutación cerrados (`MovieUpdateFields`, `ReviewUpdateFields`, `BulkUpdateMoviesParams`, `BulkUpdateReviewsParams`, `RepointReviewsParams`), límite `MAX_BATCH_SIZE = 500` y resultados estructurados.
  - `libs/flix_common/src/flix_common/contracts/__init__.py`: re-exports de contratos.
  - `libs/flix_common/src/flix_common/__init__.py`: re-exports principales.
  - `libs/flix_common/tests/test_contracts_audit.py`: tests de auditoría y enum.
  - `libs/flix_common/tests/test_contracts_data.py`: tests de asimetría tolerante/estricta, lotes y cursor.
- **Comprobación superada:**
  - `python -m pytest libs/flix_common`: 56/56 pasados.
  - `python -m ruff check libs/flix_common`: limpio sin errores.

### Commit 3a: `feat(data-reader): auth granular, cursor opaco y endpoints de catalogo y reseñas` [x]
- **Rama:** `feat/data-layer`
- **Archivos modificados/creados:**
  - `services/data-reader/requirements.txt`: remover `pika`.
  - `services/data-reader/Dockerfile`: copia de todos los módulos `*.py`.
  - `docker-compose.yml`: remover dependencia de `rabbitmq` y `broker-init` para `data-reader`.
  - `services/data-reader/auth.py`: validador Bearer Token con `hmac.compare_digest` contra secretos autorizados por llamador (`require_caller`), sin exponer OpenAPI ni docs.
  - `services/data-reader/cursor.py`: cursor opaco base64 `{"t": "oid"|"str", "v": "..."}`, 400 ante cursor malformado, queries tolerantes `build_id_query` y `build_movie_id_query`.
  - `services/data-reader/main.py`: endpoints de películas y reseñas con paginación por cursor (`after`, `limit + 1`, cálculo con último doc leído) y offset, filtros de catálogo, géneros con caché y entrega de documentos crudos para `cleaning_agent`.
  - `services/data-reader/tests/test_auth.py`: tests unitarios de auth (401, 403, 200, docs 404).
  - `services/data-reader/tests/test_reader_movies_reviews.py`: tests unitarios de cursor, batches crudos y géneros.
- **Comprobación superada:**
  - `python -m pytest -o pythonpath=services/data-reader services/data-reader/tests`: 11/11 pasados.
  - `python -m ruff check services/data-reader`: limpio sin errores.
  - Comprobación en Docker: `data-reader` levanta en `docker compose up -d data-reader` conectado a MongoDB; responde `200` en `/health`, `404` en `/docs` y `/openapi.json`, `401` sin token, `403` con token inválido, `200` con token válido de `catalog`, y `400` ante cursor inválido.

### Commit 3b: `feat(data-reader): usuarios, estado de curacion y auditoria` [x]
- **Rama:** `feat/data-layer`
- **Archivos modificados/creados:**
  - `libs/flix_common/src/flix_common/contracts/audit.py`: constante `DEFAULT_CURATION_STATE` (`completed=False, phase="cleaning"`), semántica de `unresolvable_reviews_count` como conteo vivo en reseñas.
  - `libs/flix_common/src/flix_common/__init__.py` y `contracts/__init__.py`: re-export de `DEFAULT_CURATION_STATE`.
  - `infra/secrets-init/init-secrets.sh`: remover secreto no utilizado `llm_service_token`.
  - `services/data-reader/auth.py`: mapa centralizado `ENDPOINT_SCOPES` con aislamiento RBAC estricto (exclusión de `cleaning_agent` en `/users*`).
  - `services/data-reader/main.py`: endpoints `GET /users` ($group con $min determinístico, caché de 60s con doble chequeo, exclusión de nulos/vacíos y búsqueda insensible por prefijo de user_id o subcadena de user_name), `GET /users/{user_id}`, `GET /users/{user_id}/reviews`, `GET /curation-state` (lookup singleton directo, 503 ante caída de Mongo), `GET /audit/summary` (un solo camino $group con caché de 5s y conteo vivo) y `GET /audit/details` (cursor opaco).
  - `services/data-reader/tests/test_auth.py`: test por tabla exhaustivo sobre la matriz RBAC completa.
  - `services/data-reader/tests/test_reader_users_audit.py`: tests unitarios con inyección de reloj para expiración de caché, paginación, filtros y fallbacks.
- **Comprobación superada:**
  - `python -m pytest libs/flix_common/tests`: 56/56 pasados.
  - `python -m pytest -o pythonpath=services/data-reader services/data-reader/tests`: 24/24 pasados.
  - `python -m ruff check libs/flix_common services/data-reader`: limpio sin errores.
  - Comprobación en vivo en contenedor Docker (`flix-data-reader`):
    - `/users?q=usr_00` devuelve resultados estables y ordenados entre llamadas.
    - `/users` devuelve exactamente 2.001 usuarios (todos con reseñas, excluyendo reviews huérfanas sin user_id).
    - `/curation-state` devuelve 200 con el default `{"completed": false, "phase": "cleaning"}` en base sin documento y 503 ante desconexión de Mongo.
    - `catalog` recibe 403 en `/users`; `recommender` y `user_service` reciben 403 en `/audit/*`.
    - Dos llamadas consecutivas a `/audit/summary` dentro de 5s ejecutan la agregación una sola vez (comprobado por log).

### Commit 4: `feat(data-writer): endpoints masivos de mutacion, auditoria idempotente y lifespan de indices` [x]
- **Rama:** `feat/data-layer`
- **Archivos modificados/creados:**
  - `libs/flix_common/src/flix_common/contracts/data_writer.py`: campos de detalle y conteo en `RepointResult`, validación contra duplicados y encadenamiento (A->B, B->C) en `RepointReviewsParams`, lista de `errors` en `BulkWriteResult`.
  - `libs/flix_common/src/flix_common/contracts/audit.py`: contrato `AuditBatchResult(saved_count, already_present_count)`.
  - `libs/flix_common/src/flix_common/__init__.py` y `contracts/__init__.py`: re-export de `AuditBatchResult`.
  - `services/data-writer/Dockerfile`: copia de todos los módulos `*.py`.
  - `services/data-writer/auth.py`: validador Bearer Token exclusivo para `cleaning_agent_token` con `hmac.compare_digest` y caching de secretos.
  - `services/data-writer/main.py`: endpoints masivos de mutación (`/movies/bulk-update`, `/reviews/bulk-update`, `/reviews/update-by-filter`, `/entities/delete`), auditoría idempotente con `$setOnInsert` (`/audit/batch`), persistencia de `POST /curation-state` con protección contra reversión (409 Conflict), lifespan con creación idempotente de índices inspeccionando `index_information()` (`audit_log` único, `reviews.rating_1`, `movies.genres_1`, e índice único de reseñas en warm start). Endpoints muertos de inserción eliminados.
  - `services/data-writer/tests/test_writer_api.py`: suite de 19 tests unitarios cubriendo RBAC (401, 403, 200), traducción de operadores y conversión `ObjectId`, manejo de `BulkWriteError` sin 500, reapuntado sin ciclos, eliminación idempotente, protección de warm start y creación de índices.
- **Comprobación superada:**
  - `python -m pytest libs/flix_common/tests`: 56/56 pasados.
  - `python -m pytest -o pythonpath=services/data-reader services/data-reader/tests`: 24/24 pasados.
  - `python -m pytest -o pythonpath=services/data-writer services/data-writer/tests`: 19/19 pasados.
  - `python -m ruff check libs/flix_common services/data-reader services/data-writer`: limpio sin errores.
  - Comprobación en vivo en contenedor Docker (`flix-data-writer`):
    - `GET /health` responde 200 con `role: "readWrite"` e `indexes_ready: true`.
    - Petición sin token devuelve 401 (`WWW-Authenticate: Bearer`).
    - Petición con `catalog_token` devuelve 403 (`Acceso exclusivo para cleaning-agent`).
    - Petición con `cleaning_agent_token` es aceptada.
    - `POST /audit/batch` es idempotente: primera corrida inserta con `$setOnInsert`, segunda corrida con el mismo documento y campo `before` modificado devuelve `saved_count: 0, already_present_count: 1` y preserva el `before` original en MongoDB sin sobreescribirlo.
    - `POST /curation-state` con `completed=True` activa la verificación y creación del índice único.
    - `POST /curation-state` intentando revertir de `completed=True` a `completed=False` responde 409 Conflict con mensaje de protección de warm start.

### Commit 5: `feat(common): cliente tipado DataWriterClient, DataReaderClient autenticado y cierre e1` [x]
- **Rama:** `feat/data-layer`
- **Archivos modificados/creados:**
  - `libs/flix_common/src/flix_common/client.py`: actualización de `DataReaderClient` con soporte de `token` Bearer en cabeceras HTTP y parámetro de búsqueda `q` en `get_users`. Creación e implementación completa de `DataWriterClient` (`bulk_update_movies`, `bulk_update_reviews`, `repoint_reviews`, `delete_entities`, `update_curation_state`, `save_audit_batch`, `check_health`) con manejo estructurado de errores (`DataWriterClientError`).
  - `libs/flix_common/src/flix_common/__init__.py`: re-export de `DataWriterClient` y `DataWriterClientError`.
  - `libs/flix_common/tests/test_client.py`: 11 tests unitarios exhaustivos para `DataReaderClient` y `DataWriterClient` (autenticación Bearer, manejo de 404/500/URLError, serialización segura de fechas y modelos Pydantic).
  - `scripts/test_data_layer_roundtrip.py`: script de integración y verificación roundtrip ejecutado en Docker (healthcheck, rechazo 401/403, mutación en writer y lectura inmediata en reader, auditoría idempotente $setOnInsert).
  - `scripts/verify_network.py`: corrección de tipos y limpieza de dependencias.
  - *Nota arquitectónica:* Conforme a la Opción A consensuada, el consumidor asíncrono de interacciones sobre RabbitMQ se traslada formalmente a la **Etapa E4** (`user-service`, consumidor en `data-writer`, frontend), cerrando la Capa de Datos E1 con clientes tipados operativos y listos para `cleaning-agent` (E2b).
- **Comprobación superada:**
  - `python -m pytest libs/flix_common/tests`: 67/67 pasados.
  - `python -m pytest -o pythonpath=services/data-reader services/data-reader/tests`: 24/24 pasados.
  - `python -m pytest -o pythonpath=services/data-writer services/data-writer/tests`: 19/19 pasados.
  - `python -m ruff check`: limpio en todo el repositorio.
  - Comprobación en vivo en Docker: `scripts/test_data_layer_roundtrip.py` pasa todas las aserciones en verde (health, RBAC 401/403, roundtrip movie update/read, audit batch idempotency y lectura en details).

---

## 6. Calendario y Cierre de Etapa E1

- **E1 (Capa de datos):** Cerrada exitosamente el **20/11/2026** (5 commits atómicos verificados con tests unitarios y pruebas dinámicas en Docker).
- **E2a (LLM de imputación) y E2b (Agente de limpieza):** 21/11 al 26/11.
- **E3a y E3b:** 27/11 al 30/11.
- **E4 (Interacciones asincrónicas y consumidor RabbitMQ):** 01/12 al 04/12.
- **E5 (Recomendador):** 05/12 al 08/12.
- **E4 e interacciones frontend:** 01/12 al 03/12.
- **E5 (Recomendador):** 04/12 al 06/12.
- **E6a, E6b y E7 (Cierre y entrega):** 06/12 al 08/12.

---

## 7. Criterios de Salida de E1

1. Commits C1 a C6 completados, testeados y commiteados con mensajes Conventional Commits en español.
2. Todas las rutas de acceso a MongoDB de `data-reader` y `data-writer` autenticadas con token.
3. Operaciones masivas probadas con `bulk_write` y auditoría idempotente.
4. Consumidor de interacciones con gating por curación, integridad referencial y DLQ operativo.
5. `docker compose up --build` levanta todo en verde y la suite de verificación de red pasa sin advertencias.
