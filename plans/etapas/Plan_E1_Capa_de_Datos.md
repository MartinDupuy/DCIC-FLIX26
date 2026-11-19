# Plan E1: Capa de Datos (Data Layer)

**Rama:** `feat/data-layer`  
**Servicios involucrados:** `services/data-reader`, `services/data-writer`, `libs/flix_common`, `infra/secrets-init`, `infra/rabbitmq`  
**Objetivo:** Que ningún otro microservicio acceda directamente a MongoDB y que todo acceso a datos quede mediado por `data-reader` (lecturas HTTP REST con token) y `data-writer` (mutaciones HTTP REST masivas/acotadas con token e ingesta asíncrona de interacciones por RabbitMQ).  
**Dependencia:** Etapa E0 (Contratos) finalizada y mergeada en `main` (`39b0bc3`).

> [!IMPORTANT]
> A partir de la simplificación arquitectónica aprobada en E0 (`fix/contratos`), el acceso a datos se realiza mediante **HTTP interno tipado sobre la red `messaging` con autenticación por Bearer Token** generado en `secrets-init`. RabbitMQ se reserva estrictamente para eventos (`system.events`), canal de inferencia LLM (`llm.requests`/`llm.responses`), e ingesta de interacciones (`interactions`, `interactions.dlq`). `data-reader` no se conecta al broker; `data-writer` mantiene endpoints HTTP de mutación masiva y un consumidor en background de `interactions` con gating condicionado al estado de curación.

---

## 1. Verificaciones Técnicas Previas (Resultados sobre el Repositorio Real)

| Elemento verificado | Hallazgo en el repositorio | Decisión adoptada |
|---|---|---|
| **Conexión de `data-reader` a RabbitMQ** | En `services/data-reader/main.py` y `init-broker.sh` ya se removió `data_reader`. `scripts/verify_network.py` solo prueba socket TCP l4 hacia el puerto 5672 porque ambos están en `messaging`. | Eliminar `pika` de `requirements.txt` del reader. Mantener el aislamiento estricto en código y verificar rechazo 401/403 en HTTP. |
| **Tipos en dataset: `movies._id` y `reviews.movie_id`** | Inspección de 61.488 reseñas y 19.842 películas: el 100% de `movie_id` en `reviews` son `{"$oid": ...}`, idénticos a `_id` en `movies`. Al importar con `mongoimport`, ambos se convierten en MongoDB `ObjectId`. | Las búsquedas y joins de integridad referencial usan `ObjectId(movie_id)`. Búsqueda tolerante usando `{"$in": [ObjectId(id), str(id)]}` si la cadena es hex válida. |
| **Campos de usuarios en reseñas** | Inspección de 61.488 reseñas: 0 reseñas con `user_name` nulo/ausente, 0 reseñas con `user_email` nulo/ausente. | La agregación de usuarios sobre `reviews` es segura y completa; no hay usuarios anónimos ni sin email en el dataset base. |
| **Anomalías de tipos en `movies`** | `year` contiene `int`, `str` y `NoneType`. `genres` contiene `list`, `str` (delimitado) y `NoneType`. | Los filtros de consulta deben tolerar tipos sucios antes de la curación (`year` busca `int` o `str`; `genres` busca en array o por coincidencia en string). |
| **Índices en `mongo-init.sh`** | `mongo-init.sh` crea índices simples `{title: 1}`, `{year: 1}` en movies, y `{movie_id: 1}`, `{user_id: 1}`, `{movie_id: 1, user_id: 1}` (no único) en reviews. | El índice sobre `(movie_id, user_id)` **no es único** en la base original (por eso hay duplicados a curar). Un índice único solo se puede crear tras la deduplicación del agente. |
| **Configuración de DLQ en `definitions.json`** | Cola `interactions` declarada en `definitions.json` sin `x-dead-letter-exchange` en sus `arguments`. `data_writer` tiene permiso `write` en exchange `interactions` y binding a `interactions.dlq`. | Configurar `x-dead-letter-exchange: "interactions"` y `x-dead-letter-routing-key: "interactions.dlq"` en `definitions.json`, permitiendo tanto desvío automático de NACKs como publicación explícita con motivo. |
| **Campos en `AuditEntry` de E0** | Posee `entry_id`, `anomaly_type`, `entity_type`, `entity_id`, `description`, `before`, `after`, `llm_justification`, `timestamp`. | Falta `run_id` (para reintentos de curación). Se agrega con valor default `"initial"`. |

---

## 2. Requisitos del enunciado que cubre

