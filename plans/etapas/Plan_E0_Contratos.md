# Plan E0: Contratos

**Rama:** `feat/contratos`
**Servicios:** `flix_common`, `infra/rabbitmq` (topología).
**Objetivo:** que todos los servicios hablen un mismo idioma antes de implementarse, sin acoplamientos improvisados.
**Dependencia:** esqueleto finalizado (C1–C12 en `main`).

> [!IMPORTANT]
> Esta etapa no produce servicios funcionales: solo define los modelos Pydantic, las constantes de mensajería y la topología del broker que consumirán E1 en adelante. Ningún `main.py` cambia; solo crecen `flix_common` y la infraestructura de RabbitMQ.

## Requisitos del enunciado que cubre

- §3 Coordinación y comunicación interservicio: contratos, eventos y mecanismos de comunicación interna definidos.
- §3 Desacoplamiento funcional: cada componente con una responsabilidad cohesiva y un contrato explícito.
- §3 Infraestructura base: cualquier cola nueva se declara en el compose, sin pasos manuales.

## Decisiones abiertas

Estas decisiones deben consensuarse con el equipo **antes** de empezar la implementación. Cada una incluye una propuesta y alternativas.

### DA-01: Esquema de errores y tiempos máximos de las llamadas RPC

**Propuesta:** un modelo `RpcError` con campos `code: str` (código corto tipo `NOT_FOUND`, `TIMEOUT`, `INTERNAL`) y `detail: str`. Las respuestas RPC se envuelven en un modelo `RpcResponse[T]` con `success: bool`, `data: T | None` y `error: RpcError | None`. Timeout por defecto de 10 s para operaciones simples y 30 s para operaciones masivas (lotes de más de 100 documentos), configurable como constante en `flix_common`.

**Alternativas:**
- (A) Sin wrapper: cada operación define su propio esquema de respuesta y de error.
- (B) Excepciones serializadas literalmente: arriesga acoplar la implementación interna.

### DA-02: Versionado de los contratos

**Propuesta:** no incluir un campo `version` en el payload por ahora. El contrato está acoplado al código del repositorio y todos los servicios se despliegan juntos con `docker compose up --build`. Si en el futuro hay despliegues independientes, se agrega el campo entonces.

**Alternativa:** campo `contract_version: int = 1` en cada mensaje desde el inicio, con lógica de rechazo si el consumidor no soporta la versión recibida.

### DA-03: Cola de mensajes fallidos (DLQ) de interacciones

**Propuesta:** declararla aquí en E0, como parte de la topología completa, para que al llegar a E4 las colas ya existan. Nombre: `interactions.dlq`, sin binding a `system.events` (los mensajes los rutea el consumidor de `data-writer` directamente). Se declara en `definitions.json` y se agrega a los permisos de escritura de `data_writer` en `broker-init`.

**Alternativa:** postergar la declaración a E4, cuando se implemente el consumidor. Riesgo: si un servicio intenta publicar antes, falla silenciosamente.

## Inventario de lo que se agrega

### 1. Nuevas constantes en `flix_common/messaging.py`

A las constantes existentes del esqueleto (`EXCHANGE_SYSTEM_EVENTS`, `QUEUE_RAW_DATA`, `QUEUE_CLEANED_DATA`, `QUEUE_RECOMMENDATIONS`, `QUEUE_CATALOG_UPDATES` y sus routing keys) se agregan:

#### Colas RPC de la capa de datos

| Constante | Valor | Propósito |
|---|---|---|
| `QUEUE_DATA_READ_REQUESTS` | `data.read.requests` | Peticiones RPC al data-reader |
| `QUEUE_DATA_READ_RESPONSES` | `data.read.responses` | Respuestas RPC del data-reader |
| `QUEUE_DATA_WRITE_REQUESTS` | `data.write.requests` | Peticiones RPC al data-writer |
| `QUEUE_DATA_WRITE_RESPONSES` | `data.write.responses` | Respuestas RPC del data-writer |

