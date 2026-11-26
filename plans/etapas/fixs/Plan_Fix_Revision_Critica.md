# Plan de implementación de los fixes de la revisión crítica
 
Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Revision_Critica.md`.
 
Hito: corregir los defectos detectados en la revisión de E0 a E3b antes de construir E4 a E7, sin romper `docker compose up --build` en ningún commit.
 
Fecha de hoy: 21/11/2026. Entrega: 08/12/2026 23:59. Cierre tentativo de todos los fixes: **27/11**, para dejar 11 días a E4, E5, E6 y E7.
 
> **Estado:** todas las decisiones están **pendientes de aprobación**. No se crean ramas ni se modifica código hasta aprobarlas, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`.
 
## Reglas de trabajo
 
Se heredan las de los planes anteriores. Se agregan estas:
 
- Una rama por grupo de fixes, saliendo de `main`, un commit por punto y sin squash. Merge con `--no-ff` o pull request.
- Los números citados como "hoy" salen de correr las reglas del agente contra `dataset/` y son la línea base. Cada commit de limpieza se comprueba contra `scripts/measure_cleaning.py` (commit L1), que no necesita Docker.
- Cualquier cambio de contrato en `flix_common` actualiza sus tests en el mismo commit.
- El estado de las ramas en vuelo debe ser conocido antes de empezar: H1 es un reformateo masivo y solo se abre si no hay ramas abiertas contra `main`.
## Mapa de ramas y orden
 
| Orden | Rama | Contenido | Hallazgos que cubre | Depende de |
| --- | --- | --- | --- | --- |
| 1 | `fix/higiene-base` | ruff global, dependencias fijadas y sin sobrantes, helper AMQP compartido | calidad de código | `main` |
| 2 | `fix/limpieza-calidad` | IMDb, deduplicación, basura, fechas | 1 a 4 | 1 |
| 3 | `fix/pipeline-resiliencia` | timeout, breaker del LLM, checkpoints, auditoría posterior a la escritura | 5, importantes | 2 |
| 3 | `fix/llm-proveedor` | modelo vigente, entrega de clave, visibilidad del método | 6 | 1 (paralela a la anterior) |
| 4 | `fix/secretos-por-servicio` | secretos segmentados, `secrets-init` sin red | 7 | 1 |
| 4 | `fix/endpoints-dev` | baja de `/dev/simulate-cold-start` | 8 | 1 |
| 5 | `fix/codigo-muerto` | colas, constantes y scopes sin uso, artefactos del repo | calidad de código | 3 |
 
Las ramas 2 y 3 tocan `pipeline.py`, por eso van en serie. Las ramas 3 (llm-proveedor), 4 y 4 no comparten archivos con ella y pueden avanzar en paralelo entre integrantes.
 
Calendario tentativo:
 
| Rama | Cierre |
| --- | --- |
| `fix/higiene-base` | 22/11 |
| `fix/limpieza-calidad` | 24/11 |
| `fix/pipeline-resiliencia` y `fix/llm-proveedor` | 26/11 |
| `fix/secretos-por-servicio` y `fix/endpoints-dev` | 26/11 |
| `fix/codigo-muerto` | 27/11 |
 
---
 
## Rama 1: `fix/higiene-base`
 
**Objetivo:** que el código nuevo de E4 a E7 nazca bajo las mismas reglas. Es la rama más barata y la que más conviene hacer primero.
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-H1 | Alcance y largo de línea de `ruff` | Un `ruff.toml` en la raíz que cubra `libs/`, `services/` y `scripts/`, con `line-length = 100` y las reglas `E,W,F,I`. Hoy la config vive solo en `flix_common` con 88 y produce 374 E501 en los servicios | Mantener 88 y reformatear a mano; ignorar E501 |
| FIX-H2 | Versiones de dependencias | `requirements.txt` con versiones exactas (`==`), generadas desde una instalación limpia y probadas con `docker compose build`. Hoy todo es `>=` | Archivo de constraints común; mantener `>=` |
| FIX-H3 | Cliente AMQP | Unificar en `aio-pika` y mover el `check_rabbitmq` duplicado (user, recommender, cleaning, data-writer) a un helper de `flix_common` con la dependencia como extra opcional. Se hace ahora porque E4 y E5 copiarían los stubs | Dejar `pika` solo para health checks |
| FIX-H4 | Cliente HTTP | Aceptar y documentar: `urllib` dentro de `flix_common` (sin dependencias) y `httpx` en los servicios asíncronos | Migrar todo a `httpx` |
 
**Commits**
 
- **H1. `chore(lint): ruff unificado y formato homogéneo`** [x] (`337a01a`)
  - Archivos: `ruff.toml` (raíz), `libs/flix_common/pyproject.toml` (quita su sección), reformateo sin cambios de lógica en `services/`, `scripts/` y `libs/`.
  - Comprobación: `ruff check .` sin errores; los 232 tests pasan en verde; diff 100% de formato. Completado en `fix/higiene-base`.
- **H2. `build(deps): dependencias fijadas y sin sobrantes`** [x] (`9c11dbd`)
  - Archivos: los 8 `requirements.txt`.
  - Cambios: quitar `pika` y `httpx` de `catalog-service` y `httpx` de `cleaning-agent` (no se importan); fijar versiones a exactas (`==`).
  - Comprobación: `docker compose build` exitoso; los 11 servicios `healthy`; 232 tests en verde con versiones fijadas.
- **H3. `refactor(common): helper compartido de health de RabbitMQ`** [x] (`cbcd877`)
  - Archivos: `libs/flix_common/src/flix_common/rabbitmq.py` (helper `check_rabbitmq_health`), `libs/flix_common/pyproject.toml` (extra `amqp`), export en `__init__.py`, `services/{user,recommender,cleaning-agent,data-writer}/main.py`, tests unitarios en `libs/flix_common/tests/test_rabbitmq_health.py`.
  - Comprobación: 237 tests unitarios en verde, todos los contenedores `healthy` verificando su usuario en `/health`, 57/57 pruebas de la suite de red en verde (`scripts/verify_network.py`).
**Criterio de salida:** `ruff check .` limpio en todo el repo, builds reproducibles y una sola implementación del health de RabbitMQ.
 
---
 
## Rama 2: `fix/limpieza-calidad`
 
**Responsabilidad:** `services/cleaning-agent/rules/`, contratos de `flix_common` y `data-writer`.
**Requisitos del enunciado:** §5.1 (normalizar ratings IMDb, deduplicar, purgar basura, fechas a `ISODate`), §5.3 (métricas macro que coincidan con las anomalías inyectadas), §5 y §6 (integridad referencial).
 
**Línea base medida hoy (reglas actuales sobre el dataset real)**
 
| Concepto | Hoy |
| --- | --- |
| Películas con auditoría `invalid_rating` | 19.842 (todas) |
| `invalid_year` / `unformatted_genres` / `invalid_title` / `invalid_runtime` | 411 / 662 / 417 / 333 |
| Reseñas con `invalid_rating` / `invalid_date` | 873 / 529 |
| Grupos de películas duplicadas | 667, de los cuales 23 con `plot` distinto |
| Fechas string sin resolver (quedan como string) | 381 (`yesterday` 197, `circa 2023` 184) |
| Comentarios basura no detectados | 537 (`1234`, `ok`, `idk`, `nice`, `good`, `movie`) |
 
