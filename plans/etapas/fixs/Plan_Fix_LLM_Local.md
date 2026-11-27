# Plan de fix: LLM local sin API key (DCIC-Flix26)

Hito: que `docker compose up --build` funcione de punta a punta sin `.env`, sin `LLM_API_KEY` y con imputación semántica real mediante un LLM, cumpliendo §2 y §5.2 del enunciado.

Este documento solo organiza el trabajo: decisiones, commits, riesgos y comprobaciones. Sigue las reglas de trabajo del plan de microservicios (una rama dedicada, un commit por punto sin squash, merge `--no-ff`, `docker compose up --build` en verde en cada commit, nada hardcodeado, la clave nunca llega al navegador ni a otro servicio que no sea `llm-service`).

Fecha tope de entrega: **08/12/2026 23:59 hs**. Hoy es 27/11/2026.

## Precondición

Este chat no tiene el repositorio. Los nombres de archivos, variables y colas de abajo salen de los planes aprobados y son tentativos. **Antes de F1 hay que subir los archivos reales** de `services/llm-service`, `services/cleaning-agent`, `docker-compose.yml`, `.env.example`, `scripts/verify_network.py` y `libs/flix_common` para contrastar este plan con el código y ajustar rutas y nombres. Si el plan de fixes del 26/11 (evidencia de uso real del LLM, auditoría antes de escribir) ya tiene commits hechos, F7 se reduce a lo que falte.

## Problema

Con el diseño actual la imputación real requiere `LLM_API_KEY` en `.env`. Sin ella, el agente imputa con el clasificador léxico: el sistema arranca, pero no demuestra el uso de un LLM (25% de la rúbrica). El enunciado admite explícitamente un modelo local pequeño (Ollama/SLM) o una API externa, y exige que no haga falta ningún paso manual.

## Alcance

**Cambia:** el proveedor por defecto del LLM (modelo local en un contenedor Ollama del compose), la gestión del ciclo de vida del modelo dentro de `llm-service`, la auditoría de imputaciones (proveedor y modelo por registro) y la documentación.

**No cambia:**
- `cleaning-agent` sigue decidiendo qué casos requieren inferencia y sigue solo en `messaging`.
- El canal de imputación por RabbitMQ (`llm.requests` y su cola de respuesta fija) y la correlación por `event_id`.
- La clave de Gemini, si existe, sigue entrando solo a `llm-service`.
- Las redes: no se agregan redes nuevas (ver D-L3).

## Requisitos del enunciado que cubre

- §2: ningún paso manual; `docker compose up --build` desde un clon limpio, sin `.env`.
- §5.2: LLM o SLM para al menos una tarea semántica que las reglas no resuelven (imputar rating de reseñas con `rating: null`).
- §5.3: la auditoría identifica qué registros imputó el LLM, con justificación.
- §4.A y §4.B: cold start completo y warm start en segundos, sin repetir descarga ni limpieza.
- §3: aislamiento de redes y mínimo privilegio; la infraestructura se declara en el compose.
- §9: README con la integración LLM, requisitos, tiempos y comportamiento ante fallos.

## Decisiones abiertas

Cada una necesita aprobación antes de implementarse.