- **§3 Aislamiento y mínimo privilegio:** solo `data-reader` (rol `read`) y `data-writer` (rol `readWrite`) tienen acceso a la red `data` y conexión a MongoDB (`peliculas-proyectos`).
- **§3 Autenticación y control de acceso interservicio:** protección de endpoints internos en la red `messaging` con tokens de servicio generados por `secrets-init`.
- **§3 Acceso mediado a la base:** todo acceso a los datos pasa por `data-reader` y `data-writer`.
- **§3 Ingesta asincrónica y persistencia confiable:** base del consumidor en `data-writer` que absorbe ráfagas de interacciones desde `interactions`, garantizando integridad referencial y DLQ.
- **§4.A.3 y §7.6 Gating de interacciones por curación:** el consumidor de `data-writer` no persiste votos mientras el sistema no esté en estado `completed`.
- **§4.B Warm start:** lectura rápida del singleton persistido `curation_state` (`_id: "curation"`) para omitir la curación en arranques posteriores.
- **§5 Soporte de operaciones masivas eficientes:** actualización masiva (`bulk-update`), actualización por filtro (`update-by-filter`), borrado genérico por IDs, y auditoría idempotente.

---

## 3. Decisiones Técnicas Aprobadas para E1

### E1-D01: Autenticación interna por Bearer Tokens en la red `messaging`
- **Problema:** En HTTP, cualquier contenedor en `messaging` (incluyendo `llm-service` con egress) puede alcanzar `data-writer:8000` y mutar o borrar datos sin credenciales.
- **Solución:**
  - `secrets-init` genera tokens criptográficos por servicio: `catalog_token`, `recommender_token`, `user_service_token`, `cleaning_agent_token`, `llm_service_token`.
  - Los endpoints de `data-writer` exigen `Authorization: Bearer <token>`. Los endpoints masivos y de auditoría (`/bulk-update`, `/entities/delete`, `/audit/*`, `/curation-state`) **solo aceptan `cleaning_agent_token`**.
  - Los endpoints de `data-reader` validan que el token pertenezca a un servicio autorizado (`catalog`, `recommender`, `user-service`, `cleaning-agent`, `llm-service`).
  - Si falta el token o no tiene permisos: respuesta HTTP 401 Unauthorized o 403 Forbidden.
  - La suite de verificación de red comprueba que llamadas no autenticadas sean rechazadas.

### E1-D02: Paginación por cursor para lotes de curación y offset para catálogo
- **Problema:** Paginación con `skip`/`limit` sobre colecciones mutadas in-place por el agente saltea o repite documentos y degrada el rendimiento a $O(N)$.
- **Solución:**
  - **Paginación por cursor:** Rutas de lote para el agente (`GET /movies`, `GET /reviews`) soportan `after_id: str | None` y `limit: int` (orden fijo `_id: 1`). Respuesta tipada `CursorPage[T]` con `items`, `next_cursor` y `has_more`.
  - **Paginación por offset:** Soportada para el catálogo (`page: int`, `page_size: int`) con orden determinístico por año/título.
  - **Límites unificados:** Paginación máxima de 200 items; operaciones por lote (`bulk-update`, `delete`, `audit/batch`) con tope máximo de 500 items por request validado en Pydantic.

### E1-D03: Auditoría idempotente, orden de escritura y caché de métricas
- **Problema:** Mongo standalone no tiene transacciones ACID multidocumento. Una caída en la curación puede duplicar auditoría o dejar cambios sin `before`.
- **Solución:**
  - **Orden estricto:** El agente escribe primero la auditoría (con estado `before`) y luego ejecuta la mutación.
  - **Auditoría idempotente:** Índice único en `audit_log` sobre `(entity_type, entity_id, anomaly_type, run_id)`. Los endpoints `POST /audit` y `POST /audit/batch` realizan `update_one(..., {"$set": entry}, upsert=True)`.
  - **Resumen optimizado:** `/audit/summary` no ejecuta `$group` masivo en cada polling del frontend: lee de un documento de contadores consolidados `audit_summary` actualizado en cada lote o mantenido con caché de corta duración (TTL 5 s).
  - **Singleton de curación:** `curation_state` se almacena como documento único con `_id: "curation"`. `GET /curation-state` devuelve siempre HTTP 200 con `{completed: false, phase: "pending", ...}` si aún no ha iniciado.