**Hallazgo adicional confirmado al planificar:** el reader proyecta `imdb_rating` desde `imdb.rating`, pero el agente escribe un campo nuevo `imdb_rating` en la raíz del documento. Ese valor nunca se lee, así que la corrección actual de IMDb no llega a la interfaz.
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-L1 | Qué es una anomalía de IMDb | Solo si el valor cambia: `rating` string o vacío, fuera de rango. Un `float` o `int` válido no es anomalía | Mantener el criterio actual |
| FIX-L2 | Valores IMDb en escala 0 a 100 (`60`, `62`, `70`, `84`) y centinelas (`-1`) | Si `10 < v <= 100`, dividir por 10 y auditar; el resto (`-1`, `14.5`) se elimina solo `imdb.rating` con auditoría, conservando `votes` e `id` | Descartar todos; dividir también `14.5` |
| FIX-L3 | Dónde se escribe el rating corregido | En `imdb.rating` (única fuente de verdad); el writer traduce `imdb_rating` a `$set imdb.rating` y `unset` admite `imdb.rating` | Seguir con campo raíz y cambiar el reader |
| FIX-L4 | Clave de deduplicación | (título normalizado, año) y además `plot` idéntico (normalizado). Si difiere, no se fusiona. Las copias con año nulo no se fusionan | Comparar también directores o usar similitud difusa |
| FIX-L5 | Comentarios cortos tipo `ok`, `nice`, `good`, `idk`, `movie`, `1234` | Ampliar `TRASH_PATTERNS` y purgar la reseña completa, igual que las 860 ya detectadas | Descartar solo el comentario y conservar el voto (requiere un `unset` de `comment` en el writer; 537 votos válidos se conservan para el recomendador) |
| FIX-L6 | Fechas no parseables | `circa YYYY` a `YYYY-01-01T00:00Z` y `yesterday` a nulo, ambos auditados como `invalid_date` con el valor original en `before`. Se documenta la regla en el README | Nulo para ambos |
| FIX-L7 | Fechas `dd/mm/aaaa` ambiguas | Asumir `dd/mm` cuando ambos campos son menores o iguales a 12; si el primero supera 12 no hay ambigüedad. Documentado | Asumir `mm/dd`; tratar las ambiguas como no parseables |
 
**Commits**
 
- **L1. `test(cleaning): medición reproducible contra el dataset real`** [x] (`90c1f07`)
  - Archivos: `scripts/measure_cleaning.py` (corre las reglas sin Docker y escribe un reporte por tipo de anomalía), `services/cleaning-agent/tests/test_measure_cleaning.py`.
  - Comprobación: reproduce al 100% la tabla de línea base de la revisión crítica en 12 segundos sin dependencias externas.
- **L2. `fix(cleaning): normalización de IMDb sin falsos positivos`** [x] (`e9a04bc`)
  - Archivos: `rules/movies.py`, `libs/flix_common/.../data_writer.py` (`ALLOWED_MOVIE_UNSET_FIELDS`), `services/data-writer/main.py` (mapeo a `imdb.rating`), tests en `cleaning-agent`, `flix_common` y `data-writer`.
  - Comprobación: el reporte offline en `scripts/measure_cleaning.py` redujo las auditorías de `invalid_rating` en películas de 19.842 a 403 anomalías reales; `votes` e `id` se preservan; 239 tests en verde.
- **L3. `fix(cleaning): deduplicación sin falsos positivos`** [x] (`cd9923a`)
  - Archivos: `rules/deduplication.py`, `tests/test_deduplication_integrity.py` (casos *Black Sheep* 2006, *Offside* 2006 y *"1"* 2013).
  - Comprobación: los 23 grupos con plots distintos ya no se fusionan; los grupos con plot idéntico siguen fusionándose; se preservan duplicados intragrupo como *The Warrior* (2001); no hay reseñas huérfanas nuevas. En el reporte offline, las películas a purgar se redujeron exactamente de 712 a 689.
- **L4. `fix(cleaning): detección ampliada de comentarios basura`** [x] (`37118b4`)
  - Archivos: `rules/reviews.py` y sus tests. Si se elige la alternativa de FIX-L5, también el contrato y el writer.
  - Comprobación: el reporte detecta las 537 reseñas restantes y `trash_review` pasa de 954 a 1.491 comentarios basura purgados en fase 1; los comentarios cortos sin detectar se reducen a 0.