| # | Decisión | Propuesta | Alternativas |
| --- | --- | --- | --- |
| D-L1 | Proveedor por defecto | Ollama por defecto, sin credenciales. Si `LLM_API_KEY` está definida, `llm-service` usa Gemini. | Solo Ollama (elimina la key del proyecto). Solo Gemini (no cumple §2). Proxy remoto (descartado: token extraíble equivale a una credencial hardcodeada y la evaluación dependería de un servidor propio). |
| D-L2 | Modelo | Se decide con la evaluación de F3, no antes. Se prueban uno o dos candidatos instruct pequeños, verificando en F3 cuáles están vigentes. | Fijar un modelo ahora sin medir. |
| D-L3 | Ubicación de Ollama en la red | Ollama en la red `egress` junto con `llm-service`, sin puertos publicados. El invariante pasa a ser "solo el stack LLM (`llm-service` y `ollama`) tiene `egress`", y `verify_network.py` se actualiza. | Red interna nueva `llm` más `egress` para Ollama (agrega una red, más superficie y más cambios en la suite). Un contenedor de descarga aparte con `egress` (no sirve: el pull lo hace el servidor Ollama). |
| D-L4 | Quién descarga el modelo | `llm-service` lo descarga en segundo plano por la API de Ollama si falta, y reporta el progreso. | Contenedor one-shot `model-init` estilo `broker-init` (un contenedor más, sin progreso fino y con riesgo de bloquear dependientes). |
| D-L5 | Cómo se señaliza el estado del modelo | `llm-service` queda `healthy` al conectarse al broker; `model_ready`, modelo y progreso de descarga van en `details` de `/health`. No consume `llm.requests` hasta tener el modelo listo (los pedidos esperan en la cola durable). Si la descarga falla, responde errores explícitos para que el agente continúe. Opcional: campo `stage` en `cleaning.progress` para mostrar "preparando modelo" en el banner. | Gatear el arranque de todo el stack por la descarga (rompe el catálogo explorable durante la curación). Evento nuevo en `system.events`. |
| D-L6 | Topes de tiempo | Tiempo máximo de descarga, de espera por lote y presupuesto global de imputación en el agente; vencido el presupuesto, las reseñas restantes quedan sin imputar o con `method: fallback`, auditadas, y la curación termina. Valores se calibran con F3 y F9. | Sin topes (riesgo de arranque interminable). |
| D-L7 | Salida del modelo | Salida estructurada con esquema JSON (campo `format` de Ollama), validación estricta (entero 1 a 5 y justificación) y opción de abstención. Verificar en F2 que la versión de Ollama fijada soporta esquemas. | JSON libre con parseo tolerante. |
| D-L8 | Memoria tras la limpieza | `OLLAMA_KEEP_ALIVE` corto para liberar RAM cuando termina la imputación; el warm start no vuelve a cargar el modelo. | Mantener el modelo cargado siempre. |
| D-L9 | Clasificador léxico | Se mantiene solo como último recurso, siempre marcado `method: fallback` en `/audit` y mencionado en el README; nunca cuenta como imputación del LLM en las métricas. | Eliminarlo (el arranque fallaría sin LLM). |
| D-L10 | Criterio de aceptación del modelo | Umbrales a aprobar antes de F3. Propuesta inicial: JSON válido ≥ 98%, acierto dentro de ±1 estrella ≥ 85%, MAE a definir tras ver los datos, y tiempo total de imputación compatible con un cold start razonable. | Elegir "el mejor" sin umbral. |

## Rama y commits

**Rama:** `feat/llm-local` (F1 a F9). La documentación va en `docs/llm-local` (F10), después del merge de la rama funcional.

### F1. `refactor(llm): interfaz de proveedor y GeminiProvider` [ ]
- Interfaz común de proveedor en `llm-service`, con el cliente de Gemini actual movido a `GeminiProvider` sin cambiar su comportamiento.
- Selección por configuración (`LLM_PROVIDER`), con el valor actual como único por ahora.
- Tests unitarios con proveedor falso.
- **Archivos:** módulos de proveedor y configuración en `services/llm-service`, tests, ajuste de imports.
- **Comprobación:** `pytest` y `ruff check` en verde; con `LLM_API_KEY` el comportamiento observable es idéntico al anterior; `docker compose up --build` en verde.

### F2. `feat(llm): OllamaProvider con salida estructurada` [ ]
- Cliente HTTP al servidor Ollama, esquema JSON de salida, validación y manejo de errores y timeouts tipificados.
- Variables no secretas: `LLM_BASE_URL`, `LLM_MODEL`.
- **Archivos:** `OllamaProvider`, esquema de salida compartido con `GeminiProvider`, tests con HTTP simulado (JSON válido, JSON inválido, timeout, modelo ausente).
- **Comprobación:** tests en verde; contra un Ollama local levantado a mano (`docker run`), una reseña de ejemplo devuelve entero 1 a 5 con justificación.

### F3. `test(llm): evaluación offline de modelos locales` [ ]
- Script de evaluación que lee una muestra de reseñas con rating válido directamente de `dataset/reviews.json.gz` (sin Mongo), oculta el rating, infiere con el proveedor y reporta: JSON válido, MAE, acierto exacto y dentro de ±1, matriz de confusión, abstenciones, latencia por reseña y consumo de RAM.
- Usa el mismo prompt y el mismo contrato que producción (importa el código del proveedor, no lo duplica).
- Misma muestra para el candidato de Gemini si el equipo tiene key, solo como referencia, no como verdad.
- **Archivos:** `scripts/eval_llm.py` y una tabla de resultados que se agrega a este plan.
- **Comprobación:** el equipo corre la evaluación con cada candidato y se aprueba el modelo según D-L10. **Puerta de decisión:** si ningún candidato cumple el umbral, se vuelve a conversar la estrategia antes de seguir con F4.

