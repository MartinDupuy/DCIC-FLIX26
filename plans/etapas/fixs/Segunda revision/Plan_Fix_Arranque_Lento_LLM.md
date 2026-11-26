# Plan de implementación: arranque en frío lento con LLM (hallazgo 2.2)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Arranque_Lento_LLM.md`.

Hito: reducir el tiempo de la fase de imputación con la clave activa y dejar documentado el tiempo esperado y el procedimiento para observarlo, sin comprometer el corte automático hacia el fallback léxico.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**. Este es el plan de menor prioridad del paquete: la parte de documentación es obligatoria; la de concurrencia depende de los límites de la clave del equipo.

**Rama:** `fix/llm-concurrencia` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| La corrida B de `docs/evidencia/arranque.md` tardó 811,53 s (unos 13,5 minutos) con clave, frente a 56,84 s en fallback; imputó 2.130 reseñas por el LLM | `docs/evidencia/arranque.md` |
| 2.130 reseñas en lotes de 20 son unos 107 lotes; 811,53 s dan unos 7,6 s por lote en serie | cuenta sobre el dato anterior |
| `llm-service` consume con `prefetch_count=1` | `services/llm-service/consumer.py` |
| El orquestador del agente espera la respuesta de cada lote antes de enviar el siguiente (plazo por lote `LLM_BATCH_TIMEOUT`, 45 s por defecto) y corta hacia el fallback tras 2 timeouts consecutivos o un error no reintentable | `services/cleaning-agent/llm_orchestrator.py`, `Plan_Fix_Revision_Critica.md` (R1) |
| `max_tokens` por lote se calcula como `batch_size * 120 + 512`, con tope de 8.192 | `services/llm-service/provider.py` |
| `smoke_status_flow.py --observe` ya acepta `--timeout` (120 s por defecto); la nota de la evidencia es un tema de procedimiento, no de código | `scripts/smoke_status_flow.py` |
| Durante la curación el frontend permite explorar el catálogo y muestra el progreso; las valoraciones y recomendaciones quedan bloqueadas | §4.A.3 del enunciado, E3b |

El enunciado no fija un tiempo máximo de arranque en frío, pero los docentes ejecutan `docker compose up --build` y esperan hasta `ready`: 13,5 minutos con la clave puesta es el peor caso que van a vivir si la usan.

## Requisitos del enunciado que cubre

- §2 Un único comando, sin pasos manuales, y evaluación por parte de la cátedra.
- §4.A Arranque en frío con feedback claro en el frontend durante el saneamiento.
- §5.2 Integración del LLM para la imputación.
- Rúbrica: Orquestación y redes (20%), Agente de limpieza e integración LLM (25%).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| AL-1 | Estrategia | Concurrencia acotada de lotes: el orquestador mantiene N lotes en vuelo (por ejemplo 4, por variable de entorno) y `llm-service` sube `prefetch_count` a N con un semáforo en el proveedor. Estimación: de 13,5 a unos 3,5 minutos. Se complementa con la documentación del tiempo esperado | (b) Lotes más grandes (40 o 50): el tope de `max_tokens` lo soporta, pero aumenta el riesgo de salida truncada o inválida. (c) Solo documentar los 13,5 minutos. (d) Dejar la fase LLM en segundo plano y declarar `ready` tras las reglas: las notas imputadas alimentan al recomendador, así que obligaría a reindexar y rompe la lógica de §4.A.4; se descarta | (a) reduce el tiempo sin tocar el contrato. Depende del límite de solicitudes por minuto de la clave: se mide antes de decidir. (c) es el piso aceptable si la clave no soporta concurrencia |
| AL-2 | Corte con concurrencia | Redefinir "2 timeouts consecutivos" como "2 lotes seguidos, en orden de envío, sin respuesta dentro del plazo", y cancelar los lotes en vuelo al cortar. Los errores no reintentables (`MISSING_API_KEY`, `INVALID_API_KEY`, `MODEL_NOT_FOUND`) cortan de inmediato como hoy | Mantener la definición actual: con lotes simultáneos deja de ser inequívoca | Sin esta decisión el corte del LLM caído, que la evidencia D1 validó, podría degradarse |
| AL-3 | Procedimiento y evidencia | Documentar en el README el tiempo esperado con y sin clave y el uso de `--timeout` en la observación; registrar una corrida B2 en `docs/evidencia/arranque.md` con el nuevo tiempo | Sin documentación nueva | Evita que un docente interprete la espera como un cuelgue |

## Commits

### AL1. `feat(llm): consumo concurrente acotado de lotes`
- **Rama:** `fix/llm-concurrencia`
- **Archivos previstos:** `services/llm-service/consumer.py`, `services/llm-service/provider.py` (semáforo), `docker-compose.yml` (variable de concurrencia), `services/llm-service/tests/test_consumer.py`.
- **Comprobación:** tests: con concurrencia N, no hay más de N llamadas simultáneas al proveedor y cada respuesta conserva su `event_id`; el reintento ante límite de tasa (a verificar en `provider.py` antes de implementar) sigue funcionando. `/health` sin cambios.

### AL2. `feat(cleaning): lotes de imputación concurrentes con corte consistente`
- **Archivos previstos:** `services/cleaning-agent/llm_orchestrator.py`, `services/cleaning-agent/tests/test_llm_orchestrator.py`, `services/cleaning-agent/tests/test_pipeline_crash_recovery.py` si interviene.
- **Comprobación:** tests: respuestas desordenadas se correlacionan bien; el corte de AL-2 activa el fallback una sola vez; los lotes pendientes tras un reinicio se reanudan sin duplicar auditorías; el progreso informado crece de forma monótona. Con Docker y clave (equipo): `down -v`, `up --build`, `smoke_cleaning_pipeline.py --require-llm` en verde, 0 respuestas con error de límite de tasa y el tiempo de curación medido.

### AL3. `docs(evidencia): tiempos esperados y procedimiento de observación`
- **Archivos previstos:** `README.md`, `docs/evidencia/arranque.md` (corrida B2).
- **Comprobación:** el texto indica el tiempo con y sin clave y el comando `smoke_status_flow.py --observe --timeout <segundos>` apto para el caso con clave.

## Riesgos y criterios de salida

- Límite de solicitudes por minuto: con una clave de nivel gratuito la concurrencia puede producir errores de límite de tasa y empeorar el tiempo. Se mide con N creciente antes de fijar el valor por defecto; si no mejora, se cierra solo AL3.
- AL2 toca el orquestador que ya pasó una validación específica (corrida D1). Por eso exige repetir D1 (`stop llm-service` antes de curar) sobre la rama.
- **Criterio de salida:** con clave, la curación completa baja a un tiempo del orden de minutos medido en una corrida real; con el LLM caído, la curación sigue terminando en un tiempo acotado como en D1; el README declara ambos tiempos.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno. `LLM_API_KEY` sigue entrando solo a `llm-service` y la concurrencia no cambia redes ni permisos del broker.