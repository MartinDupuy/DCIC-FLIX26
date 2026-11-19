# Plan: Simplificación de la Comunicación (fix/contratos)

**Rama:** `fix/contratos` (derivada de `feat/contratos`)  
**Servicios involucrados:** `flix_common`, `infra/rabbitmq`  
**Objetivo:** Reemplazar el patrón RPC sobre colas RabbitMQ para el acceso a datos por llamadas HTTP internas directas hacia `data-reader` y `data-writer`, reservando RabbitMQ exclusivamente para eventos (`system.events`), ingesta asíncrona (`interactions`, `interactions.dlq`), colas del esqueleto y el canal de imputación (`llm.requests`, `llm.responses`).

---

## 1. Fundamentos y Principios de la Arquitectura Simplificada

1. **Delimitación estricta de flujos (HTTP vs RabbitMQ):**
   - **HTTP interno (síncrono/inmediato):**
     * Consultas de catálogo y lecturas generales de datos (`catalog-service`, `recommender-service`, `user-service` hacia `data-reader`).
     * Lecturas masivas y escrituras masivas durante la fase de curación y limpieza (`cleaning-agent` hacia `data-reader` y `data-writer`).
     * Consultas de auditoría e inspección (`/audit/summary`, `/audit/details`, `/curation-state`).
   - **RabbitMQ (asíncrono/desacoplado):**
     * Ingesta asíncrona de interacciones de usuario: `user-service` publica en la cola `interactions`, `data-writer` consume y redirige a `interactions.dlq` si falla el procesamiento.
     * Eventos de ciclo de vida (`system.events` exchange topic): `cleaning-agent` publica `lifecycle.cleaning.*` y `lifecycle.data.ready`; `recommender-service` publica `lifecycle.recommender.ready`; `data-writer` publica `lifecycle.review.persisted`.
     * Canal asíncrono de inferencia/imputación de reseñas: `cleaning-agent` publica en `llm.requests` y consume de `llm.responses` provistas por `llm-service`.
     * Colas del esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`).

2. **Acceso a datos y riesgo de mínimo privilegio:**
   - `data-reader` (puerto 8000, FastAPI): único componente autorizado para consultar MongoDB.
   - `data-writer` (puerto 8000, FastAPI): único componente autorizado para escribir/actualizar MongoDB.
   - Ambos servicios se encuentran en la red Docker `messaging`.
   - **Aceptación de riesgo de red:** Dado que Docker no provee control de acceso HTTP nativo dentro de una misma red interna (`messaging`), cualquier servicio en dicha red tiene alcance de red hacia `data-writer`. Se acepta este riesgo en pos de la simplicidad operativa frente al RPC, mitigado por:
     * La delimitación explícita de endpoints mínimos en `data-writer`.
     * La ausencia de endpoints de riesgo no consolidados (se posterga promoción de colecciones staging hasta consensuar su diseño).
     * El borrado unificado únicamente vía `POST /entities/delete` por `EntityType` e IDs explícitos.
     * Los servicios de consumo regular (`catalog`, `recommender`, `user`) solo consumen `data-reader` y no llaman a `data-writer`.

3. **Eliminación del overhead innecesario:**
   - Desaparición de las colas `data.read.requests`, `data.read.responses`, `data.write.requests` y `data.write.responses`.
   - Eliminación del sobre `RpcRequest` (con `correlation_id` y `reply_to`) para datos, aprovechando semántica REST, códigos de estado HTTP nativos y modelos Pydantic como esquemas de validación de FastAPI.
   - Provisión de un cliente tipado compartido `DataReaderClient` en `flix_common` para centralizar y homogeneizar las llamadas HTTP al lector sin duplicar lógica en cada servicio.

---

## 2. Decisiones Técnicas del Plan

### D-HTTP-01: Rutas canónicas HTTP en contratos de datos y eliminación de redundancias
- **Propuesta:** Reemplazar las constantes `OP_*` de nombres de operación RPC por rutas canónicas HTTP (`ROUTE_*`) en `contracts/data_reader.py` y `contracts/data_writer.py`, con las siguientes correcciones:
  * **Ordenamiento estricto:** Rutas fijas como `/movies/batch` y `/movies/count` se declaran y configuran antes de rutas parametrizadas como `/movies/{movie_id}` para evitar colisiones de path en FastAPI.
  * **Borrado genérico unificado:** Se elimina el uso de DELETE con cuerpo y se reemplaza por `POST /entities/delete` con `DeleteEntitiesParams` (`entity_type` e `ids`), descartando borrados específicos por colección.
  * **Descarte de promoción de staging:** Se excluye `/collections/promote` hasta que la decisión de staging esté cerrada en etapas posteriores.
  * **Eliminación de IDs duplicados en modelos:** Los modelos cuyos IDs ya viajan en el path de la URL eliminan dicho campo (se eliminan `MovieByIdParams`, `UserByIdParams` y las redundancias de `ReviewsByMovieParams` / `ReviewsByUserParams`; `UpdateMovieFieldsParams` y `UpdateReviewFieldsParams` contienen únicamente `fields: dict[str, Any]`).
  * **Cliente tipado compartido:** Se incorpora `DataReaderClient` en `flix_common` para encapsular las llamadas HTTP hacia `data-reader` y evitar código duplicado entre los microservicios.
- **Efecto:** Rutas REST limpias, sin colisiones de ruteo, sin duplicación de identificadores entre path y body, y cliente centralizado reusable.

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

### C2: `refactor(common): transformar contratos de datos a rutas http internas` [X]

- **Commit:** `9a54501` (en `fix/contratos`)
- **Archivos modificados/creados:**
  - `libs/flix_common/src/flix_common/contracts/data_reader.py`: transformar `OP_*` en rutas canónicas `ROUTE_*` de endpoints HTTP REST con ordenamiento estricto (`/movies/batch` y `/movies/count` antes de `/movies/{movie_id}`). Eliminados modelos redundantes `MovieByIdParams`, `UserByIdParams`, `ReviewsByMovieParams`, `ReviewsByUserParams`.
  - `libs/flix_common/src/flix_common/contracts/data_writer.py`: transformar `OP_*` en rutas canónicas `ROUTE_*`, unificado borrado en `ROUTE_DELETE_ENTITIES = "/entities/delete"`, descartada promoción de colecciones, y actualizados `UpdateMovieFieldsParams` y `UpdateReviewFieldsParams` para contener únicamente `fields: dict[str, Any]`.
  - `libs/flix_common/src/flix_common/client.py`: creado `DataReaderClient` tipado con biblioteca estándar (`urllib`).
  - `libs/flix_common/src/flix_common/contracts/__init__.py`: re-exports actualizados.
  - `libs/flix_common/src/flix_common/__init__.py`: re-exports actualizados e incluido `DataReaderClient`.
  - `libs/flix_common/tests/test_contracts_data.py`: tests actualizados verificando rutas, ausencia de duplicación de ID, borrado genérico y cliente tipado.
- **Criterios de Aceptación superados:**
  1. `python -m pytest libs/flix_common` pasa al 100% (54 pasados en 0.23s).
  2. `python -m ruff check libs/flix_common` completamente limpio.
  3. Las rutas estáticas preceden a las rutas con path parameter.
  4. Los modelos de actualización y borrado no duplican parámetros del path.

---

### C3: `refactor(infra): eliminar colas rpc, declarar exchanges directos y remover data_reader del broker` [X]

- **Commit:** `397bb89` (en `fix/contratos`)
- **Archivos modificados:**
  - `infra/rabbitmq/definitions.json`: declarados 3 exchanges (`system.events`, `interactions`, `llm`), eliminadas las 4 colas RPC (quedan 10 colas) y agregados los bindings correspondientes.
  - `infra/rabbitmq/init-broker.sh`: permisos evaluados contra exchanges de destino en `write` y colas en `read`, eliminación de `data_reader` de `SERVICE_USERS`, configure="^$" para todos.
  - `infra/secrets-init/init-secrets.sh`: eliminación de `data_reader_password`.
  - `services/data-reader/main.py`: remoción de `check_rabbitmq()` y librerías de RabbitMQ en healthcheck.
  - `libs/flix_common/src/flix_common/messaging.py`: constantes de exchanges `EXCHANGE_INTERACTIONS` y `EXCHANGE_LLM`.
  - `libs/flix_common/src/flix_common/__init__.py`: re-exports de constantes de exchanges.
  - `libs/flix_common/tests/test_messaging.py`: assertions para constantes de exchanges.
- **Criterios de Aceptación superados:**
  1. Validación JSON de `definitions.json` exitosa (3 exchanges, 10 colas, 12 bindings).
  2. `python -m pytest libs/flix_common` pasa al 100% (54 pasados en 0.23s).
  3. `python -m ruff check libs/flix_common` y `services/data-reader` completamente limpios.
  4. `data_reader` no figura en broker ni en secrets.
  5. Aislamiento de permisos anclado con `^...$` sin acceso a default exchange `""`.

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
