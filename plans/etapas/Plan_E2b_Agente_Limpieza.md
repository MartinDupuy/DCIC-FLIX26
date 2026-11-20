# Plan E2b: Agente de Limpieza y Curación (Cleaning Agent)

**Rama:** `feat/cleaning-agent`  
**Servicios involucrados:** `services/cleaning-agent`, `libs/flix_common`, `docker-compose.yml`, `scripts/`  
**Objetivo:** Implementar `cleaning-agent` como microservicio asíncrono sobre `FastAPI` y `aio-pika`, aislado en la red `messaging`, que sanea integralmente el dataset mediante operaciones masivas sobre `data-reader` y `data-writer`, orquesta la imputación semántica por lotes vía `llm-service` (con fallback léxico local de contingencia), registra cada anomalía en la colección de auditoría y señaliza el progreso y la finalización mediante eventos en RabbitMQ, asegurando cold start y warm start instantáneo.

**Dependencias:** Etapa E0 (Contratos y topología), Etapa E1 (Capa de datos y clientes HTTP tipados), Etapa E2a (Canal de inferencia `llm-service`).

---

## 1. Decisiones Técnicas y Arquitectónicas Consolidadas

### E2b-D01: Mutaciones masivas in-place con orden seguro de auditoría
- En el fix de contratos de E0 y la implementación de E1, se descartaron las colecciones físicas de staging (`movies_staging`, `reviews_staging`) y el endpoint `promote` para evitar duplicar el almacenamiento del dataset en MongoDB y mantener la API de datos acotada.
- En su lugar, E1 estableció **mutaciones masivas in-place** sobre `movies` y `reviews` (`bulk_update_movies`, `bulk_update_reviews`, `repoint_reviews`, `delete_entities`).
- Para garantizar la consistencia sin exponer datos intermedios rotos:
  1. `data-reader` implementa proyecciones tolerantes a datos crudos (`MovieSummary` tolera enteros, strings y nulos durante la curación).
  2. El gating de interacciones de `data-writer` retiene nuevos votos hasta que `curation_state.completed == True`.
  3. **Orden estricto de escritura (E1-D03):** El agente registra primero el lote en `audit_log` (con estado `before`) y recién después aplica la mutación física en las colecciones.

### E2b-D02: Contratos, rutas REST y constantes compartidas
- **Constantes de Mensajería:** Se utilizan estrictamente las constantes exportadas por `flix_common.messaging`:
  - `EXCHANGE_SYSTEM_EVENTS` (`"system.events"`), `EXCHANGE_LLM` (`"llm"`)
  - `RK_CLEANING_PROGRESS` (`"lifecycle.cleaning.progress"`), `RK_CLEANING_DONE` (`"lifecycle.cleaning.done"`), `RK_DATA_READY` (`"lifecycle.data.ready"`)
  - `QUEUE_LLM_REQUESTS` (`"llm.requests"`), `QUEUE_LLM_RESPONSES` (`"llm.responses"`)
- **Comunicación con la Capa de Datos:** 100% mediada por `DataReaderClient` y `DataWriterClient` mediante HTTP REST en la red interna `messaging` (`http://data-reader:8000` y `http://data-writer:8000`), autenticada con `cleaning_agent_token` desde `/run/secrets`.
- **Auditoría:** Los modelos `AuditEntry`, `AnomalyType` y `EntityType` se consumen directamente desde `flix_common.contracts.audit`.
- **Alcance de Endpoints del Agente:** El agente no expone `/status` (el estado público del sistema lo centraliza `catalog-service` en E3b a partir de los eventos de ciclo de vida). Solo expone `/health` para supervisión y Docker healthcheck.

### E2b-D03: Ratificación de Decisión 3 (Fallback Léxico de Imputación)
- Si `llm-service` reporta error de proveedor (`PROVIDER_ERROR`), cuota (`RATE_LIMITED`), falta de API key (`MISSING_API_KEY`) o timeout de red, `cleaning-agent` ejecuta automáticamente su **clasificador léxico local de contingencia**.
- El clasificador asigna rating entero 1..5 con justificación explicativa y audita la corrección con `method: "fallback"`.
- **Garantía:** El 100% de las reseñas válidas quedan con rating asignado y el pipeline en cold start concluye sin bloquearse.

