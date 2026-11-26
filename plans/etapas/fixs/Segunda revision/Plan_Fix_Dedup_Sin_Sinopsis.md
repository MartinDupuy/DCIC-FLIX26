# Plan de implementación: deduplicación exigente sin sinopsis (hallazgo 1.4)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Dedup_Sin_Sinopsis.md`.

Hito: que el agente de limpieza no fusione películas distintas solo por compartir título y año cuando no hay sinopsis con la que compararlas.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**.

**Rama:** `fix/dedup-sin-sinopsis` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| Se agrupa por (título normalizado en minúsculas, año); sin título o sin año válido no se deduplica | `services/cleaning-agent/rules/deduplication.py`, `deduplicate_movies` |
| Dentro de cada grupo se agrupa por sinopsis normalizada (`plot` o `fullplot`) | `deduplication.py` |
| Si ninguna película del grupo tiene sinopsis (`len(plot_clusters) == 0`), todas se fusionan en un solo clúster | `deduplication.py` |
| Si hay una sola sinopsis distinta (`len(plot_clusters) == 1`), se le suman todas las películas sin sinopsis | `deduplication.py` |
| No se compara director, reparto ni identificadores externos | `deduplication.py` |
| `_movie_score` ya lee `imdb` (`votes`, `rating`); el identificador `imdb.id` se conserva en el dataset (`Plan_Fix_Revision_Critica.md`) | `deduplication.py`, plan previo |
| `Plan_Fix_Revision_Externa.md` midió que en el dataset provisto ningún grupo (título, año) carece de sinopsis | plan previo |

**Alcance real:** con el dataset provisto el comportamiento permisivo no se activa. Es un riesgo latente ante datos distintos, como los que podría usar la cátedra al evaluar. El primer commit lo vuelve a medir y deja la cifra como evidencia, para que el fix no se justifique con una premisa sin verificar.

## Requisitos del enunciado que cubre

- §5.1 Detectar y deduplicar películas redundantes sin romper la integridad.
- §5 y §6 Integridad referencial: las reseñas se reapuntan al canónico y no deben quedar huérfanas ni mezclarse entre películas distintas.
- Rúbrica: Agente de limpieza (25%), casos borde.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| DD-1 | Evidencia mínima para fusionar sin sinopsis | Fusionar solo si, además de título y año, coincide al menos uno de: `imdb.id` presente e igual, o conjunto de directores normalizado no vacío e igual. Si no hay forma de comparar, no se fusiona | (b) Nunca fusionar películas sin sinopsis: la más conservadora, puede dejar duplicados reales. (c) Exigir directores y reparto: casi nunca fusiona. (d) Dejarlo y documentarlo | (a) mantiene la deduplicación útil y elimina el falso positivo. Si algún dato se pierde, queda un duplicado sin fusionar, que es un error recuperable; fusionar mal no lo es |
| DD-2 | Qué hacer con las sin sinopsis cuando hay un único clúster con sinopsis | Cada película sin sinopsis se suma al clúster solo si pasa la misma verificación de DD-1 contra la canónica; las que no pasan quedan como películas propias | Sumarlas siempre, como hoy | Coherencia con DD-1 |
| DD-3 | Registro de lo no fusionado | Un conteo en `scripts/measure_cleaning.py` (grupos con candidatas a fusión descartadas por falta de evidencia) y un log del agente; sin tipo nuevo de anomalía | Tipo nuevo de auditoría `POSSIBLE_DUPLICATE`: toca contrato de `flix_common`, taxonomía de `/audit` y frontend | Sin tipo nuevo no cambia `/audit` ni el contrato; con el tipo nuevo habría que replicar el trabajo de `Plan_Fix_Taxonomia_Auditoria.md` |

## Commits

### DD1. `test(cleaning): casos sin sinopsis y medición de impacto`
- **Rama:** `fix/dedup-sin-sinopsis`
- **Archivos previstos:** `services/cleaning-agent/tests/test_deduplication_integrity.py`, `scripts/measure_cleaning.py`.
- **Alcance:** tests que reproducen el comportamiento actual con dos películas distintas del mismo título y año sin sinopsis (hoy se fusionan) y con un clúster único más una película sin sinopsis; el script informa cuántos grupos del dataset real caen en cada caso.
- **Comprobación:** `python scripts/measure_cleaning.py` sobre `dataset/` imprime la cifra; los tests nuevos quedan marcados como esperados a fallar o se agregan junto con el fix en el mismo commit si el equipo prefiere no dejar tests rojos. `ruff check`.

### DD2. `fix(cleaning): evidencia mínima para fusionar películas sin sinopsis`
- **Archivos previstos:** `services/cleaning-agent/rules/deduplication.py`, `services/cleaning-agent/tests/test_deduplication_integrity.py`, `services/cleaning-agent/tests/test_audit_consistency.py` si cambia el conteo esperado.
- **Comprobación:** los casos de DD1 pasan; los grupos con sinopsis idéntica se siguen fusionando; las duplicadas dentro de un grupo, como *The Warrior* (2001), se conservan; la medición offline mantiene las 689 películas purgadas esperadas si DD1 mostró que ningún grupo del dataset cae en el caso (si la cifra cambia, se explica antes de aprobar). No hay reseñas huérfanas nuevas.

### DD3. `docs(readme): regla de deduplicación`
- **Archivos previstos:** `README.md` (una regla breve: clave, sinopsis y evidencia mínima).
- **Comprobación:** el texto coincide con el código.

## Riesgos y criterios de salida

- Si DD-1 resulta demasiado estricta para algún caso real del dataset, el conteo de purgadas baja y `/audit` cambia. Por eso DD2 compara contra las 689 de la línea base antes de aprobarse.
- **Criterio de salida:** ninguna fusión ocurre sin evidencia de identidad más allá de título y año; el conteo del dataset real queda igual o con diferencias explicadas.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno.