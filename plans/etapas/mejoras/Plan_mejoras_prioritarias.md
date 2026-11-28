# Plan de mejoras prioritarias de DCIC-Flix26

Hito: cerrar los riesgos que más pueden afectar la evaluación según el enunciado, sin agregar microservicios, frameworks de agentes ni algoritmos nuevos, con `docker compose up --build` en verde en cada commit.

Fecha tope de entrega: **08/12/2026 23:59 hs**. Plazo disponible al 27/11: 11 días.

## Reglas de trabajo

Se heredan las del plan de microservicios y se agregan las que siguen.

- Cada decisión se consensúa con el equipo antes de implementarse y debe alinearse con el enunciado.
- Cada plan va en su propia rama, con un commit por punto, sin squash, y merge a `main` con `--no-ff` o pull request.
- Credenciales y claves nunca hardcodeadas. `LLM_API_KEY` entra por `.env` solo a `llm-service` y nunca llega al navegador.
- Antes de escribir código se leen los archivos reales del repositorio. Los puntos de comprobación con contenedores los corre el equipo.
- Los experimentos documentados (por ejemplo PureSVD) quedan separados del camino productivo.
- Mensajes de commit: Conventional Commits en español, `tipo(alcance): descripción en minúsculas`.

## Calendario propuesto

| Plan | Rama | Prioridad | Cierre tentativo |
| --- | --- | :-: | --- |
| F1. LLM por defecto | `feat/llm-ollama-default` | P0 | 30/11 |
| F2. Artefactos persistidos | `feat/recomendador-warm-start` | P0 | 03/12 |
| F3. `ready` coherente | `feat/estado-ready-coherente` | P1 | 04/12 |
| F4. Perfil incremental | `feat/perfil-incremental` | P1 (si queda tiempo) | 05/12 |
| Ensayo en clon limpio y README final | `feat/cierre`, `docs/readme-final` | cierre | 06/12 al 07/12 |

El 08/12 queda como colchón. Orden de ejecución: F1, F2, F3, F4 y ensayo final. F4 no puede poner en riesgo F1 a F3.

## Decisiones que reabren acuerdos previos

| # | Tema | Situación |
| --- | --- | --- |
| R1 | Ollama en el compose | Contradice la Decisión 1 (API externa, Ollama descartado). Requiere aprobación explícita antes de F1. |
| R2 | Red del contenedor Ollama | Solo `llm-service` puede tener salida a internet. Propuesta: ubicar `ollama` en `egress` junto a `llm-service`, sin redes nuevas. |

---

## F1. Imputación real con LLM en el arranque predeterminado [ ]

**Rama:** `feat/llm-ollama-default`

### 1. Responsabilidad
Que `docker compose up --build` desde un clon sin `.env` termine con imputaciones por LLM (`imputation_method=llm`) y no con el fallback léxico. El fallback queda solo como contingencia ante una falla real o el agotamiento del presupuesto.

### 2. Redes, colas y rutas
- `ollama` y `llm-service` en `egress`. `llm-service` mantiene `backend` y `messaging`.
- Colas existentes: `llm.requests` y la cola de respuesta fija. No se agregan colas.
- Volumen nuevo para los modelos de Ollama.

### 3. Requisitos del enunciado
- §5.2 Integración obligatoria de un LLM para al menos una tarea semántica que las reglas no resuelven (rating a partir del texto de reseñas con `rating: null`).
- §2 Un único comando, sin pasos manuales ni claves obligatorias.
- §3 Solo `llm-service` con salida a internet y la clave sin salir del servicio.
- §9 README coherente con el comportamiento real.

### 4. Decisiones abiertas
| Decisión | Propuesta | Alternativas |
| --- | --- | --- |
| Modelo | Modelo pequeño (Qwen 2.5 1.5B), medido en la máquina del equipo | Llama 3.2 3B si la precisión no alcanza |
| Descarga del modelo | `ollama-init` one-shot, idempotente si el modelo ya está en el volumen | Descarga al primer pedido |
| Espera del agente | `depends_on` con `service_healthy` sobre `llm-service`, cuyo `/health` agrega `model_ready` | Ping por `llm.requests` (cambia el contrato de `flix_common`) |
| Selección de proveedor | `LLM_PROVIDER` con `ollama` por defecto, `LLM_API_KEY` como override opcional | Detección automática según clave |
| Presupuesto | Tamaño de lote, concurrencia y tope de tiempo que garanticen que el arranque en frío termine | Sin tope |
| Primer arranque sin internet | El pull falla, se activa el fallback, se audita y el sistema llega a `ready` | Fallar el arranque |

### 5. Commits
1. `feat(infra): servicio ollama y descarga del modelo`
   - Archivos: `docker-compose.yml`, `infra/ollama/`.
   - Comprobación: `ollama-init` termina y una segunda ejecución no vuelve a descargar.
