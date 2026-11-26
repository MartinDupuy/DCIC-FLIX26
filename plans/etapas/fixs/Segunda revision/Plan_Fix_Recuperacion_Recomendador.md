# Plan de implementación: recuperación del recomendador tras `FAILED` (hallazgo 2.3)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Recuperacion_Recomendador.md`.

Hito: que ninguna falla transitoria de carga o de indexación deje al sistema en `indexing` de forma permanente, sin pasos manuales.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**.

**Rama:** `fix/recomendador-recuperacion` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| Agotados los `max_retries` (3 intentos, espera de 0,1 s y 0,2 s) pasa a `FAILED` y devuelve `False` sin publicar evento ni programar nuevos intentos | `services/recommender-service/state.py`, `trigger_indexing` |
| Los reintentos son casi inmediatos: una caída de `data-reader` de pocos segundos los consume todos | `state.py` |
| El disparo llega por `lifecycle.data.ready` y el consumidor lo confirma con `message.process()`, así que el mensaje no se reentrega | `consumer.py`, `run` |
| En warm start, si `get_curation_state` falla, el chequeo inicial solo registra un aviso y queda en `waiting` | `main.py`, `check_curation_on_startup` |
| `catalog-service` sondea `/health` cada 3 s mientras la fase es `INDEXING` y espera `details.status == "ready"`; con `FAILED` queda sondeando sin límite | `catalog-service/recommender_probe.py` |
| El recomendador es requisito permanente de `ready` (cerrado en `fix/estado-recomendador`) | `Plan_Fix_Estado_Recomendador.md` |
| Precedente en el repo: `cleaning-agent` reintenta con backoff y termina el proceso para que `restart: unless-stopped` lo reinicie (R4 de `Plan_Fix_Revision_Critica.md`) | `cleaning-agent/main.py` |

**Consecuencia hoy:** una falla transitoria durante la indexación deja las recomendaciones y los votos bloqueados hasta que alguien reinicie a mano el contenedor, lo que contradice §2 (sin pasos manuales) y §4.A.4 y §4.A.5.

## Requisitos del enunciado que cubre

- §2: ningún paso manual para llegar a un sistema operativo.
- §4.A.4 y §4.A.5: el recomendador confirma su operatividad y recién entonces el frontend desbloquea todo.
- §4.B: en el segundo arranque el recomendador vuelve a estar operativo en segundos.
- Rúbrica: Orquestación y redes en Docker (20%), Motor de recomendaciones (25%, manejo de arranque).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| RC-1 | Mecanismo de recuperación | Reintento en proceso con backoff exponencial acotado (por ejemplo 5 s, 10 s, 20 s, 40 s, 60 s) mientras el estado sea `FAILED`. Agotado un tope total de intentos, el proceso termina con código distinto de cero y `restart: unless-stopped` lo relanza; el nuevo proceso entra por el camino de warm start. Mismo patrón que `cleaning-agent` | (b) Solo terminar el proceso: más simple, depende por completo de Docker. (c) Reintentar para siempre sin salir: nunca libera memoria ni reinicia un proceso en mal estado | Cumple §2 y §4.B sin contrato nuevo. Mejora orquestación y manejo de arranque |
| RC-2 | Visibilidad del estado fallido | `/health` del recomendador informa `status: "failed"`, el número de intentos y el último error truncado; sin cambios en `SystemStatusResponse`. El frontend sigue mostrando `indexing`, que es cierto mientras se recupera | (b) Evento `recommender.failed` y campo nuevo en `/api/status` para mostrar un aviso de error en el banner: toca contratos de `flix_common`, catálogo, gateway y frontend. (c) Solo logs | Con (a) el diagnóstico queda en `/health` y logs. (b) agrega superficie y tiempo; solo conviene si se quiere mostrar la falla a los docentes |
| RC-3 | Dónde vive la supervisión | Un método `supervise_recovery()` en `RecommenderState` lanzado como tarea desde el `lifespan`, que observa el estado y relanza `trigger_indexing`. El consumidor no cambia | (b) Que el consumidor deje el mensaje sin confirmar y lo reentregue: mezcla responsabilidades y depende de la cola | Mantiene el consumidor simple y el estado como única fuente de verdad |
| RC-4 | Chequeo inicial de curación | Reintentar `get_curation_state` con backoff mientras `data-reader` no responda, en lugar de rendirse tras un solo aviso | Mantener un solo intento y confiar en que `lifecycle.data.ready` llegue (llega en el warm start, pero es una dependencia implícita) | Cierra el hueco hermano de 2.3 con pocas líneas |

## Commits

### RC1. `fix(recommender): reintento con backoff y salida controlada tras fallo`
- **Rama:** `fix/recomendador-recuperacion`
- **Requisitos:** §2, §4.A.4, §4.B.
- **Archivos previstos:** `services/recommender-service/state.py`, `services/recommender-service/main.py`, `services/recommender-service/tests/test_lifecycle.py`, `services/recommender-service/tests/test_recommender_health.py`.
- **Alcance:** backoff configurable por variables de entorno con valores por defecto, supervisión de RC-3, salida del proceso tras el tope, `/health` con el detalle de RC-2.
- **Comprobación:**
  - Tests unitarios: un loader que falla N veces y luego responde termina en `READY` y publica `recommender.ready` una sola vez; un loader que nunca responde termina el proceso tras el tope; con la concurrencia de `trigger_indexing` el candado sigue impidiendo dos construcciones simultáneas.
  - `ruff check` sin errores.
  - Con Docker (equipo): `docker compose up -d`, esperar `ready`, luego `docker compose stop data-reader`, `docker compose restart recommender-service`, esperar a que quede reintentando (`/health` en `failed`), `docker compose start data-reader` y confirmar que vuelve a `ready` sin otro comando y que `/api/users/usr_0001/recommendations` responde 200.

### RC2. `fix(recommender): reintento del chequeo inicial de curación`
- **Archivos previstos:** `services/recommender-service/main.py`, `services/recommender-service/tests/test_lifecycle.py`.
- **Comprobación:** test con un `DataReaderClient` que falla dos veces antes de devolver `completed: true`; el recomendador dispara el warm start. Con Docker: segundo arranque con `data-reader` demorado, el recomendador espera y arranca.

### RC3. `docs(evidencia): corrida de recuperación del recomendador`
- **Archivos previstos:** `docs/evidencia/arranque.md` (nueva fila D5 en la tabla de tolerancia a caídas), `README.md` (una línea en la sección de ciclo de vida).
- **Comprobación:** la corrida de RC1 con Docker queda registrada con tiempos reales informados por el equipo.

## Riesgos y criterios de salida

- Un tope demasiado bajo puede reiniciar el contenedor en un bucle durante una caída larga de `data-reader`. Se mitiga con un tope generoso y con el hecho de que `restart: unless-stopped` reinicia con su propio espaciado.
- Reiniciar el proceso vuelve a cargar y reindexar (unos 10 s medidos en el segundo arranque); es aceptable.
- **Criterio de salida:** ninguna combinación de caída de `data-reader` o de `rabbitmq` durante la indexación deja el estado trabado en `indexing`; la recuperación no requiere comandos manuales.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- `catalog-service`: el sondeo de `recommender_probe.py` ya reconcilia al ver `ready`; no requiere cambios con RC-2 (a).
- `frontend`: ninguno con RC-2 (a). Con la alternativa (b) habría que agregar un texto de error en `BannerCuracion.tsx`.