- **L5. `fix(cleaning): fechas no parseables auditadas y normalizadas`** [x] (`e576d8e`)
  - Archivos: `rules/reviews.py`, `pipeline.py`, contrato y writer (`unset` de `date` en reseñas con `ALLOWED_REVIEW_UNSET_FIELDS`), tests en `flix_common`, `data-writer` y `cleaning-agent`.
  - Comprobación: fechas string sin resolver reducidas a 0 en el reporte offline; `circa YYYY` normalizado a `YYYY-01-01T00:00:00Z` y `yesterday` eliminado mediante `$unset` con auditoría `invalid_date`. 245 tests en verde.
- **L6. `test(cleaning): consistencia entre medición offline y /audit`** [x] (`2823224`)
  - Archivos: `scripts/test_cleaning_pipeline.py` (función `validate_audit_consistency`), `services/cleaning-agent/tests/test_audit_consistency.py`.
  - Comprobación: validación estricta de consistencia tipo por tipo contra las métricas deterministas acordadas (689 duplicados purgados, $\ge 1.491$ basura, 19.153 películas sobrevivientes y sumas de auditoría coherentes); 246 tests en verde.
**Riesgos:** FIX-L5 cambia cuántas reseñas llegan al recomendador (0,9 % del total). FIX-L4 es más conservador y puede dejar algún duplicado real sin fusionar; se acepta a cambio de no perder películas distintas.
 
**Criterio de salida:** las métricas macro de `/audit` coinciden con el reporte offline y no quedan tipos mixtos, fechas string ni campos duplicados de IMDb.
 
---
 
## Rama 3a: `fix/pipeline-resiliencia`
 
**Responsabilidad:** `cleaning-agent` (orquestador y pipeline).
**Requisitos:** §4.A.4 (la curación siempre termina y emite datos listos), §4.B (warm start), §5.3 (métricas precisas), plan de E2b ("con el LLM caído, la curación termina igualmente").
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-R1 | Espera de respuestas | `asyncio.wait_for` sobre la lectura de la cola, con plazo por lote configurable (`LLM_BATCH_TIMEOUT`) mayor que el peor caso de `llm-service` (3 intentos con timeout de 45 s más backoff) | Plazo fijo de 30 s como hoy |
| FIX-R2 | Mensajes que no corresponden al lote | Mensaje de otra corrida o malformado: `ack` con log y descarte (el agente es el único consumidor de `llm.responses`). Al conectar se drena la cola | `nack` con requeue como hoy |
| FIX-R3 | Corte del LLM (circuit breaker) | Tras 2 lotes consecutivos con timeout, o ante un error no reintentable (`MISSING_API_KEY`, `CLIENT_ERROR`), el resto de la corrida usa el fallback léxico, auditado como `fallback`. Se agrega un presupuesto total de la fase (`LLM_PHASE_BUDGET`) | Un fallback por lote sin corte (47 lotes por el plazo completo cada uno) |
| FIX-R4 | Reseñas sin señal léxica | `classify_sentiment_lexical` devuelve `None` cuando no hay palabras reconocibles (hoy devuelve 3) y se audita `UNRESOLVABLE_RATING`; esas reseñas quedan sin rating y el recomendador las ignora | Seguir imputando 3 neutral |
| FIX-R5 | Reanudación y reintento | Checkpoint por fase en `curation_state.phase`; al reiniciar se retoma desde la última fase completa (las fases son idempotentes por el `$setOnInsert` de la auditoría). Reintento con backoff ante errores del reader o writer y, agotados, terminar el proceso para que `restart: unless-stopped` lo reinicie | Reiniciar siempre desde la fase 1 |
| FIX-R6 | Orden de auditoría y escritura | *(Reabierta y reemplazada por `Plan_Fix_Auditoria.md`: primero auditoría, después escritura, con reanudación idempotente en fase 6)* | Mantener el orden actual |
| FIX-R7 | Total de anomalías | Calcularlo al cerrar desde `audit_log` y no desde un contador en memoria | Persistir el contador en cada fase |
 
