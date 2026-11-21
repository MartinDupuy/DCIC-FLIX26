# Plan E3b: Estado del sistema y auditoría

**Rama:** `feat/estado-y-auditoria`  
**Servicios involucrados:** `libs/flix_common`, `infra/rabbitmq`, `docker-compose.yml`, `services/catalog-service`, `services/api-gateway`, `frontend`, `scripts/`  
**Objetivo:** Reemplazar el estado placeholder de `/api/status` por el estado real obtenido en tiempo real desde RabbitMQ a través de la cola `lifecycle.catalog`, habilitar el manejo del estado transitorio en el frontend (`useEstadoSistema` y `BannerCuracion.tsx`), y entregar la ruta oculta `/audit` con un tablero de 14 métricas macro (§5.3) y una vista comparativa antes/después con sanitización estricta de `user_email`.

**Dependencias:** 
1. Etapa E3a (catálogo base mergeado en `main` en `25c2bb6`).
2. Rama `fix/taxonomia-auditoria` mergeada en `main` (prerrequisito estricto que amplía la taxonomía, elimina el doble conteo de basura y entrega el cruce `breakdown` en `data-reader`).

**Fecha tentativa de cierre:** 29/11/2026.

> **Estado de este documento:** Todas las decisiones E3b-P1 a E3b-P11 están **pendientes de aprobación**. Ninguna se implementa hasta que el equipo las cierre, siguiendo el ciclo de trabajo de `skills/flix-commit-cycle/SKILL.md`.

---

## 1. Requisitos del enunciado que cubre

| Requisito | Cómo lo cubre E3b |
| --- | --- |
| **§4.A.3 y §7.6:** Informar con claridad el estado transitorio (curación en curso) | `/api/status` con estado real, porcentaje de avance, fase actual e indicador visual en frontend mediante `BannerCuracion.tsx` montado en `App.tsx`. |
| **§4.A.4 y §4.A.5:** Habilitación plena automática al llegar la confirmación | Polling adaptativo en frontend (`useEstadoSistema`) que detecta la transición a `ready` y oculta suavemente el banner sin requerir recargar la página. |
| **§4.B:** En el segundo arranque, frontend habilitado desde el primer instante | `catalog-service` reconcilia su estado al iniciar consultando `GET /curation-state` en `data-reader`; con curación completada y `RECOMMENDER_REQUIRED=false`, arranca directamente en `ready`. |
| **§5.3 y §7.7:** Ruta oculta `/audit` por URL directa, sin enlaces públicos en navegación | Vista `/audit` con tablero de 14 métricas macro, filtrado interactivo por tipo de anomalía y panel de detalle antes/después con comparativa visual. |
| **§5.3:** Protección de datos sensibles en auditoría | `catalog-service` sanitiza las entradas de detalle de auditoría antes de servirlas, eliminando cualquier campo `user_email` o `email` en `before` y `after`. |
| **§3:** Coordinación interservicio sin acoplamientos indebidos | Los eventos fluyen por RabbitMQ; el gateway no conoce colas ni base de datos y solo consulta HTTP interno hacia `catalog-service`. |
| **§3:** Mínimo privilegio | `catalog-service` solo tiene permisos de lectura sobre sus colas y `data-reader`; el gateway se mantiene aislado en redes `backend` y `edge`. |
| **§10:** Rúbrica de evaluación | Orquestación y estado (20%), agente y auditoría (25%), frontend e interactividad (20%). |

---

## 2. Hallazgos que condicionan la arquitectura

1. **El estado real vive en RabbitMQ y en Mongo:**  
   El gateway no tiene (ni debe tener) conexión a RabbitMQ para respetar la segregación de redes (D05). Hoy `/api/status` en `api-gateway` devuelve el mock fijo `PLACEHOLDER_SYSTEM_STATE` con fase `ready`.