### E1-D04: Ampliación de la superficie de mutación y depuración de endpoints muertos
- **Problema:** `PATCH /{id}` individual requiere miles de llamadas HTTP. Faltan endpoints para reasignar reseñas de películas duplicadas y sobran endpoints de inserción que nadie llama.
- **Solución:**
  - **Endpoints masivos nuevos:**
    - `POST /movies/bulk-update` y `POST /reviews/bulk-update`: reciben lista de `{id: str, set: dict[str, Any], unset: list[str] | None}` ejecutada vía `bulk_write(ordered=False)`.
    - `POST /reviews/update-by-filter`: recibe `{filter: dict[str, Any], set: dict[str, Any]}` (restringido a filtro por `movie_id`) para reapuntar reseñas tras deduplicar películas.
  - **Depuración de endpoints muertos:** Se eliminan `POST /movies`, `POST /movies/batch` y `POST /reviews/batch` de `data-writer`. El dataset se carga en la inicialización y el agente no inserta películas ni reseñas nuevas.
  - **Filtros en conteos:** `/movies/count` acepta `MovieFilter` y `/reviews/count` acepta filtros por `movie_id` y `user_id`.
  - **Proyecciones:** Los listados devuelven `MovieSummary` (sin `fullplot` ni campos pesados); el detalle completo se entrega en `/movies/{id}`.

### E1-D05: Gating por curación, integridad referencial y DLQ en el consumidor
- **Problema:** El consumidor de interacciones no debe admitir votos antes de terminar la curación (§4.A.3), no debe crear reseñas huérfanas y debe manejar reconexiones sin bloquear heartbeats.
- **Solución:**
  - **Gating de curación:** Antes de procesar un mensaje, el worker verifica el estado `curation_state`. Si `completed: false`, el worker pausa el consumo o rechaza con requeue diferido, dejando los mensajes en la cola `interactions` intactos hasta que el agente termine.
  - **Integridad referencial:** Antes de persistir una interacción, comprueba que `movie_id` exista en la colección `movies`. Si no existe, se rechaza y envía a `interactions.dlq` con metadato de motivo y emite ACK.
  - **Regla de idempotencia de interacción:** Upsert en `reviews` por `(user_id, movie_id)`, actualizando calificación, comentario y fecha; deduplicación de reentregas por `idempotency_key`.
  - **Worker de RabbitMQ:** Hilo dedicado con conexión `BlockingConnection` exclusiva, `basic_qos(prefetch_count=10)`, bucle de reconexión con backoff exponencial, y publicación de `ReviewPersistedEvent` en `system.events`.

### E1-D06: Proyección agregada y búsqueda de usuarios
- **Solución:** `data-reader` implementa `GET /users` mediante agregación sobre `reviews` agrupando por `user_id` (`user_name`, `user_email`, `reviews_count`), cacheando el resultado en memoria con invalidación al completarse la curación. Soporta parámetro `query: str | None` para búsqueda por prefijo de `user_id` o `user_name` (requerido por el selector de §7.3).

---

## 4. Arquitectura de Endpoints y Contratos

### Endpoints de `data-reader` (`http://data-reader:8000`)
*Todos los endpoints requieren cabecera `Authorization: Bearer <service_token>`*

| Método | Ruta | Parámetros / Modelo | Respuesta |
|---|---|---|---|
| `GET` | `/health` | Ninguno (público interno) | `HealthCheckResponse` (verifica rol `read`) |
| `GET` | `/movies` | Query: `MovieFilter`, `after_id: str | None`, `limit: int`, `page: int | None`, `page_size: int | None` | `CursorPage[MovieSummary]` o `OffsetPage[MovieSummary]` |
| `POST`| `/movies/batch` | Body: `MoviesBatchParams` (`movie_ids: list[str]`) | `list[MovieSummary]` |
| `GET` | `/movies/count` | Query: `MovieFilter` | `{"count": int}` |
| `GET` | `/movies/{movie_id}` | Path: `movie_id` | `MovieDetail` (o 404) |
| `GET` | `/genres` | Ninguno | `list[str]` (ordenados, tolerante a datos sucios) |
| `GET` | `/reviews` | Query: `after_id: str | None`, `limit: int`, `rating_is_null: bool | None` | `CursorPage[ReviewItem]` |
| `POST`| `/reviews/batch` | Body: `ReviewsBatchParams` (`filter`, `after_id`, `limit`) | `CursorPage[ReviewItem]` |
| `GET` | `/reviews/count` | Query: `movie_id: str | None`, `user_id: str | None` | `{"count": int}` |
| `GET` | `/movies/{movie_id}/reviews`| Path: `movie_id`, Query: `page`, `page_size`, `sort_by`, `sort_dir` | `OffsetPage[ReviewItem]` |
| `GET` | `/users/{user_id}/reviews` | Path: `user_id`, Query: `page`, `page_size` | `OffsetPage[ReviewItem]` |
| `GET` | `/users` | Query: `query: str | None`, `page: int`, `page_size: int` | `OffsetPage[UserSummary]` |
| `GET` | `/users/{user_id}` | Path: `user_id` | `UserSummary` (o 404) |
| `GET` | `/curation-state` | Ninguno | `CurationState` (status 200 siempre) |
| `GET` | `/audit/summary` | Ninguno | `AuditSummaryResponse` (lectura de contadores $O(1)$) |
| `GET` | `/audit/details` | Query: `AuditDetailsParams` (`anomaly_type`, `entity_type`, paginación) | `OffsetPage[AuditEntry]` |