**Commits**
 
- **R1. `fix(cleaning): timeout efectivo, drenaje de respuestas y corte del LLM`** [x] (`4876f05`)
  - Archivos: `llm_orchestrator.py`, `tests/test_llm_orchestrator.py` (no responde, mensajes viejos, mensajes malformados, error no reintentable, circuit breaker).
  - Comprobación: timeout real sin bloqueo de anext, drenaje inicial de respuestas residuales, descarte con ACK de mensajes ajenos/corruptos y corte automático tras 2 timeouts o `MISSING_API_KEY`. 250 tests en verde.
- **R2. `fix(cleaning): reseñas sin señal léxica quedan sin resolver y auditadas`** [x]
  - Archivos: `rules/lexical_fallback.py`, `llm_orchestrator.py`, `pipeline.py` (fase 6), tests en `cleaning-agent`.
  - Comprobación: `classify_sentiment_lexical` devuelve `None` ante textos sin señal afectiva; `unresolvable_rating` deja de ser inalcanzable, se audita en `audit_log` y esas reseñas quedan sin rating para que el recomendador las ignore. 251 tests en verde.
- **R3. `fix(cleaning): auditoría posterior a la escritura y total desde audit_log`** [x] *(Nota: el orden escritura/auditoría fue revertido y reemplazado en `fix/auditoria-previa` según `Plan_Fix_Auditoria.md`; se conserva `total_anomalies_audited` desde `audit_log`)*
  - Archivos: `pipeline.py`, tests de pipeline en `cleaning-agent`.
  - Comprobación: si el writer falla a mitad de una fase no queda auditoría de correcciones no aplicadas; `total_anomalies_audited` se consulta directamente desde `audit_log` vía `reader.get_audit_summary()`.
- **R4. `feat(cleaning): checkpoints por fase y reintento del pipeline`** [x]
  - Archivos: `pipeline.py`, `main.py` (reemplaza `except (..., Exception)` por reintentos con backoff y terminación de proceso para Docker restart), tests en `cleaning-agent`.
  - Comprobación: si el contenedor se reinicia a mitad de curación retoma desde la última fase completa sin duplicar auditorías ni mutaciones; ante errores transitorios de reader/writer reintenta con backoff.
- **R5. `refactor(cleaning): clientes de reader y writer fuera del event loop`** [x]
  - Archivos: `pipeline.py` (`asyncio.to_thread` en llamadas sincrónicas de `reader` y `writer`), tests en `cleaning-agent`.
  - Comprobación: las llamadas bloqueantes HTTP a reader y writer se ejecutan fuera del bucle de eventos, manteniendo el event loop libre para responder a `/health` y eventos de RabbitMQ.
**Criterio de salida:** ninguna combinación de caída del LLM o reinicios deja el sistema en `cleaning`.
 
---
 
## Rama 3b: `fix/llm-proveedor`
 
**Responsabilidad:** `llm-service`, `docker-compose.yml`, `.env.example`.
**Requisitos:** §5.2 (LLM real para al menos una tarea semántica), §3 (clave solo en `llm-service`), §2 (un solo comando sin pasos manuales).
 
