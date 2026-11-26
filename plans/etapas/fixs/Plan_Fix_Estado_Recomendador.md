# Plan de implementación: estado del recomendador en el ciclo de vida

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Estado_Recomendador.md`.

Hito: que el sistema pase a `ready` solo cuando el recomendador terminó de indexar, tanto en arranque en frío como en el segundo arranque, y que ningún reinicio aislado deje el estado trabado.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. No se crea la rama ni se modifica código hasta aprobarlas, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`.

**Rama:** `fix/estado-recomendador` (sale de `main`; un commit por punto, sin squash; merge `--no-ff` solo al cerrar E1 a E4).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| `catalog-service` arranca con `RECOMMENDER_REQUIRED: "false"` | `docker-compose.yml` (servicio `catalog-service`) |
| El default del código también es `false` | `services/catalog-service/state_machine.py`, `os.getenv("RECOMMENDER_REQUIRED", "false")` |
| Con `false`, `on_data_ready()` y `reconcile_from_curation()` pasan a `READY` y fijan `recommender_ready=True` sin esperar al recomendador | `state_machine.py` |
| El flag era transitorio: E3b-P7 lo creó "durante E3b y E4" y `Plan_Fix_Revision_Critica` anotó "poner `RECOMMENDER_REQUIRED` en `true` al integrarse E5". Nunca se revirtió | `plans/etapas/Plan_E3b_Auditoria.md`, `plans/etapas/fixs/Plan_Fix_Revision_Critica.md` |
| `user-service` habilita votos solo si `phase == ready` (consulta `/status` del catálogo) | `services/user-service/main.py`, `get_system_phase` |
| El frontend habilita recomendaciones con `recommender_ready` | `frontend/src/pages/Catalogo.tsx`, `DetallePelicula.tsx` |
| El recomendador publica `recommender.ready` solo al terminar de indexar, nunca de forma periódica | `services/recommender-service/state.py`, `publisher.py` |
| El estado del catálogo es monótono: `on_cleaning_progress` ignora retrocesos | `state_machine.py` |

**Consecuencia hoy:** al terminar la curación, votos y recomendaciones quedan habilitados mientras el recomendador todavía construye índices. Un pedido de recomendaciones en esa ventana recibe `503 recommender_not_ready`. Contradice §4.A.3 a §4.A.5 del enunciado.

**Riesgo al corregirlo:** con el flag en `true`, si `catalog-service` reinicia solo mientras el recomendador ya está `ready`, `reconcile_from_curation` lo deja en `indexing` y nadie vuelve a emitir `recommender.ready`. Hay que resolverlo en el mismo fix (E2); por eso E1 no se mergea sin E2.

## Requisitos del enunciado que cubre

- §4.A.3: recomendaciones deshabilitadas y valoraciones pausadas hasta el saneamiento completo y la indexación.
- §4.A.4 y §4.A.5: el recomendador confirma su operatividad y recién entonces el frontend desbloquea todo, sin recargar.
- §4.B: en el segundo arranque, el sistema vuelve a `ready` en pocos segundos.
- Rúbrica: Orquestación y redes (20%), Calidad y consistencia del código (5%).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-E1 | Qué hacer con `RECOMMENDER_REQUIRED` | Eliminar la variable del compose, del código y de los tests: el recomendador es siempre requisito de `ready` | (a) Dejar el flag con default `true` y quitarlo del compose (menos cambios, deja una rama muerta); (b) mantener `false` | Con (b) persiste el incumplimiento de §4.A. Con (a) queda código muerto que penaliza en calidad (5%) |
| FIX-E2 | Cómo reconcilia el catálogo el estado del recomendador | Sonda HTTP a `http://recommender-service:8000/health` (`details.status == "ready"`) al arrancar y, de respaldo, cada 3 s mientras la fase sea `indexing`; sin `depends_on` nuevo | (a) Solo al arrancar; (b) el recomendador reemite `recommender.ready` periódicamente (acopla ciclos y agrega tráfico); (c) persistir el estado en Mongo vía `data-writer` (complejo para este alcance) | Evita el estado trabado tras reinicio aislado del catálogo; §4.B |
| FIX-E3 | Reinicio aislado del recomendador con el sistema ya `ready` | No cubrirlo: el estado sigue monótono, el recomendador responde `503 recommender_not_ready` unos ~8 s y se documenta | Mantener el sondeo siempre activo y degradar `recommender_ready` a `false` mientras el recomendador no esté `ready` (la fase no cambia). Costo: sondeo permanente y flag no monótono | Caso improbable en la evaluación; la alternativa es más fiel al estado real si se quiere cerrar el hueco |
| FIX-E4 | Eventos fuera de orden | `on_recommender_ready` no pasa a `READY` si la curación no está completa: marca `recommender_ready=True` y lo aplica cuando se confirme la curación | Confiar en el orden causal del flujo (el recomendador solo indexa tras `data.ready`) | Robustez por unas 10 líneas y 2 tests; sin efecto visible en el flujo normal |
| FIX-E5 | Warm start con el recomendador reconstruyendo ~8,4 s (README) | Aceptar y documentar: la fase pasa por `indexing` unos segundos y el banner lo informa con honestidad; se mide en la validación de arranque | Persistir artefactos del recomendador en volumen (complejidad alta, ver P2.2 del review) | §4.B pide "pocos segundos"; el frontend no queda habilitado "desde el primer instante" durante esa ventana |