2. **Cola `lifecycle.catalog` y riesgo de saturación por `lifecycle.#`:**  
   En `infra/rabbitmq/definitions.json`, la cola `lifecycle.catalog` tiene actualmente la binding key comodín `lifecycle.#`. Esto significa que recibiría también eventos ajenos de alta frecuencia (como `lifecycle.review.persisted` de E4). Si el catálogo estuviera temporalmente caído o bajo carga, una política `max-length` con `drop-head` podría expulsar eventos críticos como `data.ready` o `recommender.ready`.  
   *Solución:* Reemplazar en `definitions.json` el binding `lifecycle.#` por 4 bindings explícitos hacia los únicos eventos que le conciernen (igual que hace `lifecycle.recommender`):
   - `lifecycle.cleaning.progress`
   - `lifecycle.cleaning.done`
   - `lifecycle.data.ready`
   - `lifecycle.recommender.ready`  
   Se mantiene una política RabbitMQ de respaldo (`max-length: 1000`, `message-ttl: 86400000`). Como los volúmenes persistidos conservan los bindings viejos, la aplicación de este cambio requerirá ejecutar `docker compose down -v` en el ciclo de pruebas.
3. **Claves de progreso emitidas por `cleaning-agent`:**  
   Las claves y porcentajes reales emitidos por `pipeline.py` son estrictamente 7:
   - `1_normalization` (10 %): "Normalizando metadatos"
   - `2_deduplication` (25 %): "Deduplicando películas"
   - `3_orphan_reviews` (40 %): "Filtrando reseñas huérfanas"
   - `4_trash_reviews` (55 %): "Depurando comentarios basura"
   - `5_vote_collisions` (70 %): "Resolviendo colisiones de votos"
   - `6_semantic_imputation` (85 %): "Imputando calificaciones con LLM"
   - `7_completed` (100 %): "Curación completada"  
   El banner y el modelo de estado deben mapear estas claves exactas.
4. **Monotonía estricta de la máquina de estados:**  
   Las únicas fases reconocidas son `cleaning`, `indexing` y `ready`. Un evento tardío de progreso (`7_completed` llegando tras `data.ready`) o un evento repetido nunca debe hacer retroceder la fase.
5. **Segundo arranque sin espera (§4.B):**  
   Al reiniciar el entorno con datos persistidos (`docker compose down` y `docker compose up` sin `-v`), `catalog-service` consulta síncronamente `GET /curation-state` en `data-reader` al iniciar. Con `RECOMMENDER_REQUIRED=false` (flag para E3b y E4), si `completed=True`, el catálogo pasa directamente a `ready` antes de marcarse como `healthy`, logrando disponibilidad inmediata sin parpadeos. En E5, cuando se active `RECOMMENDER_REQUIRED=true`, habrá un breve lapso de 1 a 3 segundos en `indexing` hasta la llegada de `recommender.ready`, lo cual es el comportamiento normal y esperado.
6. **Entorno de red y exposición de puertos:**  
   En `docker-compose.yml`, el único puerto mapeado al host es el **8080** del contenedor `frontend` (`8080:80`). Ni el gateway (8000) ni Vite (5173) están expuestos externamente. Todas las verificaciones de integración deben dirigirse a `http://localhost:8080/api/...` y `http://localhost:8080/audit`.
7. **Código muerto y alcance de componentes:**  
   Para evitar penalizaciones en rúbrica (§10) por componentes sin uso, `SeccionCondicionada.tsx` se posterga para la Etapa E4 (donde tendrá su primer uso real bloqueando el envío de reseñas). En E3b se entregan únicamente el hook central `useEstadoSistema` y el componente `BannerCuracion.tsx`.

---

## 3. Decisiones pendientes de aprobación