### E2b-D04: Especificación del Clasificador Léxico con Negaciones
- **Léxicos:** Vocabularios balanceados en español e inglés con polaridad positiva (+1) y negativa (-1).
- **Manejo de Negaciones:** Ventana de 3 palabras previas buscando partículas de negación (`no`, `nunca`, `jamás`, `sin`, `tampoco`, `not`, `never`), que invierten el signo de la polaridad detectada.
- **Mapeo a Calificación 1..5:**
  - Puntuación neta $\ge +2$ &rarr; Rating `5`
  - Puntuación neta $+1$ &rarr; Rating `4`
  - Puntuación neta $0$ (neutral / contradictorio) &rarr; Rating `3`
  - Puntuación neta $-1$ &rarr; Rating `2`
  - Puntuación neta $\le -2$ &rarr; Rating `1`

### E2b-D05: Orden Óptimo de Fases y Ahorro de Inferencia
Para minimizar llamadas al LLM y asegurar que las fechas estén normalizadas antes de resolver colisiones, el pipeline sigue un orden secuencial estricto:
1. **Fase 1 (Normalización de Películas y Reseñas):** Años, duraciones, géneros, títulos, ratings IMDb y fechas a `ISODate`.
2. **Fase 2 (Deduplicación de Películas):** Agrupación por `(título_normalizado, año)`, elección de canónica y generación del mapa `canonical_id_map`. Reapuntado masivo de reseñas con `repoint_reviews`.
3. **Fase 3 (Depuración de Reseñas Huérfanas):** Detección de reseñas con `movie_id` inexistente en el catálogo saneado y eliminación física.
4. **Fase 4 (Depuración de Reseñas Basura):** Purga de comentarios vacíos, `"none"`, `"..."`, `"test"`.
5. **Fase 5 (Resolución de Colisiones de Votos):** Agrupación por `(user_id, movie_id)`, preservación del voto con fecha más reciente y purga de duplicados.
6. **Fase 6 (Imputación Semántica):** Solo se envían al LLM aquellas reseñas sobrevivientes que mantengan `rating: null`. Con fallback léxico automático para fallos.
7. **Fase 7 (Cierre y Notificación):** Persistencia de métricas finales en `curation_state` (`completed: true`) y emisión del evento `RK_CLEANING_DONE`.

### E2b-D06: Idempotencia, Puntos de Reanudación y Warm Start
- **Warm Start (§4.B):** Al iniciar, el agente consulta `data_reader.get_curation_state()`. Si `completed == True`, emite inmediatamente `RK_CLEANING_DONE` y pasa a estado inactivo (respondiendo 200 en `/health`). No re-ejecuta la limpieza.
- **Reanudación tras caída:**
  - El índice único en `audit_log` sobre `(entity_type, entity_id, anomaly_type)` garantiza que las escrituras de auditoría sean idempotentes (upsert).
  - Las reseñas ya imputadas poseen `rating` no nulo (1..5), por lo que ante un reinicio no se re-envían al LLM.
  - La deduplicación y purgas verifican existencia previa antes de actuar.

---

## 2. Desglose de Commits Atómicos (Ciclo Estricto)