2. `feat(llm): ollama como proveedor predeterminado`
   - Archivos: `services/llm-service/`.
   - Comprobación: sin `.env`, `/health` informa `model_ready` y el proveedor `ollama`.
3. `feat(infra): el agente espera al modelo`
   - Archivos: `docker-compose.yml`.
   - Comprobación: el agente no inicia la imputación antes de `model_ready`.
4. `test(cleaning): smoke con --require-llm`
   - Archivos: `scripts/smoke_cleaning_pipeline.py`.
   - Comprobación: falla si no hay registros con `imputation_method=llm`, proveedor, modelo y justificación. Con Ollama detenido activa el fallback y el sistema llega a `ready`.
5. `docs: LLM por defecto y evidencias`
   - Archivos: `README.md` y evidencias.
   - Comprobación: README y evidencias describen el mismo comportamiento.

### 6. Riesgos y criterios de salida
- Peso de la imagen y del modelo en la primera corrida de la cátedra: se documenta en el README.
- Tiempo de imputación sobre CPU (la corrida con LLM tardó 811 s): se mide y se ajusta el presupuesto.
- Salida: desde un clon limpio, sin `.env` ni variables heredadas, `docker compose up --build` y `python scripts/smoke_cleaning_pipeline.py --require-llm` pasan.

### 7. Cambios en otros servicios
Ninguno prevista. Si se elige el ping por cola, cambia `flix_common`.

---

## F2. Artefactos del recomendador persistidos [ ]

**Rama:** `feat/recomendador-warm-start`

### 1. Responsabilidad
Que en el warm start el recomendador cargue índices y perfiles precomputados y no reconstruya TF-IDF, vecinos ni perfiles. La reconstrucción actual se mantiene como respaldo.

### 2. Redes, colas y rutas
Sin cambios de red ni de colas. Volumen Docker nuevo, propio de `recommender-service`.

### 3. Requisitos del enunciado
- §4.B Warm start: servicios operativos en pocos segundos y frontend habilitado desde el primer instante.
- §6.2 Precomputar durante el arranque o en procesos de fondo, nunca dentro de una petición HTTP.
- §10 Rúbrica: latencia mínima y manejo adecuado de cold vs. warm start.

### 4. Decisiones abiertas
| Decisión | Propuesta | Alternativas |
| --- | --- | --- |
| Huella de invalidación | `data_version` más hash de la configuración (hiperparámetros y versión del código) | Solo `data_version` |
| Formato | `npz` o `joblib` con manifiesto y checksum | `pickle` (descartado por riesgo de carga) |
| Escritura | Directorio temporal, `fsync` y `os.replace` | Escritura directa |
| Reseñas nuevas tras un reinicio | Incluir una marca de reseñas persistidas en la huella, o documentar la limitación | Ignorarlas hasta el próximo cold start |

### 5. Commits
1. `feat(recommender): almacén de artefactos versionado`
   - Archivos: `services/recommender-service/`.
   - Comprobación: tests unitarios de escritura atómica, huella y detección de archivos corruptos.
2. `feat(infra): volumen de artefactos`
   - Archivos: `docker-compose.yml`.
   - Comprobación: el volumen existe y sobrevive a `down` sin `-v`.
3. `feat(recommender): carga en arranque con reconstrucción de respaldo`
   - Archivos: `services/recommender-service/`.
   - Comprobación: en cold start construye y persiste. Tras `down` y `up --build` el log confirma la carga sin reconstruir.
4. `test(recommender): warm start y cambio de versión`
   - Archivos: `scripts/`.
   - Comprobación: HTTP 200 inmediato tras el arranque, sin ventana de `recommender_not_ready`. Con otra versión de datos se reconstruye.

### 6. Riesgos y criterios de salida
- Permisos de escritura del volumen y artefactos truncados tras una interrupción.
- Salida: warm start con carga confirmada en logs y recomendaciones disponibles desde el primer momento.

### 7. Cambios en otros servicios
`recommender-service` necesita conocer `data_version` y debe leerlo por la capa de datos. Si hoy no lo expone, se anota como pendiente en `data-reader`.

---

## F3. Estado `ready` coherente con el recomendador [ ]

**Rama:** `feat/estado-ready-coherente`

### 1. Responsabilidad
Que `/api/status`, la interfaz y los endpoints de recomendación representen estados coherentes. El estado global no habilita recomendaciones antes de que el recomendador pueda responder.

### 2. Redes, colas y rutas
Evento `recommender.ready` sobre `system.events`. Si hace falta, una cola durable para `catalog-service` declarada en `definitions.json` y en los permisos de `broker-init`.