## Commits

### E1. `fix(catalog): el recomendador es requisito del estado ready` [ ]

- **Decisiones que lo condicionan:** FIX-E1, FIX-E4.
- **Archivos previstos:** `services/catalog-service/state_machine.py`, `docker-compose.yml`, `services/catalog-service/tests/test_state_machine.py`, `test_lifecycle_consumer.py`, `test_catalog.py` (los que construyen `CatalogStateMachine(recommender_required=...)`).
- **Subtareas**
  - [ ] Listar todos los usos: `grep -rn "recommender_required\|RECOMMENDER_REQUIRED" services libs scripts README.md`.
  - [ ] `state_machine.py`: quitar el parámetro del constructor y la lectura de entorno.
  - [ ] `reconcile_from_curation` y `on_data_ready`: pasar siempre a `INDEXING` con el detalle "Datos listos. Indexando modelo de recomendaciones", sin tocar `recommender_ready`.
  - [ ] Si se aprueba FIX-E4: `on_recommender_ready` solo pasa a `READY` con `curation_completed`; si llega antes, guarda `recommender_ready=True` y `on_data_ready`, `on_cleaning_done` y `reconcile_from_curation` pasan a `READY` al encontrarlo ya activo.
  - [ ] `docker-compose.yml`: quitar `environment: RECOMMENDER_REQUIRED` de `catalog-service`.
  - [ ] Reescribir los tests que asumían `recommender_required=False`.
  - [ ] No tocar `Plan_E3b_Auditoria.md` (documento histórico de decisiones).
- **Test de validación**
  - Tests nuevos: `test_data_ready_leaves_indexing_until_recommender_ready`, `test_reconcile_completed_curation_stays_indexing`, `test_recommender_ready_after_data_ready_reaches_ready` y, si se aprueba FIX-E4, `test_recommender_ready_before_curation_does_not_skip_to_ready` y `test_data_ready_after_early_recommender_ready_reaches_ready`.
  - Comandos: `python -m pytest -o pythonpath=services/catalog-service services/catalog-service/tests`, `ruff check services/catalog-service`, `docker compose config -q`.
  - Docker (lo corre el equipo): `docker compose down -v && docker compose up --build -d`; mientras corre, `curl -s localhost:8080/api/status` cada segundo. Se espera la secuencia `cleaning`, `indexing` con `recommender_ready:false`, `ready` con `recommender_ready:true`.
- **Aprobación del usuario:** [ ] decisiones FIX-E1 y FIX-E4 · [ ] comprobación informada · [ ] mensaje de commit.

### E2. `feat(catalog): reconciliar el estado del recomendador por sondeo` [ ]

- **Decisiones que lo condicionan:** FIX-E2, FIX-E3.
- **Archivos previstos:** `services/catalog-service/recommender_probe.py` (nuevo), `services/catalog-service/main.py` (lifespan), `services/catalog-service/tests/test_recommender_probe.py` (nuevo).
- **Subtareas**
  - [ ] `recommender_probe.py`: constante `RECOMMENDER_URL` desde entorno con default `http://recommender-service:8000` (mismo patrón que `DATA_READER_URL`).
  - [ ] `fetch_recommender_ready(url, timeout)`: `urllib` como `check_reader`, devuelve `True` solo si `details.status == "ready"`; cualquier error de red o de formato devuelve `False`.
  - [ ] `watch_recommender(state_machine, fetch, interval_s)`: mientras la fase sea `INDEXING` y `recommender_ready` sea falso, sondea fuera del event loop (`asyncio.to_thread`); si responde `ready`, llama `state_machine.on_recommender_ready()` y termina. El primer sondeo es inmediato.
  - [ ] `main.py`: lanzar la tarea en el lifespan después del reconcile y del consumidor, y cancelarla en el shutdown.
  - [ ] `fetch` e `interval_s` inyectables para probar sin red ni esperas reales.
  - [ ] `/health` y `depends_on` del catálogo no cambian (el catálogo no depende del recomendador para arrancar).
  - [ ] Si se elige la alternativa de FIX-E3, el sondeo no termina en `ready` y actualiza `recommender_ready` en ambos sentidos.
