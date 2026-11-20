# Plan E2b: Agente de Limpieza y Curación (Cleaning Agent)

**Rama:** `feat/cleaning-agent`  
**Servicios involucrados:** `services/cleaning-agent`, `libs/flix_common`, `infra/rabbitmq`, `docker-compose.yml`, `scripts/`  
**Objetivo:** Implementar `cleaning-agent` como microservicio asíncrono sobre `FastAPI` y `aio-pika`, aislado en la red `messaging`, que sanea integralmente el dataset de MongoDB mediante operaciones masivas sobre `data-reader` y `data-writer`, orquesta la imputación semántica por lotes vía `llm-service` (con fallback léxico local de contingencia), registra cada anomalía en la colección de auditoría y señaliza el progreso y la finalización mediante eventos de ciclo de vida en RabbitMQ, asegurando tanto el arranque en frío (cold start) como el arranque en caliente instantáneo (warm start).

**Dependencias:** Etapa E0 (Contratos y topología), Etapa E1 (Capa de datos y clientes tipados), Etapa E2a (Canal de inferencia `llm-service`).

---

## 1. Alcance y Requisitos del Enunciado

- **§4.A.2 y §4.A.4 Ciclo de Vida y Notificación:**
  - El agente detecta datos sin curar en el primer arranque, inicia la fase de saneamiento y emite eventos de progreso en RabbitMQ (`lifecycle.cleaning.progress`).
  - Al concluir satisfactoriamente, persiste `completed: true` en la colección `curation_state` y emite el evento final `lifecycle.cleaning.done` en `system.events`.
- **§4.B Warm Start Obligatorio:**
  - En un segundo arranque (`docker compose down` y `docker compose up` sin `-v`), el agente lee de inmediato `curation_state`.
  - Al detectar `completed: true`, omite todo el procesamiento pesado, no re-ejecuta la limpieza ni altera datos, y emite inmediatamente `lifecycle.cleaning.done` en segundos.
- **§5.1 Reglas Determinísticas de Saneamiento e Integridad:**
  - **Películas (`movies`):**
    - Normalización de años corruptos (ej. `"1994"`, `"2015è"`, valores enteros y cadenas).
    - Homogeneización de duraciones (ej. `"120 min"`, textos con unidades, valores negativos convertidos a positivos o saneados).
    - Homogeneización de géneros a `list[str]` (separación de cadenas unificadas por coma, limpieza de espacios y capitalización).
    - Normalización de ratings de IMDb (conversión a flotante `0.0..10.0` y extracción de votos).
    - Limpieza de espacios espurios en títulos (`strip()`, espacios dobles).
    - Deduplicación de películas redundantes (agrupación por título normalizado y año; preservación de canónica y reasignación de reseñas asociadas).
  - **Reseñas (`reviews`):**
    - Detección y purga/clasificación de comentarios basura (`"..."`, `""`, `"none"`, `"test"`, `"null"`).
    - Normalización de fechas heterogéneas a formato estándar `ISODate`.
    - Detección y depuración de reseñas huérfanas (cuyo `movie_id` no existe en la colección de películas saneadas).
    - Resolución de colisiones de votos duplicados: si un usuario votó varias veces por la misma película, se resuelve por la última fecha o voto canónico según la política de integridad.
- **§5.2 Imputación Semántica (LLM) con Fallback Léxico de Contingencia:**
  - Las reseñas con `rating: null` se extraen por lotes de 20 (máx. 50) y se envían a `llm.requests` hacia `llm-service`.
  - Se espera la respuesta correlacionada en `llm.responses`.
  - **Fallback de contingencia (§Decisión 3):** Si `llm-service` reporta error de proveedor, cuota excedida (`RATE_LIMITED`), falta de API key o timeout, `cleaning-agent` ejecuta un clasificador léxico de sentimiento local (positivo/negativo/neutral) para asignar calificación 1 a 5, auditando el cambio con `method: "fallback"`. De esta manera, **el pipeline nunca se bloquea ni se cae, garantizando que el arranque en frío concluya siempre al 100%**.
- **§5.3 Auditoría Exhaustiva:**
  - Cada modificación genera un registro detallado en la colección `audit` mediante `data_writer.save_audit_batch(...)` con: `entity_type`, `entity_id`, `anomaly_type`, `field`, `before_value`, `after_value`, `detail` y `timestamp`.
  - Métricas agregadas (totales corregidos por tipo de anomalía) consolidadas en el estado final.
