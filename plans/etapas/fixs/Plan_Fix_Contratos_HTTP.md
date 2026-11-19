# Plan: Simplificación de la Comunicación (fix/contratos)

**Rama:** `fix/contratos` (derivada de `feat/contratos`)  
**Servicios involucrados:** `flix_common`, `infra/rabbitmq`  
**Objetivo:** Reemplazar el patrón RPC sobre colas RabbitMQ para el acceso a datos por llamadas HTTP internas directas hacia `data-reader` y `data-writer`, reservando RabbitMQ exclusivamente para eventos (`system.events`), ingesta asíncrona (`interactions`, `interactions.dlq`), colas del esqueleto y el canal de imputación (`llm.requests`, `llm.responses`).

---

## 1. Fundamentos y Principios de la Arquitectura Simplificada

1. **HTTP interno para operaciones síncronas/inmediatas:**
   - `data-reader` (puerto 8000, FastAPI): único componente autorizado para consultar MongoDB.
   - `data-writer` (puerto 8000, FastAPI): único componente autorizado para escribir/actualizar MongoDB y promover colecciones.
   - Ambos servicios son accesibles mediante HTTP en la red Docker `messaging`, compartida con `catalog-service`, `recommender-service`, `user-service` y `cleaning-agent`.
2. **RabbitMQ para eventos, notificaciones y trabajo asíncrono:**
   - Exchange de tópicos `system.events`: eventos de ciclo de vida (`lifecycle.cleaning.*`, `lifecycle.data.ready`, `lifecycle.recommender.ready`, `lifecycle.review.persisted`).
   - Ingesta de interacciones: cola `interactions` y su respectiva `interactions.dlq`.
   - Canal asíncrono de imputación LLM: `llm.requests` y `llm.responses`.
   - Colas del esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`).
3. **Eliminación del overhead innecesario:**
   - Desaparición de las colas `data.read.requests`, `data.read.responses`, `data.write.requests` y `data.write.responses`.
   - Eliminación del sobre `RpcRequest` (con `correlation_id` y `reply_to`) para datos, aprovechando semántica REST, códigos de estado HTTP nativos y modelos Pydantic como esquemas de validación de FastAPI.

---

## 2. Decisiones Técnicas del Plan

### D-HTTP-01: Rutas canónicas HTTP en contratos de datos
- **Propuesta:** Reemplazar las constantes `OP_*` de nombres de operación RPC por rutas canónicas HTTP (`ROUTE_*`) en `contracts/data_reader.py` y `contracts/data_writer.py`.
- **Efecto:** Mantiene los mismos modelos Pydantic (`MovieFilter`, `PaginationParams`, `DeleteMoviesParams`, etc.) como schemas de entrada y salida para FastAPI, garantizando que el contrato esté fuertemente tipado.

### D-HTTP-02: Destino de la infraestructura RPC (`flix_common/rpc.py`)
- **Propuesta:** Al no existir RPC general en el sistema, eliminar `flix_common/rpc.py` y `test_rpc.py`. En su lugar, el soporte de error global del lote LLM (DA-08) se incorpora de forma nativa en `contracts/llm.py` (`LlmBatchErrorResponse` o modelo equivalente). Los errores de la capa de datos pasan a modelarse con códigos de estado HTTP y respuestas JSON estándar de FastAPI.
- **Alternativa:** Mantener `rpc.py` solo para el LLM. Descartada por inconsistencia conceptual (un módulo `rpc` para un único canal asíncrono que ya usa `BaseMessage`).

### D-HTTP-03: Topología de colas en RabbitMQ (`definitions.json`)
- **Propuesta:** Reducir de 14 colas a exactamente 10 colas en `definitions.json`:
  - 4 colas esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`).
  - 2 colas LLM (`llm.requests`, `llm.responses`).
  - 2 colas de interacciones (`interactions`, `interactions.dlq`).
  - 2 colas de ciclo de vida (`lifecycle.catalog`, `lifecycle.recommender`).

### D-HTTP-04: Permisos mínimos de usuario en `init-broker.sh`
- **Propuesta:**
  - `data_reader`: no requiere interactuar con el broker (`write: "^$"`, `read: "^$"`).
  - `data_writer`: `write: "^(system\.events|interactions\.dlq)$"`, `read: "^(interactions)$"`.
  - `cleaning_agent`: `write: "^(system\.events|llm\.requests)$"`, `read: "^(llm\.responses)$"`.
  - `llm_service`: `write: "^(llm\.responses)$"`, `read: "^(llm\.requests)$"`.
  - `catalog_service`: `write: "^$"`, `read: "^(lifecycle\.catalog)$"`.
  - `recommender_service`: `write: "^(system\.events)$"`, `read: "^(lifecycle\.recommender)$"`.
  - `user_service`: `write: "^(interactions)$"`, `read: "^$"`.
  - `configure="^$"` invariable para todos.

---

## 3. Desglose de Commits y Criterios de Aceptación (Tests)

### C1: `refactor(common): eliminar colas rpc e integrar errores llm en contratos` [X]