- **Test de validación**
  - Tests nuevos: recomendador `ready` al arrancar deja `READY`; recomendador inalcanzable deja `INDEXING` sin excepción; estado `building` deja `INDEXING`; pasa a `ready` en el tercer sondeo y entonces `READY`; la tarea termina tras `READY` (sin tareas colgadas); cancelación limpia en el shutdown.
  - Comandos: `python -m pytest -o pythonpath=services/catalog-service services/catalog-service/tests`, `ruff check services/catalog-service`.
  - Docker: con el sistema `ready`, `docker compose restart catalog-service`; `/api/status` vuelve a `ready` en unos segundos sin reiniciar el recomendador (comparar `docker compose ps` y los logs del recomendador). Repetir con `docker compose restart recommender-service` y observar el comportamiento documentado en FIX-E3.
  - Suite de red: `scripts/verify-network.sh` sigue en verde (no se agregan redes).
- **Aprobación del usuario:** [ ] decisiones FIX-E2 y FIX-E3 · [ ] comprobación informada · [ ] mensaje de commit.

### E3. `test(infra): invariantes del estado en el smoke de ciclo de vida` [ ]

- **Archivos previstos:** `scripts/smoke_status_flow.py` (modo de observación), test de la función pura de invariantes siguiendo el patrón de `services/cleaning-agent/tests/test_audit_consistency.py`.
- **Subtareas**
  - [ ] Función pura `validate_status_sequence(samples)` que devuelva la lista de violaciones. Invariantes: (I1) nunca `phase == ready` con `recommender_ready == false`; (I2) las fases observadas respetan el orden `cleaning`, `indexing`, `ready`; (I3) `progress` no retrocede.
  - [ ] Modo `--observe`: muestrea `/api/status` cada 0,5 s hasta `ready` o tiempo máximo, registra cada transición con su marca de tiempo e imprime el tiempo hasta `ready`.
  - [ ] Al primer `ready`, pedir recomendaciones de un usuario por el gateway (verificar la ruta en `services/api-gateway/main.py`) y exigir 200, no 503.
  - [ ] Código de salida distinto de cero ante cualquier violación.
  - [ ] Actualizar el docstring del script (hoy dice `scripts/test_status_flow.py`).
- **Test de validación**
  - Tests unitarios de la función pura con secuencias válidas e inválidas.
  - Docker: `down -v` y `up`, correr el modo `--observe` en paralelo (cold start); luego `down` y `up` sin `-v` (warm start). Ambos con salida 0 y los tiempos informados.
- **Aprobación del usuario:** [ ] comprobación informada (cold y warm) · [ ] mensaje de commit.

### E4. `docs(readme): estado transitorio del recomendador y warm start` [ ]

- **Decisión que lo condiciona:** FIX-E5.
- **Archivos previstos:** `README.md`, `plans/etapas/fixs/Plan_Fix_Revision_Critica.md` (marcar cerrada la nota sobre `RECOMMENDER_REQUIRED`).
- **Subtareas**
  - [ ] README: describir las tres fases y qué bloquea cada una (recomendaciones, valoraciones), con los tiempos medidos en E3.
  - [ ] README: documentar el comportamiento ante reinicio aislado del recomendador (según FIX-E3).
  - [ ] Verificar que el README no mencione el flag eliminado.
- **Test de validación:** `grep -rn "RECOMMENDER_REQUIRED" . --include=* -I | grep -v "^./plans/"` no devuelve resultados; revisión de lectura del equipo.
- **Aprobación del usuario:** [ ] texto revisado · [ ] mensaje de commit.

## Criterio de salida de la rama

1. Clon limpio de la rama: `docker compose up --build` levanta todo sin pasos manuales.
2. Cold start: el modo `--observe` termina con salida 0 y la secuencia `cleaning`, `indexing`, `ready`.
3. Warm start: vuelve a `ready` en segundos con los tiempos registrados.
4. `docker compose restart catalog-service` no deja el estado trabado.
5. `ruff` y los tests de `catalog-service` en verde; `scripts/verify-network.sh` en verde.

## Riesgos

- E1 sin E2 deja el hueco del reinicio aislado: no mergear E1 por separado.
- Durante el reinicio del catálogo hay una ventana corta en `indexing` en la que `user-service` rechaza votos (503 con mensaje claro).
- El banner de `indexing` aparece unos segundos también en el warm start (FIX-E5).

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- `frontend`: comprobar a mano cómo se ve una recomendación pedida en el instante en que el recomendador reinicia solo (503). Si el aspecto es malo, se abre un fix de frontend aparte.
- Plan de validación de arranque: usa el modo `--observe` de E3 en las corridas A a D.