#### Colas del canal de imputación (D5)

| Constante | Valor | Propósito |
|---|---|---|
| `QUEUE_LLM_REQUESTS` | `llm.requests` | Pedidos de imputación del cleaning-agent al llm-service |
| `QUEUE_LLM_RESPONSES` | `llm.responses` | Respuestas de imputación del llm-service al cleaning-agent |

#### Cola de interacciones y DLQ (si se aprueba DA-03)

| Constante | Valor | Propósito |
|---|---|---|
| `QUEUE_INTERACTIONS` | `interactions` | Votos y comentarios publicados por user-service |
| `QUEUE_INTERACTIONS_DLQ` | `interactions.dlq` | Mensajes de interacción que fallaron el procesamiento |

#### Routing keys de eventos del ciclo de vida sobre `system.events`

| Constante | Valor | Productor | Consumidor |
|---|---|---|---|
| `RK_CLEANING_PROGRESS` | `lifecycle.cleaning.progress` | cleaning-agent | catalog-service (para `/api/status`) |
| `RK_CLEANING_DONE` | `lifecycle.cleaning.done` | cleaning-agent | catalog-service, recommender-service |
| `RK_DATA_READY` | `lifecycle.data.ready` | cleaning-agent | catalog-service, recommender-service |
| `RK_RECOMMENDER_READY` | `lifecycle.recommender.ready` | recommender-service | catalog-service (para `/api/status`) |
| `RK_REVIEW_PERSISTED` | `lifecycle.review.persisted` | data-writer | recommender-service (refresco opcional) |

#### Colas de eventos del ciclo de vida (suscritas al exchange `system.events`)

| Constante | Valor | Bindings (routing keys) | Consumidor |
|---|---|---|---|
| `QUEUE_LIFECYCLE_CATALOG` | `lifecycle.catalog` | `lifecycle.#` | catalog-service |
| `QUEUE_LIFECYCLE_RECOMMENDER` | `lifecycle.recommender` | `lifecycle.cleaning.done`, `lifecycle.data.ready`, `lifecycle.review.persisted` | recommender-service |

> [!NOTE]
> Las colas del esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`) se conservan porque los servicios ya las referenciaron y el compose arranca con ellas. Se evaluará en etapas posteriores si alguna se reutiliza o se depreca. Las constantes existentes no se eliminan.

### 2. Nuevos modelos Pydantic en `flix_common`

Se organizan en módulos nuevos bajo `flix_common/`:

#### `flix_common/rpc.py` — Infraestructura RPC

```python
# Constantes de timeout
RPC_TIMEOUT_DEFAULT = 10       # segundos
RPC_TIMEOUT_BULK = 30          # segundos

class RpcError(BaseModel):
    code: str                  # NOT_FOUND, TIMEOUT, INTERNAL, VALIDATION_ERROR
    detail: str

class RpcRequest(BaseMessage):
    """Petición RPC genérica. Extiende BaseMessage con correlation_id y reply_to."""
    correlation_id: str        # UUID, para correlacionar respuesta
    reply_to: str              # cola donde espera la respuesta
    operation: str             # nombre de la operación (ej: "get_movies")
    # payload heredado de BaseMessage contiene los parámetros

class RpcResponse(BaseModel):
    """Respuesta RPC genérica."""
    correlation_id: str
    success: bool
    data: dict[str, Any] | list[Any] | None = None
    error: RpcError | None = None
    timestamp: datetime
```

#### `flix_common/contracts/data_reader.py` — Operaciones del data-reader

```python
class PaginationParams(BaseModel):
    page: int = 1
    page_size: int = 50        # máx 200

class MovieFilter(BaseModel):
    genre: str | None = None
    title_search: str | None = None
    year_min: int | None = None
    year_max: int | None = None