### Endpoints de `data-writer` (`http://data-writer:8000`)
*Todos los endpoints requieren cabecera `Authorization: Bearer <cleaning_agent_token>`*

| Método | Ruta | Parámetros / Modelo | Respuesta |
|---|---|---|---|
| `GET` | `/health` | Ninguno (público interno) | `HealthCheckResponse` (Mongo `readWrite` + RabbitMQ) |
| `PATCH`| `/movies/{movie_id}` | Path: `movie_id`, Body: `UpdateMovieFieldsParams` | `{"id": str, "updated": bool}` |
| `POST`| `/movies/bulk-update` | Body: `BulkUpdateMoviesParams` (`items: list[BulkUpdateItem]`, máx 500) | `{"matched_count": int, "modified_count": int}` |
| `PATCH`| `/reviews/{review_id}` | Path: `review_id`, Body: `UpdateReviewFieldsParams` | `{"id": str, "updated": bool}` |
| `POST`| `/reviews/bulk-update` | Body: `BulkUpdateReviewsParams` (`items: list[BulkUpdateItem]`, máx 500) | `{"matched_count": int, "modified_count": int}` |
| `POST`| `/reviews/update-by-filter` | Body: `UpdateReviewsByFilterParams` (`filter: dict`, `set: dict`) | `{"matched_count": int, "modified_count": int}` |
| `POST`| `/entities/delete` | Body: `DeleteEntitiesParams` (`entity_type: EntityType`, `ids: list[str]`) | `{"deleted_count": int}` |
| `POST`| `/curation-state` | Body: `CurationState` (upsert en `_id: "curation"`) | `{"status": "ok"}` |
| `POST`| `/audit` | Body: `AuditEntry` (upsert idempotente por clave única) | `{"entry_id": str, "saved": bool}` |
| `POST`| `/audit/batch` | Body: `list[AuditEntry]` (máximo 500) | `{"saved_count": int}` |

---

## 5. Desglose de Commits y Criterios de Aceptación (Tests)

### Commit 1: `feat(infra): generacion de tokens de servicio y configuracion dlq` [ ]
- **Rama:** `feat/data-layer`
- **Archivos a modificar/crear:**
  - `infra/secrets-init/init-secrets.sh`: generar tokens criptográficos para los servicios (`catalog_token`, `recommender_token`, `user_service_token`, `cleaning_agent_token`, `llm_service_token`).
  - `infra/rabbitmq/definitions.json`: agregar argumentos `"x-dead-letter-exchange": "interactions"` y `"x-dead-letter-routing-key": "interactions.dlq"` a la cola `interactions`.
  - `libs/flix_common/src/flix_common/contracts/`: tipado de `MovieSummary`, `MovieDetail`, `ReviewItem`, `UserSummary`, `CursorPage`, `OffsetPage`, y modelos de actualización masiva.
  - `libs/flix_common/tests/`: tests de validación para los nuevos contratos y modelos.
- **Comprobación:**
  - `python -m pytest libs/flix_common` en verde.
  - `secrets-init` genera los tokens en `/run/secrets`.
  - Comprobación en Docker: inspección de `definitions.json` en RabbitMQ reflejando los argumentos DLX.

### Commit 2: `feat(data-reader): endpoints de consulta con paginacion por cursor, proyecciones y auth` [ ]
- **Rama:** `feat/data-layer`
- **Archivos a modificar/crear:**
  - `services/data-reader/requirements.txt`: remover `pika`.
  - `services/data-reader/auth.py`: middleware/dependencia FastAPI para validar Bearer Token contra secretos autorizados.
  - `services/data-reader/main.py`: implementación de rutas con cursor pagination, proyecciones de campos, filtros tolerantes a datos sucios, caché de usuarios y estado de curación por defecto.
  - `services/data-reader/tests/test_reader_api.py`: suite unitaria exhaustiva testeando endpoints con y sin token (401/403), cursores y filtros.