### Commit 1: [x] `feat(cleaning): reglas puras de normalizacion de peliculas y reseñas con contratos comunes`
- **Estado:** Completado y verificado (11 tests unitarios en verde, normalización de títulos, años, duraciones, géneros, IMDb, fechas ISODate, detección de basura y builder de AuditEntry tipado).
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Funciones puras de saneamiento para películas y reseñas utilizando directamente `AuditEntry` y `AnomalyType` de `flix_common`.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/rules/movies.py`: Normalizadores de año (`"1994"`, `"2015è"`), duración (`"120 min"`, negativos), géneros a `list[str]`, ratings de IMDb (`float` y `votes`) y limpieza de títulos.
  - `services/cleaning-agent/rules/reviews.py`: Normalizador de fechas a `datetime` ISO y detector de comentarios basura (`"..."`, `"none"`, `"test"`, `"null"`).
  - `services/cleaning-agent/rules/audit_builder.py`: Generador de `AuditEntry` tipados a partir del diagnóstico comparativo antes/después.
  - `services/cleaning-agent/tests/test_rules.py`: Suite de tests unitarios verificando casos normales, bordes y datos corruptos.
- **Comprobación:** Tests unitarios de reglas en verde al 100%, ruff limpio.

### Commit 2: [x] `feat(cleaning): deduplicacion de peliculas, depuracion de huerfanas y colisiones de votos`
- **Estado:** Completado y verificado (4 tests unitarios en verde, deduplicación canónica por título normalizado y año con generación de mapa de reapuntado, filtrado de reseñas huérfanas y resolución determinística de colisiones de votos por fecha más reciente).
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Lógica de integridad referencial: deduplicación canónica de películas con reasignación de IDs, eliminación de reseñas huérfanas y resolución de votos colisionados por `(user_id, movie_id)`.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/rules/deduplication.py`: Agrupación por título normalizado + año, selección de canónica y generación del mapa `canonical_id_map`.
  - `services/cleaning-agent/rules/integrity.py`: Filtrado de reseñas huérfanas (`movie_id` ajeno al catálogo) y deduplicación de reseñas por `(user_id, movie_id)` según fecha más reciente.
  - `services/cleaning-agent/tests/test_deduplication_integrity.py`: Tests unitarios verificando conservación referencial, reasignaciones y eliminación de colisiones.
- **Comprobación:** Tests en verde, ruff limpio.

### Commit 3: [x] `feat(cleaning): clasificador lexico con negaciones y orquestador asincronico llm con fallback`
- **Estado:** Completado y verificado (9 tests unitarios en verde, clasificación léxica con inversión por negación en ventana de 3 tokens, orquestación asíncrona aio-pika con correlation_id y timeout, y fallback local determinista garantizado 1..5 con method="fallback").
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Clasificador léxico de sentimiento local con inversión por negación y cliente orquestador con `aio-pika` que envía lotes al LLM con fallback automático hacia el clasificador léxico.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/rules/lexical_fallback.py`: Clasificador léxico local con diccionarios balanceados, ventana de negación (3 palabras) y mapeo determinista 1..5.
  - `services/cleaning-agent/llm_orchestrator.py`: Clase `LlmImputationOrchestrator` con `aio-pika` que publica en `QUEUE_LLM_REQUESTS`, espera en `QUEUE_LLM_RESPONSES` con timeout y aplica fallback léxico transparente ante contingencias.
  - `services/cleaning-agent/tests/test_llm_orchestrator.py`: Tests unitarios cubriendo:
    - Negaciones léxicas ("no es buena" &rarr; negativo, "no está mal" &rarr; positivo).
    - Flujo exitoso de LLM.
    - Fallback ante 429 / falta de API key / timeout.
    - Casos límite: 0 reseñas pendientes, lote vacío, respuesta con rating fuera de 1..5.
- **Comprobación:** Tests unitarios en verde, ruff limpio.

### Commit 4: [x] `feat(cleaning): pipeline por fases en orden optimo, reanudacion, auditoria y warm start`
- **Estado:** Completado y verificado (3 tests unitarios en verde, validando bypass inmediato en warm start, ejecución ordenada de las 7 fases con persistencia de auditoría por lotes previa a mutaciones, resolución de huérfanas, colisiones y basura, e imputación semántica final).
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Máquina de estados del pipeline de curación: ejecución secuencial de fases en orden óptimo, mutaciones masivas en `data-writer`, persistencia de auditoría por lotes, emisión de eventos de progreso en RabbitMQ y warm start.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/events.py`: Publicador asíncrono de eventos `RK_CLEANING_PROGRESS` y `RK_CLEANING_DONE` en `EXCHANGE_SYSTEM_EVENTS`.
  - `services/cleaning-agent/pipeline.py`: Orquestador principal que ejecuta las 7 fases, maneja checkpoints de reanudación y calcula métricas macro consolidadas.
  - `services/cleaning-agent/tests/test_pipeline.py`: Tests unitarios orquestando el pipeline con fakes/mocks de `DataReaderClient`, `DataWriterClient` y RabbitMQ.