# Operaciones (valor del campo "operation" en RpcRequest)
OP_GET_MOVIES = "get_movies"              # payload: MovieFilter + PaginationParams
OP_GET_MOVIE_BY_ID = "get_movie_by_id"    # payload: {"movie_id": str}
OP_GET_REVIEWS = "get_reviews"            # payload: {"movie_id": str} + PaginationParams
OP_GET_REVIEWS_BY_USER = "get_reviews_by_user"  # payload: {"user_id": str} + PaginationParams
OP_GET_USERS = "get_users"                # payload: PaginationParams
OP_GET_USER_BY_ID = "get_user_by_id"      # payload: {"user_id": str}
OP_GET_CURATION_STATE = "get_curation_state"    # payload: {}
OP_GET_AUDIT_SUMMARY = "get_audit_summary"      # payload: {}
OP_GET_AUDIT_DETAILS = "get_audit_details"      # payload: {"anomaly_type": str | None} + PaginationParams
OP_GET_MOVIES_BATCH = "get_movies_batch"  # payload: {"movie_ids": list[str]}
OP_GET_REVIEWS_BATCH = "get_reviews_batch"  # payload: {"filter": dict} + PaginationParams
OP_COUNT_MOVIES = "count_movies"          # payload: MovieFilter
OP_COUNT_REVIEWS = "count_reviews"        # payload: {"movie_id": str | None}
OP_GET_GENRES = "get_genres"              # payload: {} → lista de géneros únicos
```

#### `flix_common/contracts/data_writer.py` — Operaciones del data-writer

```python
# Operaciones de escritura
OP_UPSERT_MOVIE = "upsert_movie"              # payload: documento completo
OP_UPSERT_MOVIES_BATCH = "upsert_movies_batch"  # payload: {"movies": list[dict]}
OP_DELETE_MOVIES = "delete_movies"             # payload: {"movie_ids": list[str]}
OP_UPSERT_REVIEW = "upsert_review"            # payload: documento completo
OP_UPSERT_REVIEWS_BATCH = "upsert_reviews_batch"  # payload: {"reviews": list[dict]}
OP_DELETE_REVIEWS = "delete_reviews"           # payload: {"review_ids": list[str]}
OP_SET_CURATION_STATE = "set_curation_state"   # payload: CurationState
OP_SAVE_AUDIT_ENTRY = "save_audit_entry"       # payload: AuditEntry
OP_SAVE_AUDIT_ENTRIES_BATCH = "save_audit_entries_batch"  # payload: {"entries": list[AuditEntry]}
OP_UPDATE_MOVIE_FIELDS = "update_movie_fields"  # payload: {"movie_id": str, "fields": dict}
OP_UPDATE_REVIEW_FIELDS = "update_review_fields"  # payload: {"review_id": str, "fields": dict}
```

#### `flix_common/contracts/lifecycle.py` — Eventos del ciclo de vida

```python
class CleaningProgressEvent(BaseMessage):
    """Publicado periódicamente por cleaning-agent durante la curación."""
    source: str = "cleaning-agent"
    event_type: str = "lifecycle.cleaning.progress"
    # payload: {"phase": str, "progress_pct": float, "detail": str}

class DataReadyEvent(BaseMessage):
    """Publicado por cleaning-agent cuando la curación termina."""
    source: str = "cleaning-agent"
    event_type: str = "lifecycle.data.ready"
    # payload: {"total_movies": int, "total_reviews": int, "curation_duration_s": float}

class RecommenderReadyEvent(BaseMessage):
    """Publicado por recommender-service cuando termina de indexar."""
    source: str = "recommender-service"
    event_type: str = "lifecycle.recommender.ready"
    # payload: {"index_size": int, "indexing_duration_s": float}

class ReviewPersistedEvent(BaseMessage):
    """Publicado por data-writer cada vez que persiste una nueva reseña."""
    source: str = "data-writer"
    event_type: str = "lifecycle.review.persisted"
    # payload: {"review_id": str, "movie_id": str, "user_id": str}
```

#### `flix_common/contracts/interaction.py` — Contrato de interacción

```python
class UserInteraction(BaseModel):
    """Voto + comentario de un usuario sobre una película."""
    user_id: str                     # ej: "usr_0001"
    movie_id: str                    # ObjectId como string
    rating: int = Field(ge=1, le=5)  # calificación de 1 a 5
    comment: str = ""                # texto libre, puede estar vacío
    idempotency_key: str             # UUID generado por el frontend, evita duplicados
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```

#### `flix_common/contracts/llm.py` — Canal de imputación (D5)

```python
class ReviewForImputation(BaseModel):
    """Una reseña individual cuyo rating es null y necesita inferencia."""
    review_id: str
    movie_id: str
    movie_title: str
    review_text: str

class LlmImputationRequest(BaseMessage):
    """Lote de reseñas enviadas por cleaning-agent a llm-service."""
    source: str = "cleaning-agent"
    event_type: str = "llm.imputation.request"
    # payload: {"batch_id": str, "reviews": list[ReviewForImputation]}

class ImputedRating(BaseModel):
    """Resultado de imputación para una reseña."""
    review_id: str
    rating: int = Field(ge=1, le=5)
    justification: str              # explicación del modelo

class LlmImputationResponse(BaseMessage):
    """Respuesta del llm-service con los ratings inferidos."""
    source: str = "llm-service"
    event_type: str = "llm.imputation.response"
    # payload: {"batch_id": str, "results": list[ImputedRating], "failed_ids": list[str]}
```

#### `flix_common/contracts/audit.py` — Modelos de auditoría

```python
class AuditEntry(BaseModel):
    """Registro de una anomalía diagnosticada y corregida."""
    entry_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    anomaly_type: str               # ej: "duplicate_movie", "corrupt_year", "orphan_review"
    entity_type: str                # "movie" | "review"
    entity_id: str                  # ObjectId del documento afectado
    description: str                # descripción legible
    before: dict[str, Any] | None = None  # campos antes de la corrección (None si eliminación)
    after: dict[str, Any] | None = None   # campos después de la corrección (None si eliminación)
    llm_justification: str | None = None  # solo para imputaciones
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CurationState(BaseModel):
    """Estado persistente de la curación para warm start."""
    completed: bool = False
    phase: str = "pending"          # pending | cleaning | imputing | done
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metrics: dict[str, int] = Field(default_factory=dict)
    # metrics: {"movies_deduplicated": N, "years_normalized": N, "genres_fixed": N, ...}
```

### 3. Estructura de archivos de `flix_common` resultante

```
libs/flix_common/src/flix_common/
├── __init__.py          (actualizado: re-exporta constantes y modelos nuevos)
├── health.py            (sin cambios)
├── logger.py            (sin cambios)
├── messaging.py         (ampliado con constantes nuevas)
├── secrets.py           (sin cambios)
├── rpc.py               (nuevo: RpcRequest, RpcResponse, RpcError, timeouts)
└── contracts/
    ├── __init__.py
    ├── audit.py         (AuditEntry, CurationState)
    ├── data_reader.py   (constantes OP_*, MovieFilter, PaginationParams)
    ├── data_writer.py   (constantes OP_*)
    ├── interaction.py   (UserInteraction)
    ├── lifecycle.py     (eventos del ciclo de vida)
    └── llm.py           (ReviewForImputation, LlmImputationRequest/Response, ImputedRating)
```

### 4. Cambios en `infra/rabbitmq/definitions.json`

Se agregan las colas nuevas y los bindings de eventos del ciclo de vida. Todas las colas son durables, sin auto-delete.

**Colas nuevas a declarar:**

| Cola | Durable | Argumentos especiales |
|---|---|---|
| `data.read.requests` | ✓ | — |
| `data.read.responses` | ✓ | — |
| `data.write.requests` | ✓ | — |
| `data.write.responses` | ✓ | — |
| `llm.requests` | ✓ | — |
| `llm.responses` | ✓ | — |
| `interactions` | ✓ | — |
| `interactions.dlq` | ✓ | — |
| `lifecycle.catalog` | ✓ | — |
| `lifecycle.recommender` | ✓ | — |

**Bindings nuevos sobre `system.events`:**

| Destino | Routing key | Tipo |
|---|---|---|
| `lifecycle.catalog` | `lifecycle.#` | topic (wildcard) |
| `lifecycle.recommender` | `lifecycle.cleaning.done` | topic |
| `lifecycle.recommender` | `lifecycle.data.ready` | topic |
| `lifecycle.recommender` | `lifecycle.review.persisted` | topic |