- **Comprobación:**
  - `python -m pytest services/data-reader/tests` en verde al 100%.
  - `python -m ruff check services/data-reader` limpio.
  - Comprobación en Docker: `curl` sin token a `/movies` da 401; con token da 200. Intento de escritura en Mongo con credenciales de reader falla con `OperationFailure`.

### Commit 3: `feat(data-writer): endpoints masivos de mutacion, auditoria idempotente y lifespan de indices` [ ]
- **Rama:** `feat/data-layer`
- **Archivos a modificar/crear:**
  - `services/data-writer/auth.py`: validador exclusivo para `cleaning_agent_token`.
  - `services/data-writer/main.py`: endpoints `bulk-update`, `update-by-filter`, `entities/delete`, `/audit` y `/curation-state`. Lifespan con creación idempotente de índices (`audit_log` único, `reviews.rating`, `movies.genres`) antes de habilitar `/health`.
  - `services/data-writer/tests/test_writer_api.py`: suite de tests unitarios verificando `bulk_write`, borrados, upsert de auditoría y rechazo de tokens inválidos.
- **Comprobación:**
  - `python -m pytest services/data-writer/tests` en verde.
  - `python -m ruff check services/data-writer` limpio.
  - Comprobación en Docker: índice único creado en `audit_log`, llamadas masivas idempotentes, endpoints de inserción muertos no existen.

### Commit 4: `feat(data-writer): consumidor de interacciones con gating por curacion y dlq` [ ]
- **Rama:** `feat/data-layer`
- **Archivos a modificar/crear:**
  - `services/data-writer/consumer.py`: worker RabbitMQ en hilo dedicado con conexión pika exclusiva, reconexión con backoff, verificación de `curation_state.completed`, validación de existencia de `movie_id`, upsert por `(user_id, movie_id)`, publicación de `ReviewPersistedEvent` y ruteo a DLQ.
  - `services/data-writer/main.py`: integración y control de arranque/parada en el lifespan de FastAPI.
  - `services/data-writer/tests/test_consumer.py`: tests simulando mensajes válidos, inexistentes (DLQ) y gating en estado pending.
- **Comprobación:**
  - `python -m pytest services/data-writer/tests` en verde.
  - Comprobación en Docker: con `curation_state` incompleto los mensajes quedan en cola; al completarse se procesan y emiten evento a `system.events`.

### Commit 5: `feat(common): cliente tipado DataWriterClient, DataReaderClient autenticado y cierre e1` [ ]
- **Rama:** `feat/data-layer`
- **Archivos a modificar/crear:**
  - `libs/flix_common/src/flix_common/client.py`: actualización de `DataReaderClient` y creación de `DataWriterClient` con soporte de `token` en cabeceras HTTP y métodos `def` síncronos para ejecución segura en threadpool.
  - `scripts/verify_network.py`: incorporar validación de rechazo 401 sin token en endpoints internos.
  - `scripts/test_data_layer_roundtrip.py`: script de integración de punta a punta entre writer y reader.
  - `plans/etapas/Plan_E1_Capa_de_Datos.md`: cierre y hashes de commits.
- **Comprobación:**
  - `python -m pytest` en todo el repositorio.
  - `python -m ruff check .` limpio.
  - `docker compose up --build` arranca en verde sin errores.
  - `python scripts/verify_network.py` pasa con todas las aserciones en verde.

---

## 6. Calendario Propuesto Ajustado

Para no comprometer la calidad ni saltearse el ciclo de cinco pasos con comprobaciones reales en Docker:

- **E1 (Capa de datos):** Cierre el **22/11/2026** (3 días de trabajo minucioso para 5 commits).
- **E2a y E2b:** 23/11 al 27/11.
- **E3a y E3b:** 27/11 al 30/11.
- **E4 e interacciones frontend:** 01/12 al 03/12.
- **E5 (Recomendador):** 04/12 al 06/12.
- **E6a, E6b y E7 (Cierre y entrega):** 06/12 al 08/12.

---

## 7. Criterios de Salida de E1

1. Commits C1 a C5 completados, testeados y commiteados con mensajes Conventional Commits en español.
2. Todas las rutas de acceso a MongoDB de `data-reader` y `data-writer` autenticadas con token.
3. Operaciones masivas probadas con `bulk_write` y auditoría idempotente.
4. Consumidor de interacciones con gating por curación, integridad referencial y DLQ operativo.
5. `docker compose up --build` levanta todo en verde y la suite de verificación de red pasa sin advertencias.