### 3. Requisitos del enunciado
- §4.A.3 y §4.A.5 Recomendaciones restringidas hasta la confirmación y habilitación plena automática.
- §4.B Frontend plenamente habilitado desde el primer instante en el warm start.
- §7.6 Estado transitorio informado con claridad.

### 4. Decisiones abiertas
| Decisión | Propuesta | Alternativas |
| --- | --- | --- |
| Condición de `ready` | `ready` global solo con `recommender.ready` recibido | `ready` sin recomendador y `recommender_ready` separado para la interfaz |
| Recomendador caído | Estado visible y recomendaciones deshabilitadas, votos según la decisión anterior | Bloquear todo |
| Entrega del evento | Cola durable en `catalog-service` | Consulta a `/health` del recomendador |

### 5. Commits
1. `fix(catalog): ready exige recomendador operativo`
   - Archivos: `services/catalog-service/`, `libs/flix_common/` si cambia el modelo.
   - Comprobación: el estado no pasa a `ready` hasta recibir `recommender.ready`.
2. `fix(recommender): publicar recommender.ready también en warm start`
   - Archivos: `services/recommender-service/`, `infra/rabbitmq/`.
   - Comprobación: el evento llega aunque `catalog-service` arranque después.
3. `test(estado): coherencia durante el arranque`
   - Archivos: `scripts/`.
   - Comprobación: un sondeo cada 100 ms desde `up` falla si `/api/status` dice `ready` y las recomendaciones responden 503.

### 6. Riesgos y criterios de salida
- Pérdida del evento por arranques en orden distinto.
- Salida: en cold y warm start, el estado, la interfaz y los endpoints son coherentes en toda la ventana de arranque.

### 7. Cambios en otros servicios
`api-gateway` y frontend solo se ajustan si cambia el modelo de `SystemStatusResponse`.

---

## F4. Perfil incremental con `review.persisted` [ ]

**Rama:** `feat/perfil-incremental`

### 1. Responsabilidad
Que una valoración nueva se refleje en las recomendaciones del usuario afectado, sin reentrenamiento global. Si el tiempo no alcanza, se documenta como limitación y no se pone en riesgo F1 a F3.

### 2. Redes, colas y rutas
Consumo de `lifecycle.review.persisted` (emitido por `data-writer`) en una cola durable de `recommender-service`, declarada en `definitions.json` con sus permisos en `broker-init`.

### 3. Requisitos del enunciado
- §3 Coordinación interservicio sin acoplamientos indebidos.
- §6.2 Prohibido recalcular contra todo el catálogo dentro de una petición.
- §7.5 Recomendaciones según el usuario activo y su historial.

### 4. Decisiones abiertas
| Decisión | Propuesta | Alternativas |
| --- | --- | --- |
| Qué se actualiza | Perfil de contenido y lista de películas vistas del usuario | Todo el perfil, incluido el factor latente |
| Componente latente | Se refresca en el próximo reentrenamiento y se documenta | Fold-in del usuario |
| Idempotencia | Deduplicación por `event_id` con ventana acotada | Operación naturalmente idempotente |
| Interacción con F2 | Marca de reseñas persistidas en la huella de artefactos | Descartar artefactos al recibir reseñas |

### 5. Commits
1. `feat(infra): cola del recomendador para review.persisted`
   - Archivos: `infra/rabbitmq/definitions.json`, `infra/rabbitmq/` (permisos).
   - Comprobación: la cola existe sin pasos manuales y `broker-init` sigue idempotente.
2. `feat(recommender): consumidor idempotente de review.persisted`
   - Archivos: `services/recommender-service/`.
   - Comprobación: el mismo evento dos veces produce un único cambio.
3. `test(recommender): la valoración se refleja`
   - Archivos: `scripts/`.
   - Comprobación: tras enviar y persistir una valoración, las recomendaciones del usuario cambian sin reentrenamiento global.

### 6. Riesgos y criterios de salida
- La actualización depende del algoritmo implementado, por lo que se confirma al leer el código.
- Salida: la valoración se refleja o la limitación queda documentada en el README.

### 7. Cambios en otros servicios
Ninguno previsto.

---

## Cierre y entrega

- Ensayo completo en un clon limpio de `main`, usando exclusivamente `docker compose up --build`: cold start, `down` y `up` (warm start), `down -v` y `up`.
- Suite de red (`scripts/verify-network.sh`) en verde, actualizada con `ollama` y las colas nuevas.
- `ruff` en todos los servicios, sin código muerto ni dependencias superfluas.
- README y evidencias consistentes con el comportamiento real.

Estas mejoras aumentan la probabilidad de una nota cercana a 9, pero no la garantizan: la evaluación final depende de la ejecución de la cátedra y de la rúbrica completa.