- **Comprobación:** Tests en verde, ruff limpio.

### Commit 5: `feat(cleaning): integracion en lifespan, supervision en health y validacion end-to-end` [x]
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Integración en FastAPI mediante `lifespan`, endpoint `/health`, alineación de dependencias en `requirements.txt` y Dockerfile, y script de prueba de integración end-to-end en Docker.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/main.py`: Lifespan lanzando el pipeline en background, endpoint `/health` reportando conectividad con data layer, RabbitMQ y fase actual.
  - `services/cleaning-agent/requirements.txt`: Dependencias actualizadas (`fastapi`, `uvicorn`, `aio-pika`, `httpx`).
  - `services/cleaning-agent/Dockerfile`: Copia de todos los módulos del paquete a `/app/`.
  - `scripts/test_cleaning_pipeline.py`: Script de prueba de integración que valida el pipeline completo en Docker:
    1. Cold start: sanea base sucia, reduce anomalías a 0, persiste métricas macro y emite evento `lifecycle.cleaning.done`.
    2. Warm start: segundo arranque detecta `completed=True` y finaliza en segundos sin re-saneamiento.
  - `plans/etapas/Plan_E2b_Agente_Limpieza.md`: Registro de comprobaciones y cierre de etapa.
- **Comprobación:**
  - `docker compose up -d --build cleaning-agent` levanta saludable (`Up (healthy)`). Verificado: contenedor saludable.
  - Script de integración end-to-end completa exitosamente. Verificado: Cold start limpia 19130 películas, 59712 reseñas, audita 68412 anomalías; Warm start completa en < 1s.
  - 100% de tests del repositorio en verde (170 pruebas en pytest) y ruff limpio. Verificado.

---

## 3. Matriz de Trazabilidad y Criterios de Aceptación

| Requisito Enunciado | Implementación en E2b | Commit Responsable |
| :--- | :--- | :--- |
| §4.A.2 / §4.A.4 Ciclo de vida y datos listos | Emisión de `RK_CLEANING_PROGRESS` y `RK_CLEANING_DONE` en `EXCHANGE_SYSTEM_EVENTS` | Commits 4 y 5 |
| §4.B Warm start | Detección inmediata de `curation_state.completed == True` | Commits 4 y 5 |
| §5.1 Normalización de películas | Reglas de año, duración, géneros, títulos, ratings IMDb | Commit 1 |
| §5.1 Deduplicación de películas | Deduplicación canónica por `(título, año)` y reasignación de reseñas | Commit 2 |
| §5.1 Depuración de reseñas huérfanas | Detección de `movie_id` inexistente y purga masiva | Commit 2 |
| §5.1 Colisiones de votos | Conservación del último voto por `(user_id, movie_id)` | Commit 2 |
| §5.1 Reseñas basura y fechas | Purga de textos nulos/vacíos y normalización ISODate | Commit 1 |
| §5.2 Imputación semántica LLM | Envío por lotes a `QUEUE_LLM_REQUESTS` y correlación | Commit 3 |
| §5.2 Fallback léxico de contingencia | Imputación léxica local con negaciones y mapeo 1..5 | Commit 3 |
| §5.3 Auditoría detallada y métricas | `AuditEntry` de `flix_common`, persistencia por lotes y métricas macro | Commits 1, 4 y 5 |
| §3 Mínimo privilegio de red | Aislamiento exclusivo en la red `messaging` sin acceso directo a Mongo ni internet | Commit 5 |