| # | Tema | Propuesta | Alternativas consideradas | Afecta |
|---|------|-----------|---------------------------|--------|
| **E3b-P1** | Dueño del estado del sistema | `catalog-service` consume `lifecycle.catalog`, mantiene la máquina de estados en memoria (thread-safe) y expone `GET /status`. El gateway consulta este endpoint internamente. | Conectar el gateway a RabbitMQ (viola principio D05 y mínimo privilegio); crear un nuevo microservicio contenedor (sobrecosto innecesario). | Commits 2, 3 y 4 |
| **E3b-P2** | Concurrencia thread-safe en el estado | Usar `threading.Lock` en el objeto de estado en memoria de `catalog-service`. Como los endpoints síncronos `def` en FastAPI se ejecutan en el pool de hilos (`anyio.to_thread.run_sync`), `threading.Lock` garantiza seguridad tanto para el consumidor en segundo plano como para las peticiones HTTP. | `asyncio.Lock` (inseguro ante acceso desde hilos del threadpool). | Commit 3 |
| **E3b-P3** | Máquina de estados monótona | Fases canónicas: `cleaning` -> `indexing` -> `ready`. No existe fase `degraded` (no la emite nadie y rompe monotonía). Transiciones hacia adelante irreversibles; eventos tardíos de progreso no degradan el estado. | Permitir retrocesos de estado (produce parpadeo inconsistente en la interfaz). | Commits 1 y 3 |
| **E3b-P4** | Reconciliación en arranque | Al iniciar, `catalog-service` consulta `GET /curation-state` a `data-reader`. Si `completed=True`, inicializa el estado en `ready` (con `RECOMMENDER_REQUIRED=false`). | Esperar pasivamente eventos de RabbitMQ (genera demora innecesaria en segundo arranque). | Commit 3 |
| **E3b-P5** | Bindings explícitos y política de colas | Configurar en `infra/rabbitmq/definitions.json` 4 bindings explícitos hacia `lifecycle.catalog` (progresos, done, data.ready, recommender.ready) y política `max-length: 1000` con `message-ttl: 86400000`. Requiere `docker compose down -v` para limpiar volúmenes viejos. | Mantener `lifecycle.#` comodín (riesgo de saturación por eventos de reseñas en E4). | Commit 2 |
| **E3b-P6** | Contrato unificado de estado | Crear `flix_common.contracts.state` con `SystemPhase` (enum: `cleaning`, `indexing`, `ready`) y `SystemState` (`phase`, `progress`, `curation_completed`, `recommender_ready`, `detail`, `updated_at`). | Duplicar contratos en gateway y catálogo. | Commits 1, 3 y 5 |
| **E3b-P7** | Flag transitorio de recomendador | Variable de entorno `RECOMMENDER_REQUIRED: "false"` en `docker-compose.yml` para `catalog-service` durante E3b y E4. | Forzar `indexing` indefinido o mockear `recommender.ready`. | Commits 2 y 3 |
| **E3b-P8** | Sanitización estricta de `user_email` | `catalog-service` ejecuta una función pura sobre las respuestas de `GET /audit/details` que elimina recursivamente cualquier clave `user_email` o `email` en `before` y `after`. | Confiar en que el cliente no solicite esos campos (riesgo de fuga de datos en red). | Commit 4 |
| **E3b-P9** | Frecuencia de sondeo en frontend | En `useEstadoSistema`: sondeo cada 2000 ms durante `cleaning` e `indexing`. Al alcanzar `ready`, ralentizar automáticamente a 30 000 ms. | Sondeo fijo de 2 s permanente (sobrecarga evitable). | Commit 6 |
| **E3b-P10** | Exclusión de `SeccionCondicionada` | No incluir `SeccionCondicionada.tsx` en E3b para no dejar código muerto sin uso. Se creará en E4 junto con la interfaz de valoraciones. `BannerCuracion` se monta directamente en `App.tsx`. | Crear el componente y dejarlo sin importar (penalización en rúbrica). | Commit 6 |
| **E3b-P11** | Tablero de 14 métricas macro en `/audit` | `Audit.tsx` consume `GET /api/audit/summary` y renderiza las 14 métricas macro a partir del campo `breakdown` entregado por `data-reader` (vía fix de taxonomía). | Parsear detalles en memoria del frontend (lento e ineficiente). | Commit 7 |

---

## 4. Estructura de Commits de la Rama `feat/estado-y-auditoria`

### Commit 1: `feat(common): contrato unificado del estado del sistema` [x]
- **Hash:** `e77692b`
- **Archivos previstos:**
  - `libs/flix_common/src/flix_common/contracts/state.py` (nuevo)
  - `libs/flix_common/src/flix_common/contracts/__init__.py`
  - `libs/flix_common/tests/test_state_contracts.py` (nuevo)
- **Alcance:**
  - `SystemPhase(StrEnum)`: `CLEANING = "cleaning"`, `INDEXING = "indexing"`, `READY = "ready"`.
  - `SystemState(BaseModel)`: `phase`, `progress: int` (0 a 100), `curation_completed: bool`, `recommender_ready: bool`, `detail: str`, `updated_at: datetime`.
  - Mapeo canónico de las 7 fases de progreso de `cleaning-agent`.
- **Comprobación:**
  - `pytest libs/flix_common/tests` en verde.
  - `ruff check libs/flix_common`.

### Commit 2: `feat(infra): politicas y bindings explicitos para cola lifecycle.catalog` [x]
- **Hash:** `b946cb0`
- **Archivos previstos:**
  - `infra/rabbitmq/definitions.json`
  - `docker-compose.yml`
- **Alcance:**
  - Reemplazar en `definitions.json` el binding `lifecycle.#` de `lifecycle.catalog` por:
    - `lifecycle.cleaning.progress`
    - `lifecycle.cleaning.done`
    - `lifecycle.data.ready`
    - `lifecycle.recommender.ready`
  - Agregar política de cola en `policies`: `max-length: 1000`, `message-ttl: 86400000`, `overflow: drop-head`.
  - En `docker-compose.yml`: agregar variable `RECOMMENDER_REQUIRED: "false"` en el servicio `catalog-service`.
- **Comprobación:**
  - Validación sintáctica de JSON en `definitions.json`.
  - Comprobación de que `docker compose config` es válido.

### Commit 3: `feat(catalog): consumidor de ciclo de vida, maquina de estados y credenciales rabbitmq` [x]
- **Hash:** `b3aa60e`
- **Archivos previstos:**
  - `services/catalog-service/requirements.txt` (agrega `aio-pika>=9.4.0`)
  - `services/catalog-service/lifecycle_consumer.py` (nuevo)
  - `services/catalog-service/state_machine.py` (nuevo)
  - `services/catalog-service/main.py`
  - `services/catalog-service/tests/test_state_machine.py` (nuevo)
  - `services/catalog-service/tests/test_lifecycle_consumer.py` (nuevo)
- **Alcance:**
  - Agregar `aio-pika>=9.4.0` a `requirements.txt`.
  - Lectura de credenciales RabbitMQ: usuario `catalog_service`, password desde `/run/secrets/catalog_service_password` (o `secrets/rabbitmq_passwords.env` en desarrollo).
  - Implementación de `StateMachine` con `threading.Lock` para garantizar monotonía y seguridad concurrente.
  - Reconciliación en arranque: llamada a `GET /curation-state` de `data-reader` durante el lifespan de FastAPI.
  - Tarea en background con `aio-pika` consumiendo `lifecycle.catalog` y actualizando el estado de forma monótona.
  - Endpoint `GET /status` exponiendo `SystemState`.
- **Comprobación:**
  - Tests unitarios con simulación de eventos en desorden comprobando que la fase nunca retrocede.
  - `pytest services/catalog-service/tests` en verde.