- **§3 Aislamiento de Red (Mínimo Privilegio):**
  - `cleaning-agent` opera **exclusivamente en la red `messaging`**. No tiene acceso a `data` (no toca Mongo directamente) ni a `egress` (no tiene salida a internet). Todo acceso es mediado por `data-reader`, `data-writer` y RabbitMQ.

---

## 2. Topología de Mensajería e Interacciones

1. **Conexión a RabbitMQ:**
   - Usuario: `cleaning_agent`
   - Secreto: `/run/secrets/cleaning_agent_password`
   - Permisos otorgados en E0:
     - `write: "^(system\.events|llm)$"`
     - `read: "^(llm\.responses)$"`
2. **Canal de Imputación LLM:**
   - Publica en exchange `llm` (direct) con routing key `llm.requests`.
   - Consume de la cola `llm.responses` con correlation id (`correlation_id`).
3. **Eventos del Ciclo de Vida:**
   - Exchange: `system.events` (topic).
   - Evento de progreso: routing key `lifecycle.cleaning.progress`.
   - Evento de finalización: routing key `lifecycle.cleaning.done` (consumido por `recommender_service` y catálogo).

---

## 3. Desglose de Commits Atómicos y Criterios de Aceptación

### Commit 1: `feat(cleaning): reglas puras de normalizacion y clasificador lexico de contingencia`
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Funciones puras e independientes de saneamiento para películas y reseñas, constructor de registros de auditoría y clasificador léxico local para fallback.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/rules/movies.py`: Normalizadores de año (`1994`, `2015è`), duración (`120 min`, negativos), géneros (`list[str]`), rating de IMDb y título.
  - `services/cleaning-agent/rules/reviews.py`: Normalizadores de fechas a `datetime`, detector de comentarios basura (`...`, `test`, `none`), validadores de formato.
  - `services/cleaning-agent/rules/lexical_fallback.py`: Clasificador léxico local con diccionario balanceado de términos en español e inglés para imputar rating 1..5 cuando el LLM no esté disponible o falle.
  - `services/cleaning-agent/rules/audit_builder.py`: Generador de objetos `AuditEntry` tipados a partir de discrepancias antes/después.
  - `services/cleaning-agent/tests/test_rules.py`: Suite de tests unitarios verificando todas las combinaciones de datos corruptos, límites y fallback léxico.
- **Comprobación:** Tests unitarios de reglas en verde al 100%, ruff limpio.

### Commit 2: `feat(cleaning): deduplicacion de peliculas, depuracion de huerfanas y colisiones de votos`
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Lógica de integridad referencial: deduplicación de películas con fusión/migración de referencias, eliminación de reseñas huérfanas y resolución de votos colisionados por `(user_id, movie_id)`.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/rules/deduplication.py`: Agrupación y detección de películas idénticas (título normalizado + año), selección de canónica y generación de mapeo de IDs (`canonical_id_map`).
  - `services/cleaning-agent/rules/integrity.py`: Filtrado de reseñas huérfanas contra el conjunto de películas válidas, y resolución de múltiples votos de un usuario por película (preservando el último voto emitido).
  - `services/cleaning-agent/tests/test_deduplication_integrity.py`: Tests unitarios con grafos y conjuntos de datos simulados verificando deduplicación, consistencia referencial y auditoría de colisiones.
- **Comprobación:** Tests en verde, ruff limpio.