**Contexto:** el default `gemini-2.0-flash` aparece en `provider.py`, `docker-compose.yml` y `.env.example`. Google lista su apagado más temprano el 1/6/2026. Hay que confirmarlo con una llamada real con la clave del equipo, porque la fecha es solo la más temprana posible.
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-M1 | Modelo por defecto | Probar con la clave del equipo `gemini-3.5-flash-lite` y `gemini-3.6-flash`, y adoptar el más barato que clasifique bien. Un único lugar de definición (variable de entorno) en vez de tres literales | Mantener el actual |
| FIX-M2 | Entrega de la clave a los docentes | Clave fuera del repo, entregada por separado y colocada en `.env`, con una sección explícita en el README y degradación auditada al fallback si falta. Es coherente con E6a y E6b, que necesitan el proveedor externo igualmente | (a) Clave en un `.env` versionado: viola la regla de no hardcodear. (b) Modelo local con Ollama horneado en la imagen: no requiere clave, pero agrega peso al build, inferencia lenta en CPU y peor calidad para traducción y chat |
| FIX-M3 | Visibilidad | `/health` informa clave presente y modelo configurado; el log distingue modelo inexistente de clave inválida; `/audit` ya separa `llm` y `fallback` | Sin cambios |
 
**Commits**
 
- **M1. `fix(llm): modelo configurable y vigente`** [x]
  - Archivos: `services/llm-service/provider.py`, `services/llm-service/main.py`, `docker-compose.yml`, `.env.example`, tests del provider.
  - Comprobación: modelo actualizado al vigente `gemini-2.5-flash`, unificado y parametrizable por variable de entorno `LLM_MODEL`; tests en verde.
- **M2. `feat(llm): diagnóstico claro de modelo o clave inválidos`** [x]
  - Archivos: `provider.py`, `main.py` (`/health`), `llm_orchestrator.py`, tests en `llm-service` y `cleaning-agent`.
  - Comprobación: sin clave o con modelo inexistente (`MODEL_NOT_FOUND` / `INVALID_API_KEY`) el servicio sigue sano en `/health`, responde error explícito y el circuit breaker del agente corta de inmediato hacia el fallback.
- **M3. `docs(llm): entrega de la clave y degradación`** [x]
  - Archivos: `README.md` (sección explicativa de configuración y degradación), `.env.example`.
  - Comprobación: un clon limpio sin `.env` arranca desatendido, termina la curación con degradación elegante a fallback léxico y `/audit` lo discrimina claramente.
**Criterio de salida:** con clave, la imputación de las 928 reseñas pasa por el LLM; sin clave, el sistema arranca igual y el fallback queda visible en `/audit`.
 
---
 
## Rama 4a: `fix/secretos-por-servicio`
 
**Responsabilidad:** `infra/secrets-init`, `docker-compose.yml`, `scripts/verify_network.py`.
**Requisitos:** §3 (mínimo privilegio), regla de trabajo "credenciales nunca hardcodeadas".
 
**Problema:** todos los servicios montan el volumen completo, así que cualquiera en `messaging` puede leer `cleaning_agent_token` (y borrar datos vía `data-writer`) o `rabbitmq_admin_password` (y declarar colas por la API de management).
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-S1 | Mecanismo de segmentación | Un volumen nombrado por servicio, poblado por `secrets-init` con solo los archivos que ese servicio necesita, montado en `/run/secrets` (el código no cambia). Funciona en cualquier versión de Compose | `volume.subpath` sobre un único volumen (más compacto, pero exige una versión de Compose superior a la que declara el README y falla todo el `up` en una versión vieja); `secrets:` de Compose (requiere archivos en el host) |
| FIX-S2 | Reparto de secretos | Cada servicio recibe su contraseña de Rabbit y su token. `data-reader` recibe los 4 tokens a validar y su contraseña de Mongo; `data-writer` solo el token del agente y las suyas. `rabbitmq` y `broker-init` reciben el admin. Ningún servicio de aplicación recibe `rabbitmq_admin_password` ni `mongo_root_password` | Dejar el admin accesible |
| FIX-S3 | `secrets-init` | `network_mode: none` (no necesita red en ejecución) | Mantenerlo en las 5 redes |
| FIX-S4 | Permisos de archivo | `644` se reemplaza por `600` con propietario acorde al usuario del contenedor, si la imagen lo permite | Mantener `644` |
 
**Commits**
 