### Commit 4: `feat(catalog): endpoints de auditoria con metricas macro agregadas y detalle saneado` [x]
- **Hash:** `d02a638`
- **Archivos previstos:**
  - `services/catalog-service/audit_sanitizer.py` (nuevo)
  - `services/catalog-service/main.py`
  - `services/catalog-service/tests/test_audit_sanitizer.py` (nuevo)
- **Alcance:**
  - `GET /audit/summary`: consulta `GET /audit/summary` a `data-reader` con `catalog_token` y retorna `AuditSummaryResponse` (con `breakdown`).
  - `GET /audit/details`: consulta `data-reader` con filtros y cursor, y ejecuta `sanitize_audit_entry()` purgando cualquier campo `user_email` o `email` en `before` y `after`.
  - Tests específicos verificando que ningún correo de usuario se expone en la carga útil.
- **Comprobación:**
  - `pytest services/catalog-service/tests` en verde.
  - `ruff check services/catalog-service`.

### Commit 5: `feat(gateway): proxy de estado real y rutas de auditoria` [x] (`550555e`)
- **Archivos implementados:**
  - `services/api-gateway/main.py`
  - `services/api-gateway/tests/test_gateway.py`
- **Alcance:**
  - Reemplazar `PLACEHOLDER_SYSTEM_STATE` en `/api/status` por consulta HTTP interna a `http://catalog-service:8000/status`.
  - Combinar el estado del catálogo con los chequeos de salud de los servicios periféricos.
  - Publicar rutas `/api/audit/summary` y `/api/audit/details` hacia `catalog-service`.
- **Comprobación:**
  - `pytest services/api-gateway/tests` en verde.
  - `curl -s http://localhost:8080/api/status` devuelve el estado real.

### Commit 6: `feat(frontend): sincronizacion de estado reactiva y banner de curacion` [x] (`5a62dcc`)
- **Archivos implementados:**
  - `frontend/src/api/estado.ts`
  - `frontend/src/hooks/useEstadoSistema.ts`
  - `frontend/src/componentes/BannerCuracion.tsx`
  - `frontend/src/App.tsx`
  - `frontend/src/tipos.ts`
  - `frontend/src/api/cliente.ts`
- **Alcance:**
  - Hook `useEstadoSistema`: polling adaptativo (cada 2 s durante `cleaning`/`indexing`, cada 30 s en `ready`).
  - Componente `BannerCuracion.tsx`: banner elegante ubicado sobre el contenido en `App.tsx`, con barra de progreso, hito legible en español y transición suave de salida (`motion`) al completarse.
  - No se modifica `Catalogo.tsx` (el banner vive en el layout global de `App.tsx`).
- **Comprobación:**
  - `npm run build` en `frontend/` sin errores de compilación ni TypeScript.
  - Inspección en navegador en `http://localhost:8080/`: el banner refleja el avance y desaparece al alcanzar `ready`.

### Commit 7: `feat(frontend): vista oculta /audit con tablero macro y comparativa antes y despues` [x] (`7c8d351`)
- **Archivos implementados:**
  - `frontend/src/api/auditoria.ts`
  - `frontend/src/pages/Audit.tsx`
  - `frontend/src/componentes/TableroAuditoria.tsx`
  - `frontend/src/componentes/ComparativaAntesDespues.tsx`
  - `frontend/src/componentes/FiltrosAuditoria.tsx`
- **Alcance:**
  - `Audit.tsx` estructurado con pestañas o secciones:
    - Tablero macro: 14 tarjetas agrupadas en dos paneles (`Películas` y `Reseñas`), calculadas directamente desde `breakdown`.
    - Explorador de anomalías: tabla interactiva con filtros por `entity_type` y `anomaly_type`, paginación por cursor y modal/panel de comparativa antes/después con `ComparativaAntesDespues.tsx`.
  - Sin enlaces visibles en `RielNavegacion.tsx`, cabecera ni pie de página (acceso estrictamente por URL directa `/audit`).