> [!NOTE]
> Las colas RPC (`data.read.*`, `data.write.*`, `llm.*`) y `interactions` **no** van bindeadas al exchange `system.events`: se publican directamente a la cola por default exchange (`""`, routing key = nombre de la cola).

### 5. Cambios en `infra/rabbitmq/init-broker.sh`

La regex de permisos deja de ser una sola cadena universal y pasa a ser **por usuario**, para respetar el mínimo privilegio.

| Usuario del broker | `configure` | `write` | `read` |
|---|---|---|---|
| `data_reader` | `^$` | `^(data\.read\.responses)$` | `^(data\.read\.requests)$` |
| `data_writer` | `^$` | `^(data\.write\.responses\|system\.events\|interactions\.dlq)$` | `^(data\.write\.requests\|interactions)$` |
| `cleaning_agent` | `^$` | `^(system\.events\|llm\.requests)$` | `^(llm\.responses\|data\.read\.responses\|data\.write\.responses)$` |
| `llm_service` | `^$` | `^(llm\.responses)$` | `^(llm\.requests)$` |
| `catalog_service` | `^$` | `^(data\.read\.requests)$` | `^(data\.read\.responses\|lifecycle\.catalog)$` |
| `recommender_service` | `^$` | `^(data\.read\.requests)$` | `^(data\.read\.responses\|lifecycle\.recommender)$` |
| `user_service` | `^$` | `^(interactions\|data\.read\.requests)$` | `^(data\.read\.responses)$` |

> [!WARNING]
> `configure` queda en `^$` para todos los usuarios de servicio: **ninguno puede declarar colas ni exchanges**. Toda la topología la declara `definitions.json` vía el admin.

### 6. Cambios en tests

#### Nuevos archivos de test en `libs/flix_common/tests/`

- `test_rpc.py`: creación de `RpcRequest` y `RpcResponse`, serialización JSON, validación de `correlation_id`.
- `test_contracts_lifecycle.py`: creación y round-trip de cada evento del ciclo de vida.
- `test_contracts_interaction.py`: validación de `UserInteraction` (rating fuera de rango rechazado, campos requeridos).
- `test_contracts_llm.py`: creación y round-trip de `LlmImputationRequest` y `LlmImputationResponse`, validación de `ImputedRating.rating` entre 1 y 5.
- `test_contracts_audit.py`: creación de `AuditEntry` y `CurationState`, round-trip JSON.
- `test_messaging_constants.py`: actualización del test existente para cubrir las constantes nuevas.

## Commits

### C1. `feat(common): modelo rpc y timeouts` [X]

**Archivos:**
- `libs/flix_common/src/flix_common/rpc.py` (nuevo)
- `libs/flix_common/tests/test_rpc.py` (nuevo)
- `libs/flix_common/src/flix_common/__init__.py` (actualizado: re-exporta `RpcRequest`, `RpcResponse`, `RpcError`, constantes de timeout)

**Decisiones elegidas:** DA-01 (wrapper `RpcResponse` con `success`, `data`, `error` y timeouts de 10 s / 30 s).

**Comprobación:**
- `pytest libs/flix_common` en verde.
- `ruff check libs/flix_common` limpio.
- `docker compose up --build` sigue arrancando (no se tocó ningún servicio).

---

### C2. `feat(common): constantes de colas, exchanges y rutas de e0` [X]