- **Commit:** `ce5ee9d` (en `fix/contratos`)
- **Archivos modificados/eliminados:**
  - `libs/flix_common/src/flix_common/messaging.py`: eliminar `QUEUE_DATA_READ_REQUESTS`, `QUEUE_DATA_READ_RESPONSES`, `QUEUE_DATA_WRITE_REQUESTS`, `QUEUE_DATA_WRITE_RESPONSES`.
  - `libs/flix_common/src/flix_common/contracts/llm.py`: incorporar modelo de error global del lote (`LlmBatchErrorResponse` / `LlmBatchError`) para independizar el canal LLM de `rpc.py`.
  - `libs/flix_common/src/flix_common/rpc.py`: eliminado.
  - `libs/flix_common/src/flix_common/__init__.py`: remover exports de RPC y de colas RPC eliminadas.
  - `libs/flix_common/tests/test_messaging.py`: eliminar asserts sobre las 4 colas RPC.
  - `libs/flix_common/tests/test_rpc.py`: eliminado.
  - `libs/flix_common/tests/test_contracts_llm.py`: actualizar assertions de fallo global de lote sin depender de `rpc.py`.
- **Criterios de Aceptación superados:**
  1. `python -m pytest libs/flix_common` pasa al 100% (47 pasados en 0.31s).
  2. `python -m ruff check libs/flix_common` completamente limpio.
  3. Cero referencias residuales a `flix_common.rpc` o colas RPC de datos.

---

### C2: `refactor(common): transformar contratos de datos a rutas http internas`

- **Archivos a modificar:**
  - `libs/flix_common/src/flix_common/contracts/data_reader.py`: transformar `OP_*` en rutas canónicas `ROUTE_*` de endpoints HTTP REST (`/movies`, `/movies/{movie_id}`, `/reviews`, `/users`, `/stats`, `/audit/summary`, etc.). Mantener todos los esquemas Pydantic (`PaginationParams`, `MovieFilter`, `ReviewsByMovieParams`, etc.).
  - `libs/flix_common/src/flix_common/contracts/data_writer.py`: transformar `OP_*` en rutas canónicas `ROUTE_*` (`/movies`, `/reviews`, `/entities`, `/bulk-upsert`, `/collections/promote`, etc.). Mantener todos los esquemas Pydantic (`DeleteMoviesParams`, `UpdateMovieFieldsParams`, etc.).
  - `libs/flix_common/src/flix_common/contracts/__init__.py`: actualizar re-exports.
  - `libs/flix_common/src/flix_common/__init__.py`: actualizar re-exports.
  - `libs/flix_common/tests/test_contracts_data.py`: actualizar tests verificando las constantes de rutas y la validación de los modelos Pydantic correspondientes.
- **Criterios de Aceptación (Tests obligatorios):**
  1. `pytest libs/flix_common` pasa al 100% (verde, 0 fallos).
  2. `ruff check libs/flix_common` completamente limpio.
  3. Cada operación de lectura y escritura tiene una ruta canónica definida como constante y modelos Pydantic asociados para query/body/response.

---

### C3: `refactor(infra): eliminar colas rpc de topologia rabbitmq y permisos`

- **Archivos a modificar:**
  - `infra/rabbitmq/definitions.json`: remover las 4 colas RPC (`data.read.requests`, `data.read.responses`, `data.write.requests`, `data.write.responses`).
  - `infra/rabbitmq/init-broker.sh`: actualizar expresiones regulares `write` y `read` de todos los usuarios según D-HTTP-04.
- **Criterios de Aceptación (Tests obligatorios):**
  1. Validación de sintaxis JSON de `definitions.json` (ej. `jq . infra/rabbitmq/definitions.json > /dev/null`).
  2. Ejecución exitosa de `docker compose up --build broker-init`.
  3. Comprobación en broker RabbitMQ de que existen exactamente 10 colas:
     - 4 colas esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`).
     - 2 colas LLM (`llm.requests`, `llm.responses`).
     - 2 colas interacciones (`interactions`, `interactions.dlq`).
     - 2 colas ciclo de vida (`lifecycle.catalog`, `lifecycle.recommender`).
  4. Comprobación de permisos:
     - `catalog_service`: puede leer de `lifecycle.catalog`, pero no puede publicar en colas de datos ni declarar colas.
     - `data_reader`: `configure='^$'`, `write='^$'`, `read='^$'`.
     - `cleaning_agent`: solo escribe a `system.events` y `llm.requests`, y lee de `llm.responses`.
  5. Ejecución completa de la suite de red: `python scripts/verify_network.py` con 57/57 pruebas en verde.
  6. `docker compose up --build` arranca sin errores de configuración.

---

### C4: `docs(plan): documentar arquitectura de comunicacion simplificada en plan e0`

- **Archivos a modificar:**
  - `plans/etapas/Plan_E0_Contratos.md`: actualizar el plan general de contratos documentando la decisión de simplificación HTTP interno + RabbitMQ asíncrono, el inventario final de colas (10) y el inventario de rutas HTTP internas de datos.
  - `plans/Plan_de_desarrollo_de_microservicios_DCIC-Flix26.md`: actualizar referencias si aplica.
- **Criterios de Aceptación (Tests obligatorios):**
  1. Revisión de coherencia documental: el plan refleja con precisión el estado del código y la infraestructura.
  2. `git status` limpio y listo para el proceso de integración.

---

## 4. Matriz de Trazabilidad y Verificación

| Commit | Objetivo | Tests Principales | Dependencias Previas |
|---|---|---|---|
| **C1** | Eliminar colas RPC y desacoplar LLM de `rpc.py` | `pytest libs/flix_common`, `ruff check` | Base `fix/contratos` |
| **C2** | Rutas HTTP canónicas en contratos de datos | `test_contracts_data.py`, `pytest libs/flix_common`, `ruff check` | C1 |
| **C3** | Limpieza de RabbitMQ (10 colas y permisos) | `init-broker.sh`, inspección API RabbitMQ, `verify_network.py` (57/57) | C2 |
| **C4** | Documentación y cierre en planes | Verificación de enlaces, consistencia de planes y diff | C3 |