### Commit 3: `feat(cleaning): orquestador asincronico de imputacion con llm y fallback automatico`
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Cliente asíncrono con `aio-pika` que envía lotes a `llm-service`, espera respuesta correlacionada y aplica el fallback léxico local de forma transparente si el LLM falla o agota el timeout.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/llm_orchestrator.py`: Clase `LlmImputationOrchestrator` que gestiona publicación en `llm.requests`, consumo correlacionado de `llm.responses` con timeout de 30s, y fallback automático con `rules.lexical_fallback` ante cualquier contingencia.
  - `services/cleaning-agent/tests/test_llm_orchestrator.py`: Tests unitarios con fakes de `aio-pika` simulando respuestas exitosas de LLM, errores de cuota (429), ausencia de key y timeouts, comprobando que el 100% de las reseñas obtiene una calificación justificada.
- **Comprobación:** Tests unitarios en verde, ruff limpio.

### Commit 4: `feat(cleaning): pipeline por fases, warm start y emision de eventos de ciclo de vida`
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Máquina de estados del pipeline de curación: lectura paginada desde `data-reader`, ejecución por fases con persistencia masiva en `data-writer`, auditoría en lotes, detección de warm start y publicación de eventos en `system.events`.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/pipeline.py`: Orquestador principal de curación:
    - Fase 0: Verificación de warm start (`get_curation_state()`). Si `completed`, emite `lifecycle.cleaning.done` y termina.
    - Fase 1: Carga y normalización de películas + deduplicación.
    - Fase 2: Carga de reseñas, depuración de huérfanas y resolución de votos duplicados.
    - Fase 3: Imputación de ratings `null` (LLM + fallback).
    - Fase 4: Persistencia masiva de películas y reseñas en `data-writer`.
    - Fase 5: Persistencia masiva de registros de auditoría.
    - Fase 6: Actualización de `curation_state` (`completed=True`, métricas finales) y emisión del evento `lifecycle.cleaning.done`.
  - `services/cleaning-agent/events.py`: Publicador asíncrono de eventos de progreso y cierre sobre `system.events`.
  - `services/cleaning-agent/tests/test_pipeline.py`: Tests unitarios orquestando el pipeline con mocks de `DataReaderClient` y `DataWriterClient`.
- **Comprobación:** Tests en verde, ruff limpio.

### Commit 5: `feat(cleaning): integracion en lifespan, endpoint de salud y prueba de integracion end-to-end`
- **Rama:** `feat/cleaning-agent`
- **Funcionalidad única:** Ciclo de vida asíncrono en FastAPI (`lifespan`), endpoint `/health` reportando progreso y estado de curación, dependencias actualizadas en `requirements.txt` y Dockerfile, y script de verificación de integración end-to-end contra la base de datos real.
- **Archivos a modificar/crear:**
  - `services/cleaning-agent/main.py`: Lifespan lanzando el pipeline en segundo plano (`asyncio.create_task`), endpoints `/health` y `/status`.
  - `services/cleaning-agent/requirements.txt`: Dependencias fijadas (`aio-pika`, `httpx`, `fastapi`, `uvicorn`).
  - `services/cleaning-agent/Dockerfile`: Copia de todos los módulos del paquete `/app/`.
  - `scripts/test_cleaning_pipeline.py`: Script de prueba de integración ejecutado en Docker verificando:
    1. Arranque en frío: curación completa, reducción de anomalías a 0, métricas de auditoría persistidas y evento `lifecycle.cleaning.done` emitido.
    2. Arranque en caliente (warm start): reinicio del contenedor detecta `completed=True` y no re-ejecuta la limpieza.
  - `plans/etapas/Plan_E2b_Agente_Limpieza.md`: Registro de comprobaciones y cierre de etapa.
- **Comprobación:**
  - `docker compose up -d --build cleaning-agent` levanta saludable (`Up (healthy)`).
  - Script de integración end-to-end ejecuta exitosamente.
  - 100% de tests del repositorio en verde y ruff limpio.

---

## 4. Matriz de Trazabilidad y Criterios de Aprobación

| Requisito Enunciado | Implementación en E2b | Commit Responsable |
| :--- | :--- | :--- |
| §4.A.2 / §4.A.4 Ciclo de vida y datos listos | Emisión de eventos `lifecycle.cleaning.progress` y `lifecycle.cleaning.done` | Commits 4 y 5 |
| §4.B Warm start | Chequeo rápido de `curation_state` al inicio sin re-ejecutar saneamiento | Commits 4 y 5 |
| §5.1 Normalización de películas | Reglas de año, duración, géneros, títulos, ratings IMDb | Commit 1 |
| §5.1 Deduplicación de películas | Agrupación canónica y reasignación de reseñas | Commit 2 |
| §5.1 Depuración de reseñas huérfanas | Detección de `movie_id` inexistente y purga | Commit 2 |
| §5.1 Colisiones de votos | Deduplicación por `(user_id, movie_id)` | Commit 2 |
| §5.1 Reseñas basura y fechas | Purga de textos nulos/vacíos y fechas ISODate | Commit 1 |
| §5.2 Imputación semántica LLM | Envío por lotes a `llm.requests` y correlación | Commit 3 |
| §5.2 Fallback léxico de contingencia | Imputación léxica local balanceada si LLM falla | Commits 1 y 3 |
| §5.3 Auditoría detallada y métricas | Registro masivo en colección `audit` e informe final | Commits 1, 4 y 5 |
| §3 Mínimo privilegio de red | Aislamiento exclusivo en la red `messaging` | Commit 5 |