- **S1. `feat(infra): secretos segmentados por servicio`** [x]
  - Archivos: `infra/secrets-init/init-secrets.sh`, `docker-compose.yml` (volúmenes y montajes), contenedores que montaban `secrets_data`.
  - Comprobación: `init-secrets.sh` genera secretos maestros en volumen dedicado `secrets_master` y distribuye únicamente los secretos requeridos a los 10 volúmenes nombrados segmentados (`secrets_mongo`, `secrets_rabbitmq`, `secrets_broker_init`, `secrets_catalog`, `secrets_recommender`, `secrets_user`, `secrets_llm`, `secrets_cleaning`, `secrets_reader`, `secrets_writer`), montados en `/run/secrets:ro`. Validado con `docker compose config`.
- **S2. `fix(infra): secrets-init sin red y permisos estrictos`** [x]
  - Archivos: `docker-compose.yml`, `init-secrets.sh`, `scripts/verify_network.py` (expectativas estáticas).
  - Comprobación: `secrets-init` configurado con `network_mode: none`; `init-secrets.sh` aplica `chmod 600` estricto con `umask 077`; `verify_network.py` valida estáticamente que `secrets-init` opera sin redes.
- **S3. `test(infra): verificación de segregación de secretos`** [x]
  - Archivos: `scripts/verify_network.py`.
  - Comprobación: suite ampliada con validación estática de montajes segregados por servicio y sondas dinámicas (`catalog-service` no ve secretos ajenos ni rabbit admin; `data-writer` rechaza 403 llamadas con `catalog_token`; usuario de servicio no puede declarar colas en RabbitMQ).
- **S4. `docs(infra): actualizar matriz de volúmenes y secretos`** [x]
  - Archivos: `README.md` (matriz de servicios/redes/volúmenes y conteo de 14 secretos en volumen maestro `secrets_master`).
**Criterio de salida:** comprometer un servicio de dominio no entrega credenciales de otro servicio ni del broker.
 
---
 
## Rama 4b: `fix/endpoints-dev`
 
**Responsabilidad:** `catalog-service`, `api-gateway`, `scripts/`.
**Problema:** `POST /api/dev/simulate-cold-start` es alcanzable sin autenticación desde `:8080` y modifica el estado real.
 
**Decisión abierta**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-D1 | Qué hacer con la simulación | Eliminarla de catálogo y gateway, junto con `reset_for_demo` y `scripts/simulate_cold_start.py`. Para demostrar el banner se usa `down -v` | Dejarla detrás de una variable `ENABLE_DEV_ENDPOINTS` apagada en el compose (queda código muerto) |
 
**Commits**
 
- **D1. `fix(catalog): eliminar el endpoint de simulación de arranque en frío`** [x]
  - Archivos: `services/catalog-service/main.py`, `state_machine.py`, `services/api-gateway/main.py`, `scripts/simulate_cold_start.py` (eliminado) y los tests que los referencian.
  - Comprobación: `POST /api/dev/simulate-cold-start` y `POST /dev/simulate-cold-start` devuelven 404 en tests unitarios; se eliminó `reset_for_demo` y el script de simulación; suite en verde.
- **D2. `chore(frontend): quitar datos de muestra del cliente de API`** [x]
  - Archivos: `frontend/src/api/cliente.ts`.
  - Comprobación: se eliminaron `MOCK_PELICULAS`, `MOCK_GENEROS` y los fallbacks de `import.meta.env.DEV`; `npm run build` compila limpiamente y las peticiones van directamente al backend.
---
 
## Rama 5: `fix/codigo-muerto`
 