#### Resultados de evaluación offline F3 (`dataset/reviews.json.gz`, muestra estratificada `n=25`, `ollama 0.40.18`)

| Modelo | Proveedor | JSON válido (>=98%) | Acierto exacto | Acierto ±1 (>=85%) | MAE | Latencia | RAM contenedor |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: |
| `qwen2.5:1.5b` | `ollama` | **100.0%** | **60.0%** | **100.0%** | **0.40** | **1.611 s/res** | **2.322 GiB** |
| `llama3.2:1b` | `ollama` | 92.0% | 47.83% | 91.3% | 0.783 | 1.872 s/res | 3.914 GiB |
| `gemini-flash-lite-latest` *(ref.)* | `gemini` | 100.0% | 96.0% | 100.0% | 0.04 | 0.192 s/res | — |

- **Conclusión F3:** `qwen2.5:1.5b` supera ambos umbrales de D-L10 (`100.0%` JSON válido y `100.0%` dentro de ±1 estrella) con menor consumo de RAM (`2.322 GiB`) y menor latencia (`1.611 s/reseña`) que `llama3.2:1b`.

### F4. `feat(infra): servicio ollama y volumen de modelos` [ ]
- Servicio `ollama` con la imagen oficial (tag exacto fijado tras verificar la estable vigente), volumen persistente de modelos, red `egress`, sin puertos publicados, `restart: unless-stopped` y healthcheck con el CLI de la imagen (verificar).
- Variables no secretas de `llm-service` declaradas en el compose, sin dependencia de `.env`.
- Actualización de `scripts/verify_network.py`: `ollama` y `llm-service` son los únicos con `egress`, ningún otro servicio alcanza `ollama`, y Ollama no tiene puertos publicados.
- **Comprobación:** `docker compose up --build` en verde; suite de red en verde con el invariante nuevo; 8080 sigue siendo el único puerto publicado.

### F5. `feat(llm): descarga y readiness del modelo` [ ]
- Tarea en segundo plano en `llm-service`: consulta los modelos locales, descarga el configurado solo si falta, verifica con una inferencia de prueba y expone `model_ready`, modelo y progreso en `/health`.
- El consumo de `llm.requests` arranca recién cuando el modelo está listo; si la descarga falla o vence el tope, responde errores explícitos por la cola de respuesta.
- **Comprobación:**
  - Cold start: `model_ready` pasa de falso a verdadero y el modelo queda en el volumen.
  - Warm start: no descarga de nuevo y `model_ready` es verdadero en segundos.
  - Con Ollama detenido, `llm-service` sigue `healthy` y responde errores, sin caerse.
  - El resto del stack (catálogo, frontend) levanta sin esperar la descarga.

### F6. `feat(llm): selección de proveedor y arranque sin .env` [ ]
- Proveedor por defecto `ollama`; si `LLM_API_KEY` está definida, `gemini`. Interpolación del compose con valor vacío por defecto para que no falle sin `.env`.
- `.env.example` pasa a marcar `LLM_API_KEY` como opcional.
- La clave sigue entrando únicamente a `llm-service` (la suite de red lo verifica).
- **Comprobación:** clon limpio sin `.env`, `docker compose up --build` arranca con proveedor Ollama; con `.env` y key, usa Gemini; `docker compose config` no expone la clave a otros servicios.

### F7. `feat(cleaning): auditoría con proveedor, modelo y topes de espera` [ ]
- Cada imputación se audita con `method` (`llm` o `fallback`), proveedor, modelo y justificación; las métricas macro separan imputaciones por LLM, por fallback y sin imputar.
- El agente respeta los topes de D-L6 y la curación siempre termina.
- `/audit` muestra proveedor y modelo en el detalle (cambio mínimo de frontend).
- **Comprobación:** en cold start, las métricas macro coinciden con el detalle por registro; con Ollama caído, la curación termina con las reseñas pendientes auditadas y sin declararlas como imputadas por el LLM; las métricas no mezclan fallback con LLM.