**Archivos:**
- `libs/flix_common/src/flix_common/messaging.py` (ampliado con todas las constantes nuevas de la tabla de la sección 1)
- `libs/flix_common/tests/test_messaging.py` (ampliado: cada constante nueva tiene un assert de valor)

**Decisiones elegidas:** DA-02 (sin versionado de contratos), DA-03 (DLQ de interacciones se declara aquí).

**Comprobación:**
- `pytest libs/flix_common` en verde.
- `ruff check libs/flix_common` limpio.
- Cada constante coincide exactamente con el nombre de cola o routing key que se declarará en `definitions.json`.

---

### C3. `feat(common): contratos de la capa de datos` [X]

**Archivos:**
- `libs/flix_common/src/flix_common/contracts/__init__.py` (nuevo)
- `libs/flix_common/src/flix_common/contracts/data_reader.py` (nuevo)
- `libs/flix_common/src/flix_common/contracts/data_writer.py` (nuevo)
- `libs/flix_common/tests/test_contracts_data.py` (nuevo: validación de `PaginationParams`, `MovieFilter`, constantes de operación)
- `libs/flix_common/src/flix_common/__init__.py` (actualizado)

**Comprobación:**
- `pytest libs/flix_common` en verde.
- `ruff check libs/flix_common` limpio.
- Las constantes `OP_*` importan correctamente desde `flix_common.contracts.data_reader` y `flix_common.contracts.data_writer`.

---

### C4. `feat(common): contratos de ciclo de vida, interacción y auditoría` [X]

- **Commit:** `9504107` (en `feat/contratos`)
- **Archivos:**
  - `libs/flix_common/src/flix_common/contracts/lifecycle.py` (nuevo)
  - `libs/flix_common/src/flix_common/contracts/interaction.py` (nuevo)
  - `libs/flix_common/src/flix_common/contracts/audit.py` (nuevo)
  - `libs/flix_common/src/flix_common/contracts/data_reader.py` (actualizado)
  - `libs/flix_common/src/flix_common/contracts/data_writer.py` (actualizado)
  - `libs/flix_common/src/flix_common/contracts/__init__.py` (actualizado)
  - `libs/flix_common/src/flix_common/__init__.py` (actualizado)
  - `libs/flix_common/tests/test_contracts_lifecycle.py` (nuevo)
  - `libs/flix_common/tests/test_contracts_interaction.py` (nuevo)
  - `libs/flix_common/tests/test_contracts_audit.py` (nuevo)

**Decisiones elegidas:**
- DA-04: subclases de `BaseMessage` fijando `event_type` por defecto y angostando `payload` a sus modelos específicos (`CleaningProgressPayload`, `CleaningDonePayload`, `DataReadyPayload`, `RecommenderReadyPayload`, `ReviewPersistedPayload`).
- DA-05: alias canónico `EntityType = Literal["movie", "review"]` reutilizado transversalmente en auditoría y operaciones de lectura/escritura de datos.
- DA-06: separación de `InteractionRequest` (cliente/gateway, `idempotency_key` opcional validado como UUID) y `UserInteraction` (cola `interactions`, `idempotency_key` obligatoria validada como UUIDv4).

**Comprobación:**
- `pytest libs/flix_common` en verde (48 tests pasados).
- `ruff check libs/flix_common` limpio.
- `InteractionRequest` y `UserInteractionPayload` rechazan ratings inválidos (< 1 o > 5) y claves de idempotencia no UUID.

---

### C5. `feat(common): contrato de imputación llm` [X]

- **Commit:** `a11f911` (en `feat/contratos`)
- **Archivos:**
  - `libs/flix_common/src/flix_common/contracts/llm.py` (nuevo)
  - `libs/flix_common/src/flix_common/rpc.py` (actualizado)
  - `libs/flix_common/src/flix_common/contracts/__init__.py` (actualizado)
  - `libs/flix_common/src/flix_common/__init__.py` (actualizado)
  - `libs/flix_common/tests/test_contracts_llm.py` (nuevo)
  - `libs/flix_common/tests/test_rpc.py` (actualizado)