**Decisiones abiertas**
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-C1 | Colas y rutas sin uso | Quitar `raw-data`, `cleaned-data`, `recommendations`, `catalog-updates` y los bindings `data.*`, sus constantes y exports, tras confirmar que E4 a E6 no los usan (usan `interactions`, `lifecycle.*` y `llm.*`) | Dejarlas reservadas |
| FIX-C2 | `ENDPOINT_SCOPES` en `data-reader/auth.py` | Eliminar el mapa sin uso y conservar las tuplas `SCOPE_*` (o a la inversa, derivando las tuplas del mapa) | Mantener ambos |
| FIX-C3 | Artefactos de proceso | Decidir qué se entrega: `plans/` como documentación, `skills/` fuera del repo entregado, `scripts/test_*.py` renombrados a `scripts/smoke_*.py` | Entregar todo |
| FIX-C4 | Diagrama del README | Versionar la imagen (o un bloque Mermaid) en `docs/` en vez de un adjunto alojado en GitHub | Dejar el enlace externo |
 
**Commits**
 
- **C1. `refactor(infra): retirar colas y rutas sin uso`** [x]
  - Archivos: `definitions.json`, `messaging.py`, `__init__.py`, tests.
  - Comprobación: se eliminaron las 4 colas esqueleto (`raw-data`, `cleaned-data`, `recommendations`, `catalog-updates`) y bindings `data.*`; tests de `flix_common` en verde.
- **C2. `refactor(data): unificar el mapa de permisos del reader`** [x]
  - Archivos: `auth.py`, tests de auth.
  - Comprobación: `ENDPOINT_SCOPES` consolidado como fuente única de verdad y tuplas `SCOPE_*` derivadas directamente de él; 31 tests de `data-reader` en verde.
- **C3. `chore(repo): ordenar artefactos de proceso`** [x]
  - Archivos: `scripts/smoke_*.py`, `services/cleaning-agent/tests/test_audit_consistency.py`.
  - Comprobación: scripts de integración y smoke de `scripts/test_*.py` renombrados a `scripts/smoke_*.py` para evitar colisiones con pytest; `plans/` conservados como documentación de diseño y proceso.
- **C4. `docs(readme): conteos y diagrama versionado`** [x]
  - Archivos: `README.md`.
  - Comprobación: actualizados conteos (14 secretos, 6 colas en vez de 4 del esqueleto), suite de seguridad y diagrama de arquitectura/redes en Mermaid versionado en el repositorio.
---
 
## Cierre y comprobación global
 
Con todas las ramas integradas en `main`:
 
1. Clon limpio y `docker compose up --build` sin `.env`: todo `healthy`, curación terminada con fallback auditado.
2. Con clave en `.env`: la imputación de las 928 reseñas sale como `llm`.
3. `docker compose stop llm-service` antes de un arranque en frío: la curación termina en un tiempo acotado.
4. `down` y `up`: segundo arranque en segundos, `ready` desde el primer instante.
5. Suite de red actualizada, con las nuevas verificaciones de secretos, en verde.
6. `/audit` coincide con `scripts/measure_cleaning.py`.
## Riesgos del plan
 
- Es el trabajo previo a E4 y E5. Si algo se desliza, se recortan primero `fix/codigo-muerto` y H3, nunca las ramas 2 a 4.
- H1 reescribe muchos archivos; si hay ramas abiertas contra `main` conviene integrarlas antes o rebasarlas después.
- FIX-S1 mueve el origen de todos los secretos: un error en el reparto hace que un servicio falle al arrancar. Por eso S1 se comprueba con `down -v` y no solo con un reinicio.
## Cambios necesarios en otros servicios (anotados, no implementados acá)
 
- `frontend`: `/audit` ya separa `llm` y `fallback`; verificar que muestra también `unresolvable_rating` y las auditorías de fecha con `after: null`.
- E5 (`recommender-service`): ignorar reseñas con `rating` nulo y poner `RECOMMENDER_REQUIRED` en `true` al integrarse *(cerrado en `fix/estado-recomendador`: el recomendador es requisito permanente de `ready` y el flag fue eliminado)*.
- E4: la política ante voto repetido debe ser consistente con la regla de `resolve_vote_collisions` (la más reciente prevalece).
 