- **Comprobación:**
  - Acceso directo a `http://localhost:8080/audit`.
  - Las 14 métricas reflejan las cifras consolidadas de la curación.
  - `npm run build` exitoso.

### Commit 8: `test(scripts): validacion de punta a punta del ciclo de vida y la auditoria` [x] (`0b8d482`)
- **Archivos implementados:**
  - `scripts/test_status_flow.py`
- **Alcance:**
  - Validación automatizada de:
    1. Consumo de `http://localhost:8080/api/status` comprobando estructura canónica de `SystemState`.
    2. Consumo de `http://localhost:8080/api/audit/summary` validando coherencia de las 14 métricas macro y el campo `breakdown`.
    3. Paginación de `http://localhost:8080/api/audit/details` verificando ausencia total de campos `user_email` en `before` y `after`.
    4. Comprobación estática de código verificando que ninguna navegación pública en `frontend/src` contiene enlaces a `/audit`.
- **Comprobación:**
  - `python scripts/test_status_flow.py` pasando en verde.
  - `python scripts/verify_network.py` pasando las 57 pruebas de aislamiento.

---

## 5. Matriz de Redes y Seguridad (§3 y D05)

| Servicio | edge | backend | messaging | data | egress |
|---|:---:|:---:|:---:|:---:|:---:|
| Frontend | ✓ | | | | |
| API Gateway | ✓ | ✓ | | | |
| Catalog Service | | ✓ | ✓ | | |
| Data Reader | | | ✓ | ✓ | |
| RabbitMQ | | | ✓ | | |

- **Sin acoplamiento del Gateway:** El gateway **no** pertenece a la red `messaging` ni tiene credenciales para RabbitMQ. Obtiene todo el estado a través de HTTP interno contra `catalog-service`.
- **Mínimo Privilegio:** `catalog-service` se autentica en `data-reader` usando su token interno de servicio y tiene permisos de solo lectura en RabbitMQ para la cola `lifecycle.catalog`.

---

## 6. Riesgos identificados y mitigaciones

1. **Bindings residuales en volúmenes persistidos:**  
   Si se conservan volúmenes viejos de RabbitMQ, el binding comodín `lifecycle.#` persistirá.  
   *Mitigación:* Se documenta el requisito de ejecutar `docker compose down -v` en la verificación de infraestructura para garantizar que se apliquen los bindings explícitos.
2. **Segundo arranque en caliente (§4.B):**  
   Al hacer `docker compose down` y `docker compose up` sin `-v`, `catalog-service` consulta síncronamente `GET /curation-state` a `data-reader`. Como `RECOMMENDER_REQUIRED=false`, pasa de inmediato a `ready` antes de marcarse como saludable, asegurando cero parpadeo transitorio. (En E5, con el flag activo, habrá una transición natural breve de `indexing` a `ready`).
3. **Fugas de privacidad en auditoría:**  
   *Mitigación:* `sanitize_audit_entry` se ejecuta en `catalog-service` y es verificado mediante tests unitarios y la comprobación del script de punta a punta.

---

## 7. Criterios de aceptación para cierre de E3b

1. `/api/status` (accesible en `http://localhost:8080/api/status`) refleja el progreso real de la curación y evoluciona de forma monótona hasta `ready`.
2. Durante el saneamiento, el frontend muestra el banner de curación con el progreso y el hito en español. Al completarse, el banner desaparece suavemente sin requerir recargar la página.
3. En el segundo arranque (`docker compose down` y `docker compose up` preservando volúmenes), el sistema inicia inmediatamente en estado `ready`.
4. La ruta `/audit` es accesible únicamente por URL directa (`http://localhost:8080/audit`), sin enlaces en menús ni barras de navegación, y presenta las 14 métricas macro y el visor antes/después libre de correos de usuarios.
5. Todos los tests automatizados (`pytest`, `npm run build`, `test_status_flow.py`, `verify_network.py`) finalizan en verde.