**Decisiones elegidas:**
- Homogeneidad de contratos: subclases de `BaseMessage` (`LlmImputationRequest` y `LlmImputationResponse`) con payloads fuertemente tipados (`LlmImputationRequestPayload` y `LlmImputationResponsePayload`).
- DA-07: `ReviewForImputation` con campos indispensables (`review_id`, `review_text` acotado a 4000 caracteres y `movie_title` opcional); constantes `IMPUTATION_MAX_BATCH_SIZE = 50`, `IMPUTATION_MAX_TEXT_LENGTH = 4000` e `IMPUTATION_MAX_JUSTIFICATION_LENGTH = 1000`; validación de tamaño de lote no vacío y sin IDs duplicados.
- DA-08: soporte de lotes parciales mediante `results: list[ImputedRating]` y `failed: list[ImputationFailure]` con `ImputationFailureReason` (`PROVIDER_ERROR`, `RATE_LIMITED`, `UNPARSEABLE`, `AMBIGUOUS`); validación de no solapamiento ni duplicación entre listas; fallos globales del lote canalizados mediante `RpcResponse` con `RpcError(code=UNAVAILABLE, retryable=True)`.

**Comprobación:**
- `pytest libs/flix_common` en verde (56 tests pasados).
- `ruff check libs/flix_common` limpio.
- Validación de límites de rating (1 a 5), justificación requerida y disyunción estricta de IDs en respuestas parciales.

---

### C6. `feat(infra): topología completa de rabbitmq y permisos por servicio` [X]

- **Commit:** `7f546e5` (en `feat/contratos`)
- **Archivos:**
  - `infra/rabbitmq/definitions.json` (actualizado: 10 colas y 4 bindings nuevos)
  - `infra/rabbitmq/init-broker.sh` (actualizado: permisos individuales por usuario con `configure="^$"`)

**Decisiones elegidas:**
- Permisos explícitos de `cleaning_agent` para escribir a `data.read.requests` y `data.write.requests` y leer de sus respuestas (cliente RPC de datos).
- Mínimo privilegio con `configure='^$'` invariable para todos los usuarios y `write`/`read` asignados individualmente mediante bloque `case` en `init-broker.sh`.
- Preservación de las 4 colas del esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`) junto a las 10 nuevas (14 colas en total en `definitions.json`).

**Comprobación:**
- `broker-init` ejecutado e inicializado exitosamente en Docker.
- 14 colas y 4 bindings de `lifecycle.*` verificados activas en RabbitMQ.
- `catalog_service` rechazado con 403 `ACCESS_REFUSED` al intentar declarar colas.
- `catalog_service` con publicación autorizada en `data.read.requests` y denegada en `llm.requests`.
- `verify_network.py`: 57 de 57 pruebas exitosas en verde.
- `pytest libs/flix_common`: 56 pasados y `ruff check` limpio.

---

## Simplificación de la Arquitectura de Comunicación (`fix/contratos`)

En la rama `fix/contratos`, se refinó la arquitectura de comunicación para superar las limitaciones y la sobrecarga operativa de implementar RPC sobre RabbitMQ para consultas de datos síncronas.

### 1. Principio rector de la simplificación
- **HTTP interno REST (síncrono/inmediato):** Consultas de lectura y escrituras masivas canalizadas directamente vía FastAPI en el puerto 8000 de `data-reader` y `data-writer` sobre la red `messaging`.
  - Se eliminó la infraestructura de `flix_common/rpc.py`.
  - Rutas canónicas estáticas declaradas antes de rutas con parámetros de path (`/movies/batch` y `/movies/count` antes de `/movies/{movie_id}`) para evitar colisiones en FastAPI.
  - Borrado unificado genérico vía `POST /entities/delete` con `DeleteEntitiesParams(entity_type, ids)`, eliminando DELETE con cuerpo.
  - Eliminación de campos de ID redundantes en los modelos de request body cuyos IDs ya viajan en el path de la URL (`UpdateMovieFieldsParams`, `UpdateReviewFieldsParams`).
  - Provisión de `DataReaderClient` en `flix_common.client` (cero dependencias externas, estándar `urllib`) para centralizar el acceso a datos.
- **RabbitMQ (asíncrono/desacoplado):** Reservado estrictamente para flujos asíncronos:
  - Exchange `system.events` (topic) para eventos de ciclo de vida (`lifecycle.*`).
  - Exchange `interactions` (direct) para ingesta de votos/reseñas hacia `interactions` e `interactions.dlq`.
  - Exchange `llm` (direct) para inferencia/imputación de reseñas entre `cleaning-agent` y `llm-service` (`llm.requests` y `llm.responses`).
  - Colas del esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`).

