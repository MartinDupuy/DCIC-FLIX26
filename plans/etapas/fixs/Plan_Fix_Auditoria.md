# Plan de implementación: auditoría consistente ante caídas del agente de limpieza

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Auditoria_Previa.md`.

Hito: que una caída del `cleaning-agent` en cualquier punto de la curación no deje datos modificados o eliminados sin su registro de auditoría, y que el registro de una imputación coincida siempre con el rating guardado.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. **Este plan reabre FIX-R6** (aprobada e implementada en el commit R3 de `Plan_Fix_Revision_Critica.md`: "primero la escritura, después la auditoría"). Sin aprobación explícita de revertirla, no se crea la rama ni se modifica código.

**Rama:** `fix/auditoria-previa` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| La limpieza es **in situ** (se descartó el staging y el `promote`) | `plans/etapas/Plan_E2b_Agente_Limpieza.md` línea 14, `Plan_E3a_Catalogo.md` línea 29 |
| Fase 1: aplica `bulk_update_movies` por lotes y recién después guarda todas las auditorías de películas; igual con reseñas. La auditoría solo se guarda si hay ítems (`if movie_items:`, `if review_items:`) | `services/cleaning-agent/pipeline.py`, fase 1 |
| Fases 2 a 5 (deduplicación, huérfanas, basura, colisiones): primero `repoint_reviews` y `delete_entities`, después `_save_audits_in_batches` | `pipeline.py` |
| Fase 6: primero `bulk_update_reviews` con el rating imputado y después la auditoría del lote | `pipeline.py` |
| El checkpoint de fase (`curation_state.phase`) se escribe al final de cada fase, después de escritura y auditoría | `pipeline.py` |
| `audit_log` tiene índice único `(entity_type, entity_id, anomaly_type)` y el guardado usa `$setOnInsert`: reintentar una auditoría es idempotente y la primera escritura gana | `services/data-writer/main.py` (`ensure_indexes`, `save_audit_batch`) |
| La fase 6 llama al LLM, cuya respuesta no es determinística | `pipeline.py`, `llm_orchestrator.py` |

## El problema, por ventanas de caída

| Orden | Caída entre escritura y auditoría | Qué pasa al reiniciar |
| --- | --- | --- |
| Actual (escribir y luego auditar) | Datos ya normalizados o **eliminados**, sin auditoría | La fase se repite, pero la anomalía ya no se detecta: el registro se pierde para siempre. En las fases 2 a 5 además se pierde el estado "antes" del documento eliminado |
| Propuesto (auditar y luego escribir) | Auditoría guardada, escritura incompleta | La fase se repite (el checkpoint no avanzó), detecta la misma anomalía sobre datos intactos, la auditoría ya existe (`$setOnInsert`) y se aplica la escritura: el sistema se cura solo |

Costo del orden propuesto: si la curación nunca llegara a completarse, `audit_log` podría contener entradas de correcciones no aplicadas. Es justo el argumento de FIX-R6; se acepta porque el reinicio siempre reanuda la misma fase (`restart: unless-stopped`) y repara el desvío.

**Caso especial, fase 6:** con auditoría primero, la reanudación volvería a pedir la inferencia al LLM para una reseña que ya tiene auditoría; la nueva respuesta puede diferir y dejaría el rating guardado distinto del auditado. Por eso hace falta la reutilización de la auditoría existente (FIX-A5).

## Requisitos del enunciado que cubre

- §5.3: auditoría precisa de todas las anomalías diagnosticadas y corregidas, con detalle antes/después.
- §4.A.4 y §4.B: la curación termina sola y no se repite al reiniciar.
- §5 y §6: integridad de los datos y de las relaciones.
- Rúbrica: Agente de limpieza e integración LLM (25%).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-A1 | Orden entre escritura y auditoría | Auditar primero y escribir después, en todas las fases (reabre FIX-R6) | (a) Mantener el orden actual; (b) registro de operación con estado `pending` y `applied` (agrega campo al contrato y un endpoint de confirmación) | Con (a) puede perderse la trazabilidad de §5.3. (b) es correcto pero demasiado para el alcance |
| FIX-A2 | Granularidad | Auditar toda la fase y luego aplicar sus escrituras (el cambio es mover una llamada por fase) | Auditar y aplicar lote por lote (ventana más corta, más reestructuración sobre todo en la fase 1) | Ambas curan al reanudar; la primera toca menos código |
| FIX-A3 | Condición para guardar auditorías | Guardar siempre que haya auditorías, sin condicionarlo a que haya ítems de escritura (era la intención de FIX-R6) | Mantener la condición actual | Evita perder auditorías de anomalías sin cambio de campos |
| FIX-A4 | Reconstrucción del estado "antes" de las fases destructivas | Ninguna adicional: con FIX-A1 el estado "antes" se guarda antes de borrar | Snapshot de documentos eliminados en colección aparte | La auditoría ya conserva `before` |
| FIX-A5 | Fase 6 al reanudar | Antes de llamar al LLM, consultar las auditorías `imputed_rating` y `unresolvable_rating` ya existentes y aplicar su `after.rating` sin nueva inferencia | (a) Aceptar la divergencia y documentarla; (b) fijar temperatura 0 en el proveedor (no garantiza igualdad); (c) mantener el orden escritura y auditoría solo en la fase 6 (reabre la pérdida) | Mantiene coherencia entre auditoría y dato y evita gastar cuota dos veces |

## Commits

### A1. `test(cleaning): reproducir la pérdida de auditoría ante caídas a mitad de fase` [ ]

- **Decisiones que lo condicionan:** FIX-A1.
- **Archivos previstos:** `services/cleaning-agent/tests/test_pipeline.py` (o un archivo nuevo `test_pipeline_crash_recovery.py`).
- **Subtareas**
  - [ ] `FakeDataWriter.save_audit_batch` debe emular `$setOnInsert`: clave `(entity_type, entity_id, anomaly_type)`, devuelve `already_present_count` y no duplica.
  - [ ] Escritor con inyección de fallos: lanza una excepción configurable en la N-ésima llamada de una operación (`save_audit_batch`, `bulk_update_*`, `delete_entities`), conservando el estado del fake para simular el reinicio.
  - [ ] Escenario de reinicio: primera corrida con falla, segunda con el mismo reader y writer, y comparación con las auditorías esperadas, calculadas sobre una copia intacta del dataset de prueba con las mismas reglas.
  - [ ] Tests, uno por fase destructiva o de normalización (1, 2, 3, 4, 5 y 6), marcados `xfail(strict=True)` con el motivo, que demuestran la pérdida con el orden actual.
  - [ ] Reutilizar el patrón de los tests de checkpoint del commit R4.
- **Test de validación:** `python -m pytest -o pythonpath=services/cleaning-agent services/cleaning-agent/tests` queda en verde con los casos nuevos en `xfail` y falla (XPASS estricto) en cuanto un fix los corrija sin quitar la marca.
- **Aprobación del usuario:** [ ] decisión FIX-A1 · [ ] comprobación informada · [ ] mensaje de commit.

### A2. `fix(cleaning): auditar antes de normalizar en la fase 1` [ ]

- **Decisiones que lo condicionan:** FIX-A1, FIX-A2, FIX-A3.
- **Archivos previstos:** `services/cleaning-agent/pipeline.py`, tests de la fase 1.
- **Subtareas**
  - [ ] Fase 1: guardar `movie_audits` y `review_audits` antes de los lotes de `bulk_update_*`.
  - [ ] Cambiar la condición de guardado a `if audits:` (FIX-A3), verificando que `clean_movie` y `clean_review_deterministic` puedan devolver auditorías sin campos a escribir.
  - [ ] Quitar el `xfail` del test de la fase 1.
  - [ ] Verificar que `total_anomalies_audited` (leído de `audit_log`) no cambia.
- **Test de validación**
  - Tests: el del paso A1 para la fase 1 pasa sin `xfail`; test nuevo de orden (`call_order` muestra `save_audit_batch` antes de `bulk_update_movies`); test de auditoría sin ítems.
  - `python scripts/measure_cleaning.py` reproduce la línea base sin cambios (417, 411, 333, 662 y las demás cifras del reporte).
  - `ruff check services/cleaning-agent`.
- **Aprobación del usuario:** [ ] decisiones FIX-A2 y FIX-A3 · [ ] comprobación informada · [ ] mensaje de commit.

### A3. `fix(cleaning): auditar antes de eliminar en las fases 2 a 5` [ ]

- **Decisiones que lo condicionan:** FIX-A1, FIX-A2, FIX-A4.
- **Archivos previstos:** `services/cleaning-agent/pipeline.py`, tests de las fases 2 a 5.
- **Subtareas**
  - [ ] Fase 2: auditar `dup_audits` antes de `repoint_reviews` y de `delete_entities`.
  - [ ] Fases 3, 4 y 5: auditar antes de `delete_entities`.
  - [ ] Quitar los `xfail` de las fases 2 a 5.
  - [ ] Comprobar que `repoint_reviews` y las eliminaciones siguen siendo idempotentes si la fase se repite (reseñas ya reapuntadas, películas ya borradas).
- **Test de validación**
  - Tests: los de A1 para las fases 2 a 5 pasan; test de repetición de la fase 2 con reapuntado hecho y borrado incompleto; el total de películas sobrevivientes y de reseñas no cambia frente a una corrida sin falla.
  - `python scripts/measure_cleaning.py`: 689 duplicados, ≥ 1.491 basura y 19.153 películas sobrevivientes, como en la línea base.
- **Aprobación del usuario:** [ ] decisiones FIX-A2 y FIX-A4 · [ ] comprobación informada · [ ] mensaje de commit.

### A4. `fix(cleaning): imputación reanudable sin divergencia entre rating y auditoría` [ ]

- **Decisiones que lo condicionan:** FIX-A1, FIX-A5.
- **Archivos previstos:** `services/cleaning-agent/pipeline.py` (fase 6), posiblemente `libs/flix_common/src/flix_common/client.py` si el cliente del reader no expone la consulta necesaria de `/audit/details`, tests de la fase 6.
- **Subtareas**
  - [ ] Fase 6: guardar auditoría del lote antes de `bulk_update_reviews`, guardando siempre las auditorías de no resolubles.
  - [ ] Al iniciar la fase, leer las auditorías `imputed_rating` y `unresolvable_rating` existentes (misma consulta que usa `DataLoader.load_imputed_review_ids` del recomendador) y construir el conjunto de reseñas con resultado ya decidido.
  - [ ] Para esas reseñas: aplicar `after.rating` con `bulk_update_reviews` si corresponde y excluirlas del envío al LLM; las no resolubles se saltan.
  - [ ] Quitar el `xfail` de la fase 6.
  - [ ] Si falta un método reutilizable en el cliente del reader, agregarlo en `flix_common` con su test en el mismo commit.
- **Test de validación**
  - Tests: caída después de guardar la auditoría y antes del `bulk_update_reviews`; el reinicio no llama al orquestador para esa reseña (espía sobre `impute_batch`) y el rating final coincide con `after.rating`; caída después de ambos; reseña no resoluble no se reenvía.
  - `python -m pytest libs/flix_common/tests` si se tocó el cliente.
  - Docker, corrida con clave real si el equipo la tiene (de lo contrario con fallback): el total de `imputed_rating` más `unresolvable_rating` de una corrida interrumpida coincide con el de una corrida sin interrupciones.
- **Aprobación del usuario:** [ ] decisión FIX-A5 · [ ] comprobación informada · [ ] mensaje de commit.

### A5. `docs(cleaning): orden de auditoría y escritura, cierre de FIX-R6` [ ]

- **Archivos previstos:** `README.md` (sección del agente de limpieza), `plans/etapas/fixs/Plan_Fix_Revision_Critica.md` (nota en FIX-R6 y R3: reabierta y reemplazada por este plan).
- **Subtareas**
  - [ ] README: explicar el orden "auditar y luego escribir", el checkpoint por fase y por qué la reanudación es idempotente (`$setOnInsert` y detección repetida sobre datos intactos).
  - [ ] README: documentar la limitación conocida (auditorías de correcciones no aplicadas solo si la curación nunca termina).
  - [ ] Plan anterior: anotar que FIX-R6 fue reemplazada y apuntar a este documento.
- **Test de validación:** lectura del equipo; los números citados en el README (689, 1.491, 19.153) coinciden con `scripts/measure_cleaning.py`.
- **Aprobación del usuario:** [ ] texto revisado · [ ] mensaje de commit.

## Validación de la rama con caídas reales (lo corre el equipo)

1. Corrida de referencia sin interrupciones: `docker compose down -v && docker compose up --build`; guardar `curl -s localhost:8080/api/audit/summary` y los recuentos de `scripts/smoke_cleaning_pipeline.py`.
2. Para cada fase N de 1 a 6: repetir con `down -v`, seguir `docker compose logs -f cleaning-agent` y, cuando aparezca "Fase N", ejecutar `docker kill flix-cleaning-agent`. Esperar a que `restart: unless-stopped` lo reinicie y la curación termine.
3. Comparar: el total de anomalías y el desglose por tipo coinciden con la referencia (en la fase 6, comparar la suma de imputadas y no resolubles y no el método, que depende del LLM) y `validate_audit_consistency` pasa.

## Criterio de salida de la rama

- Los tests `xfail` de A1 pasaron a verde sin marca.
- Las seis caídas forzadas terminan con las mismas métricas que la corrida de referencia.
- `scripts/measure_cleaning.py` sin cambios frente a la línea base.
- `ruff` y los tests de `cleaning-agent` y `flix_common` en verde.

## Riesgos

- Revierte una decisión ya implementada (FIX-R6): requiere aprobación explícita y la nota en el plan anterior.
- La fase 6 es la más delicada por la no determinación del LLM; si FIX-A5 se rechaza, queda documentada una divergencia posible tras una caída en esa fase.
- Durante la curación, `/audit` puede mostrar anomalías de la fase en curso antes de que sus datos estén modificados.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno. `data-writer` no cambia: el guardado idempotente de auditorías ya existe.