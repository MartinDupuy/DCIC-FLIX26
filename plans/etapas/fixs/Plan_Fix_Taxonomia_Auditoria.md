# Plan de corrección de taxonomía de auditoría y método de imputación

**Rama:** `fix/taxonomia-auditoria` (sale de `main`, prerrequisito estricto de `feat/estado-y-auditoria`)  
**Servicios involucrados:** `libs/flix_common`, `services/cleaning-agent`, `services/data-reader`, `scripts/`  
**Objetivo:** Resolver las colisiones y ambigüedades en la taxonomía de anomalías (`AnomalyType`), evitar el doble conteo de reseñas basura entre fases, registrar explícitamente el método de imputación (`Literal["llm", "fallback"]`) y dotar a `data-reader` de una agregación cruzada (`anomaly_type` × `entity_type` × `imputation_method`). Con esto, el tablero y las 14 métricas macro requeridas por el enunciado (§5.3) se calculan mediante agregaciones directas en MongoDB, sin regex en descripciones ni mezcla de entidades o métodos.

**Dependencias:** `main` en su estado actual (con Etapa E3a mergeada y capa de datos E1).  
**Fecha tentativa de cierre:** 22/11/2026.

> **Estado de este documento:** Todas las decisiones FIX-TAX-P1 a FIX-TAX-P4 están **pendientes de aprobación**. Ninguna se implementa hasta que el equipo las apruebe siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`. No se modifica código ni se crean ramas hasta dicha aprobación.

---

## 1. Hallazgos verificados contra el código

1. **Doble conteo de reseñas basura entre fases 1 y 4:**  
   - En la Fase 1 (`pipeline.py`, línea 165), se ejecuta `clean_review_deterministic(r)`. Si detecta comentario basura (`is_trash_review`), la regla en `rules/reviews.py` (líneas 143-155) genera un `AuditEntry` con `UNRESOLVABLE_RATING`. `pipeline.py` almacena esa auditoría en lotes en Mongo, pero no borra la reseña.
   - En la Fase 4 (`pipeline.py`, líneas 235-250), el agente vuelve a recorrer las reseñas sobrevivientes (`_fetch_all_reviews`), vuelve a evaluar `is_trash_review`, genera una **segunda** auditoría (con `MISSING_RATING`) y recién ahí borra la reseña con `delete_entities`.  
   *Consecuencia:* Cada reseña basura tiene hoy dos registros de auditoría en Mongo. Si ambos usaran `TRASH_REVIEW`, la métrica macro "Reseñas basura descartadas" saldría exactamente duplicada.  
   *Solución:* Eliminar la emisión de auditoría en la Fase 1 (`clean_review_deterministic` no agrega `AuditEntry` cuando detecta basura, solo retorna el indicador de basura) y mantener la emisión unívoca de `TRASH_REVIEW` en la Fase 4, en el punto exacto donde se efectiviza la eliminación física.

2. **El resumen actual de `data-reader` no permite calcular las métricas macro:**  
   En `services/data-reader/main.py` (`get_cached_audit_summary`), se realizan dos agregaciones `$group` totalmente independientes:
   - Una agrupa por `anomaly_type` (`by_type`).
   - Otra agrupa por `entity_type` (`by_entity`).  
   *Consecuencia:* No existe cruce entre ambas. Como `INVALID_RATING` existe tanto para películas (ratings IMDb) como para reseñas (notas de usuarios), `by_type["invalid_rating"]` mezcla ambos mundos. Además, `MISSING_RATING` (o el nuevo `IMPUTED_RATING`) no permite separar las imputaciones realizadas por LLM de las resueltas por el clasificador léxico de contingencia (`fallback`).
   *Solución:* Incorporar en `AuditSummaryResponse` un desglose estructurado (`breakdown`) generado mediante una única agregación cruzada `$group` por `{"anomaly_type": "$anomaly_type", "entity_type": "$entity_type", "imputation_method": "$imputation_method"}`.

3. **Discrepancia en el literal del método de imputación:**  
   En `services/cleaning-agent/llm_orchestrator.py` (líneas 66, 78, 169, 175, 218), los métodos de imputación devueltos son explícitamente `"llm"` y `"fallback"`. Usar `"lexical"` requeriría mapeos innecesarios o generaría desincronización. El tipo canónico debe ser `Literal["llm", "fallback"] | None`.

4. **`UNRESOLVABLE_RATING` sin emisor en la curación:**  
   Hoy `UNRESOLVABLE_RATING` solo se emite en `rules/reviews.py` para comentarios basura (lo cual es semánticamente incorrecto). Si se reserva para "reseñas sin nota resoluble", al quitarlo de basura quedaría con cero emisores. La Fase 6 del agente debe emitir `UNRESOLVABLE_RATING` para aquellas reseñas válidas que no pudieron ser imputadas (por ejemplo, ante fallos totales o contingencias donde no se puede inferir un puntaje).

5. **Colisión de fechas y años:**  
   En `rules/reviews.py` (línea 166), el formateo de fechas anómalas de reseñas se cataloga como `INVALID_YEAR`. Debe tener su propio tipo `INVALID_DATE`.

6. **Colisión de títulos y géneros:**  
   En `rules/movies.py` (línea 157), la corrección de espacios en títulos de películas se cataloga como `UNFORMATTED_GENRES`. Debe tener su propio tipo `INVALID_TITLE`.

---

## 2. Decisiones pendientes de aprobación

| # | Tema | Propuesta | Alternativas consideradas | Afecta |
|---|------|-----------|---------------------------|--------|
| **FIX-TAX-P1** | Ampliación de `AnomalyType` | Agregar a `AnomalyType`: `TRASH_REVIEW` ("trash_review"), `INVALID_DATE` ("invalid_date"), `INVALID_TITLE` ("invalid_title") e `IMPUTED_RATING` ("imputed_rating"). Reservar `UNRESOLVABLE_RATING` para reseñas que permanecen sin nota tras la curación. | Mantener tipos ambiguos y parsear campos de texto en el backend (frágil y costoso). | `libs/flix_common`, `services/cleaning-agent` |
| **FIX-TAX-P2** | Campo `imputation_method` | Agregar `imputation_method: Literal["llm", "fallback"] | None = Field(default=None)` a `AuditEntry` en `flix_common.contracts.audit`. | Sobrecargar `llm_justification` (inapropiado para el fallback léxico). | `libs/flix_common`, `services/cleaning-agent` |
| **FIX-TAX-P3** | Unificación del registro de basura y emisión de no resolubles | En `rules/reviews.py`, no emitir auditoría al detectar basura en `clean_review_deterministic`. Emitir un único `AuditEntry(anomaly_type=TRASH_REVIEW)` en la Fase 4 de `pipeline.py` al ejecutar `delete_entities`. En la Fase 6, registrar `UNRESOLVABLE_RATING` si una reseña no logra ser imputada. | Borrar las reseñas inmediatamente en la Fase 1 (altera el orden del pipeline de curación de E2b). | `services/cleaning-agent/` |
| **FIX-TAX-P4** | Cruce en resumen de auditoría (`data-reader`) | Agregar `breakdown: list[AuditMetricGroup]` a `AuditSummaryResponse`. En `services/data-reader/main.py`, calcularlo con una única agregación cruzada por `{anomaly_type, entity_type, imputation_method}`, derivando de ella también `by_type`, `by_entity` y `total_anomalies` para preservar retrocompatibilidad. | Que `catalog-service` pagine todos los registros de detalle y haga el cruce en memoria (inviable por rendimiento sobre miles de documentos). | `libs/flix_common`, `services/data-reader` |

---

## 3. Mapeo exacto de las 14 métricas macro (§5.3)

Gracias al cruce provisto por `breakdown`, cada una de las 14 métricas se calcula de forma directa:

| # | Métrica macro requerida (§5.3) | `entity_type` | `anomaly_type` | `imputation_method` |
|---|---|---|---|---|
| 1 | Películas duplicadas eliminadas | `movie` | `DUPLICATE_MOVIE` | `None` |
| 2 | Años de lanzamiento normalizados | `movie` | `INVALID_YEAR` | `None` |
| 3 | Duraciones convertidas a minutos | `movie` | `INVALID_RUNTIME` | `None` |
| 4 | Géneros normalizados | `movie` | `UNFORMATTED_GENRES` | `None` |
| 5 | Títulos corregidos (espacios espurios) | `movie` | `INVALID_TITLE` | `None` |
| 6 | Ratings de películas normalizados | `movie` | `INVALID_RATING` | `None` |
| 7 | Reseñas huérfanas eliminadas | `review` | `ORPHAN_REVIEW` | `None` |
| 8 | Reseñas duplicadas eliminadas | `review` | `DUPLICATE_REVIEW` | `None` |
| 9 | Reseñas basura descartadas | `review` | `TRASH_REVIEW` | `None` |
| 10 | Fechas de reseñas normalizadas | `review` | `INVALID_DATE` | `None` |
| 11 | Ratings de reseñas normalizados | `review` | `INVALID_RATING` | `None` |
| 12 | Ratings imputados por LLM | `review` | `IMPUTED_RATING` | `"llm"` |
| 13 | Ratings imputados por fallback léxico | `review` | `IMPUTED_RATING` | `"fallback"` |
| 14 | Reseñas con rating no resoluble | `review` | `UNRESOLVABLE_RATING` | `None` (o `unresolvable_reviews_count`) |

---

## 4. Estructura de Commits de la Rama `fix/taxonomia-auditoria`

### Commit 1: `fix(common): ampliar taxonomia de auditoria y cruce en resumen de metricas` [x]
- **Hash:** `07fa9f0`
- **Archivos previstos:**
  - `libs/flix_common/src/flix_common/contracts/audit.py`
  - `libs/flix_common/tests/test_audit_contracts.py` (o tests existentes de contratos)
- **Alcance:**
  - `AnomalyType`: agregar `TRASH_REVIEW`, `INVALID_DATE`, `INVALID_TITLE`, `IMPUTED_RATING`.
  - `AuditEntry`: agregar `imputation_method: Literal["llm", "fallback"] | None = None`.
  - Definir modelo `AuditMetricGroup`:
    ```python
    class AuditMetricGroup(BaseModel):
        anomaly_type: AnomalyType
        entity_type: EntityType
        imputation_method: Literal["llm", "fallback"] | None = None
        count: int = Field(ge=0)
    ```
  - En `AuditSummaryResponse`: agregar `breakdown: list[AuditMetricGroup] = Field(default_factory=list)`.
- **Comprobación:**
  - `pytest libs/flix_common/tests` en verde.
  - `ruff check libs/flix_common` sin errores.

### Commit 2: `fix(cleaning): clasificar anomalias con taxonomia precisa, evitar doble conteo y registrar metodo` [x]
- **Hash:** `8ac8111`
- **Archivos previstos:**
  - `services/cleaning-agent/rules/movies.py`
  - `services/cleaning-agent/rules/reviews.py`
  - `services/cleaning-agent/pipeline.py`
  - `services/cleaning-agent/tests/test_rules.py`
  - `services/cleaning-agent/tests/test_deduplication_integrity.py`
  - `services/cleaning-agent/tests/test_pipeline.py`
- **Alcance:**
  - En `rules/movies.py`: espacios en título registran `AnomalyType.INVALID_TITLE`.
  - En `rules/reviews.py`: fechas registran `AnomalyType.INVALID_DATE`. La detección de basura en `clean_review_deterministic` no emite `AuditEntry` en la Fase 1 (`audits` vacíos para basura).
  - En `pipeline.py`:
    - Fase 4 emite el `AuditEntry` único con `AnomalyType.TRASH_REVIEW` al purgar la reseña.
    - Fase 6 emite `AnomalyType.IMPUTED_RATING` indicando `imputation_method=method` (`"llm"` o `"fallback"`).
    - Fase 6 registra `AnomalyType.UNRESOLVABLE_RATING` para reseñas donde no fue posible determinar nota.
  - Ajuste de todos los asserts en tests unitarios de `cleaning-agent`.
- **Comprobación:**
  - `pytest services/cleaning-agent/tests` en verde.
  - Verificar que ninguna reseña basura genere dos entradas en auditoría.

### Commit 3: `fix(data-reader): agregacion cruzada de auditoria por anomalia, entidad y metodo` [x]
- **Hash:** `4af70d0`
- **Archivos previstos:**
  - `services/data-reader/main.py`
  - `services/data-reader/tests/test_reader_users_audit.py`
- **Alcance:**
  - Modificar `get_cached_audit_summary` para ejecutar una única agregación:
    ```python
    pipeline = [
        {
            "$group": {
                "_id": {
                    "anomaly_type": "$anomaly_type",
                    "entity_type": "$entity_type",
                    "imputation_method": "$imputation_method",
                },
                "count": {"$sum": 1},
            }
        }
    ]
    ```
  - Construir la lista `breakdown` con instancias de `AuditMetricGroup`.
  - Derivar a partir de esa misma agregación los diccionarios `by_type`, `by_entity` y el entero `total_anomalies`.
  - Actualizar tests unitarios en `test_reader_users_audit.py` validando la presencia y exactitud de `breakdown`.
- **Comprobación:**
  - `pytest services/data-reader/tests` en verde.
  - `ruff check services/data-reader`.

---

## 5. Criterios de salida y verificación de la rama

1. Todos los tests de `libs/flix_common`, `services/cleaning-agent` y `services/data-reader` en verde.
2. Ejecución completa del pipeline de limpieza (`python scripts/test_cleaning_pipeline.py`) verificando que puebla `audit_log` con las 14 categorías sin duplicaciones de basura.
3. El endpoint interno `GET /audit/summary` de `data-reader` devuelve `breakdown` poblado y coherente con `total_anomalies`.
4. Merge de `fix/taxonomia-auditoria` en `main` sin fast-forward (`--no-ff`).