### 2. Topología final de RabbitMQ
- **3 Exchanges declarados:** `system.events` (topic), `interactions` (direct), `llm` (direct).
- **10 Colas declaradas:** 4 de esqueleto, 2 de interacciones (`interactions`, `interactions.dlq`), 2 de imputación (`llm.requests`, `llm.responses`), y 2 de ciclo de vida (`lifecycle.catalog`, `lifecycle.recommender`).
- **Eliminación de colas RPC de datos:** `data.read.requests`, `data.read.responses`, `data.write.requests`, `data.write.responses` eliminadas.

### 3. Matriz de permisos estricta por exchange y cola (`init-broker.sh`)
La directiva `write` evalúa contra el exchange de publicación. Al no conceder permisos sobre el exchange por defecto (`""`), la publicación al exchange por defecto queda rechazada para todos los servicios. `configure="^$"` invariable.
`data_reader` no figura como usuario de RabbitMQ (DA-15).

| Usuario del broker | `configure` | `write` (Exchange) | `read` (Cola) |
|---|---|---|---|
| `data_writer` | `^$` | `^(system\.events\|interactions)$` | `^(interactions)$` |
| `cleaning_agent` | `^$` | `^(system\.events\|llm)$` | `^(llm\.responses)$` |
| `llm_service` | `^$` | `^(llm)$` | `^(llm\.requests)$` |
| `catalog_service` | `^$` | `^$` | `^(lifecycle\.catalog)$` |
| `recommender_service` | `^$` | `^(system\.events)$` | `^(lifecycle\.recommender)$` |
| `user_service` | `^$` | `^(interactions)$` | `^$` |

El detalle de ejecución de los commits de esta refactorización se encuentra en [Plan_Fix_Contratos_HTTP.md](fixs/Plan_Fix_Contratos_HTTP.md).

---

## Resumen de riesgos

| Riesgo | Mitigación |
|---|---|
| Los contratos no cubren un caso que aparezca en E1–E6 | Los contratos se pueden extender en la etapa que lo necesite. Este plan prioriza completitud razonable sobre perfección. |
| Los permisos granulares de `broker-init` son frágiles ante cambios futuros | La tabla de permisos se versiona con este documento y se revisa en cada etapa que agregue un consumidor o productor nuevo. |
| Colisión con las colas del esqueleto (`raw-data`, `cleaned-data`, etc.) | Se conservan; en etapas posteriores se decide si se reutilizan o se deprecan. No hay duplicación de propósito con las nuevas. |

## Criterio de salida de E0

- [X] `pytest libs/flix_common` en verde con todos los tests nuevos.
- [X] `ruff check libs/flix_common` limpio.
- [X] `docker compose up --build` arranca sin errores.
- [X] Las 10 colas nuevas existen en RabbitMQ tras el arranque, sin pasos manuales.
- [X] `broker-init` sigue siendo idempotente.
- [X] Ningún usuario de servicio puede declarar colas.
- [X] Los permisos de cada usuario coinciden con la tabla de la sección 5.
- [X] La suite de red sigue en verde.
- [ ] Merge a `main` con `--no-ff`, y `docker compose up --build` sigue arrancando desde un clon limpio de `main`.