### F8. `feat(frontend): estado de preparación del modelo` [ ]
- Condicional a D-L5: banner de estado con el paso "preparando modelo" y progreso, usando `stage` en `cleaning.progress` o `details` del status.
- **Comprobación:** durante el cold start el banner refleja la descarga y la imputación; al llegar a `ready` el frontend se desbloquea sin recargar; en warm start no aparece.

### F9. `test(infra): arranque en frío y en caliente sin .env` [ ]
- Ensayo completo en un clon limpio de la rama: sin `.env`, `down -v` y `up` (cold), `down` y `up` (warm), y escenario de Ollama o descarga fallida.
- Medición y registro de tiempos (comando inicial a `ready`) y de RAM, CPU y disco.
- **Comprobación:** el sistema llega a `ready` sin pasos manuales en frío y en caliente; el segundo arranque no descarga ni repite la limpieza; las tres fallas (sin internet, Ollama detenido, modelo corrupto) se informan sin dejar un estado de disponibilidad falso.

### F10. `docs: LLM local en el README` [ ] (rama `docs/llm-local`)
- Requisitos mínimos y recomendados (RAM, disco, conexión en la primera ejecución), tiempos medidos de cold y warm start, cómo cambiar a Gemini con key, comportamiento ante fallos y descripción de la auditoría de imputaciones.
- **Comprobación:** README contrastado punto por punto con §9 del enunciado y con los resultados de F3 y F9.

## Calendario tentativo

| Tramo | Cierre |
| --- | --- |
| F1 a F3 (con puerta de decisión del modelo) | 29/11 |
| F4 a F6 | 01/12 |
| F7 a F9 | 02/12 |
| Merge a `main` y F10 | 03/12 |

Deja margen antes del cierre de E7 (07/12). Si F3 no encuentra un modelo aceptable, la puerta de decisión consume ese margen y conviene resolverla el mismo día.

## Riesgos

- **Calidad del modelo pequeño:** mitigada por F3 y su puerta de decisión.
- **Hardware de los evaluadores:** RAM insuficiente o Docker Desktop con poca memoria asignada; se documenta y se mide en F9.
- **Tiempo de cold start:** descarga más inferencia en CPU sobre varios cientos de reseñas; se acotan lote, concurrencia y presupuesto (D-L6). Ya hubo un arranque de 811 s con el LLM remoto, así que la medición en F9 es obligatoria.
- **Sin internet en la primera ejecución:** no se puede descargar el modelo; el sistema termina con las reseñas auditadas como sin imputar o con fallback, y el README lo advierte.
- **`down -v` borra el volumen de modelos:** el siguiente arranque vuelve a descargar; se documenta.
- **Cambio del invariante de red:** se aprueba en D-L3 y se cubre en la suite antes de F5.
- **Superposición con fixes en curso:** F7 puede solaparse con los fixes de auditoría del 26/11; se resuelve contrastando con el repo antes de empezar.

## Criterios de salida

- Clon limpio de `main`, sin `.env`, `docker compose up --build` llega a `ready` sin pasos manuales, con imputaciones reales hechas por el modelo local.
- `/audit` distingue imputaciones por LLM (con proveedor y modelo), por fallback y sin imputar.
- Warm start en segundos, sin nueva descarga ni repetición de la limpieza.
- Suite de red en verde con la topología final.
- Con la key definida el sistema usa Gemini sin otros cambios.
- La clave nunca aparece fuera de `llm-service`, ni en el bundle del frontend, ni en el historial del repositorio.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- `libs/flix_common`: campos de proveedor y modelo en el contrato de imputación y en los registros de auditoría; campo opcional `stage` en `cleaning.progress` (D-L5).
- `cleaning-agent`: topes de espera y presupuesto (F7).
- `catalog-service` y `api-gateway`: exponer `details` del LLM en el estado si D-L5 lo aprueba.
- `frontend`: detalle de `/audit` y banner de estado (F7 y F8).
- E6a y E6b (traducción y chat): usarán la misma abstracción de proveedor; con Ollama por defecto funcionan sin key, con menor calidad que Gemini, y el README debe aclararlo.
- E7: sumar el escenario sin `.env` al ensayo final y la actualización del README.