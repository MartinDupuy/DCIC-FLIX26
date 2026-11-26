# Plan de implementación: evaluación honesta y pruebas de cordura del recomendador

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Recomendador_Evaluacion.md`.

Hito: que el README describa el recomendador y sus métricas sin sobreafirmar, con evidencia reproducible de que el dataset no contiene señal de preferencias por usuario, y que haya pruebas que demuestren que el recomendador por contenido funciona.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. No se crea la rama ni se modifica código hasta aprobarlas, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`.

**Rama:** `fix/recomendador-evaluacion` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

**Alcance acotado a propósito.** La revisión externa pedía investigar un bug de métricas y agregar recuperación más re-ranking. El contraste con el repo y el dataset indica que no hay un bug que corregir: este plan no cambia el algoritmo ni los pesos.

## Contexto verificado

| Hecho | Dónde |
| --- | --- |
| Con un positivo retenido por usuario sobre ~19.800 películas, el acierto esperado por azar en `HitRate@10` es ~0,05 % (≈0,5 aciertos cada 1.000 usuarios). La tabla del README muestra azar con 0 a 1 aciertos, popularidad con 3 a 4, SVD con 5 a 6 y contenido con 0 | `README.md` (sección del protocolo de evaluación), `services/recommender-service/evaluate.py` |
| Sobre el dataset crudo: concentración de géneros por usuario 0,1051 con las reseñas reales contra 0,1049 con las reseñas barajadas; correlación entre rating y rating IMDb de la película 0,0035. Los usuarios sintéticos no muestran preferencias | análisis propio sobre `dataset/*.json.gz` (a reproducir en el commit Q2, con datos curados) |
| Con las mismas funciones y los mismos identificadores, azar, popularidad y SVD obtienen aciertos distintos de cero: un desajuste de identificadores en el armado de la evaluación es improbable | `evaluate.py` |
| La configuración adoptada es contenido puro (`DEFAULT_W_CONTENT=1.0`, `DEFAULT_W_POPULARITY=0.0`, `DEFAULT_W_SVD=0.0`) con popularidad solo para cold start | `services/recommender-service/fusion.py` |
| El README abre con "motor de recomendación híbrido de alto rendimiento" y afirma que la sección de warm start incluye el entrenamiento de SVD | `README.md` sección "Motor de Recomendaciones" |
| El README describe que el servicio escucha `data.clean`; el código usa las rutas de `flix_common.messaging` | `README.md`, `services/recommender-service/consumer.py` (verificar nombres reales) |
| `evaluate.py --offline` carga con `diagnostics.load_dataset_offline`; no está verificado si aplica las reglas de limpieza o lee el dataset crudo | `evaluate.py` líneas 1031 a 1055, `diagnostics.py` |

## Requisitos del enunciado que cubre

- §6.1: documentar en el `README.md` la estrategia, por qué se eligió y las consideraciones relevantes.
- §6.2: latencia menor a 100 ms y sin cálculo pesado por petición (no cambia en este plan).
- §9: explicación profunda del motor y justificación del modelo adoptado.
- Rúbrica: Motor de recomendaciones (25%): "enfoque creativo y bien fundamentado"; una justificación honesta con evidencia pesa más que una métrica inflada.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-Q1 | Evidencia de que el dataset no tiene señal de preferencias | Agregar a `diagnostics.py` un informe de señal: concentración de géneros por usuario real contra permutada (200 permutaciones, p-valor empírico) y correlación rating con IMDb, sobre datos curados | Citar solo la tabla del README; no medir | Fundamenta la elección del modelo con datos propios (§6.1) |
| FIX-Q2 | Métrica adicional más sensible | Agregar el percentil medio del positivo retenido (1 − rango/candidatos) con intervalo de confianza bootstrap, solo informativa; no cambia el criterio de adopción N5 | No agregar (queda `HitRate` y `NDCG` con poder estadístico casi nulo); subir `K` a 100 | Permite afirmar "igual al azar" con números; el cómputo reutiliza el rango que ya se calcula |
| FIX-Q3 | Pruebas de cordura del contenido | Catálogo sintético pequeño con géneros bien separados: un usuario con historial en un género recibe mayoría de ese género; las similares de una película son primero de su género. Antes de agregar, revisar `test_user_recommender.py` y `test_content_index.py` por si ya existen | Prueba de cordura sobre el dataset real (acoplada y lenta) | Demuestra funcionamiento sin depender de la señal del dataset |
| FIX-Q4 | Redacción del README | Describir el modelo como basado en contenido con popularidad bayesiana para cold start; explicar que el dataset sintético no tiene señal de preferencias, que las métricas offline no distinguen modelos del azar y que por eso se prioriza cobertura, explicabilidad y latencia; quitar "alto rendimiento" y "híbrido" donde no corresponda | Dejar el texto | §6.1 y §9; evita que un docente lea una afirmación que la tabla contradice |
| FIX-Q5 | Nombres de eventos en el README | Verificar contra `flix_common.messaging` y corregir (`data.clean` frente a las rutas reales) | Dejarlo | Calidad de documentación (5 %) |
| FIX-Q6 | Fuente de datos de la evaluación | Verificar qué carga `--offline` y declararlo en el README (curado o crudo) | Asumir curado | Exactitud de lo que se afirma |

## Commits

### Q1. `test(recommender): pruebas de cordura del recomendador por contenido` [ ]

- **Decisión que lo condiciona:** FIX-Q3.
- **Archivos previstos:** `services/recommender-service/tests/test_user_recommender.py` y/o `test_content_index.py`.
- **Subtareas**
  - [ ] Revisar los tests existentes y listar qué comportamiento ya cubren.
  - [ ] Fixture de catálogo sintético (por ejemplo 3 géneros, ~10 películas por género, directores y sinopsis diferenciados) construido con los tipos de dominio reales.
  - [ ] Test: usuario con historial de un género recibe al menos 8 de 10 recomendaciones de ese género y ninguna ya vista.
  - [ ] Test: las similares de una película son primero de su género y nunca incluyen a la propia película.
  - [ ] Test: usuario sin historial recibe el fallback por popularidad sin error.
- **Test de validación:** `python -m pytest -o pythonpath=services/recommender-service services/recommender-service/tests`, `ruff check services/recommender-service`.
- **Aprobación del usuario:** [ ] decisión FIX-Q3 · [ ] comprobación informada · [ ] mensaje de commit.

### Q2. `feat(recommender): informe de señal de preferencias del dataset` [ ]

- **Decisiones que lo condicionan:** FIX-Q1, FIX-Q6.
- **Archivos previstos:** `services/recommender-service/diagnostics.py`, `services/recommender-service/tests/test_diagnostics.py`.
- **Subtareas**
  - [ ] Función `preference_signal_report(movies, reviews, permutations, seed)` con semilla fija para reproducibilidad.
  - [ ] Concentración de géneros por usuario (suma de cuadrados de proporciones) real, permutada y p-valor empírico.
  - [ ] Correlación entre el rating del usuario y el rating IMDb de la película (solo reseñas con rating válido).
  - [ ] Opción de línea de comandos en `diagnostics.py` para imprimir el informe en Markdown.
  - [ ] Dejar documentado en el docstring con qué datos corre (FIX-Q6).
  - [ ] Tests con datos sintéticos: sin señal da concentración real ≈ permutada y p-valor alto; con señal construida a mano da p-valor bajo.
- **Test de validación**
  - Tests nuevos en verde con semilla fija.
  - Ejecución offline sin Docker (según FIX-Q6); el equipo informa la salida, que debe mostrar concentración real ≈ permutada y correlación ≈ 0.
- **Aprobación del usuario:** [ ] decisiones FIX-Q1 y FIX-Q6 · [ ] comprobación informada · [ ] mensaje de commit.

### Q3. `feat(recommender): percentil medio del positivo retenido en la evaluación` [ ]

- **Decisión que lo condiciona:** FIX-Q2.
- **Archivos previstos:** `services/recommender-service/evaluate.py`, `services/recommender-service/tests/test_evaluate.py`.
- **Subtareas**
  - [ ] Función pura `compute_percentile_rank(rank, n_candidates)`.
  - [ ] Agregarla a `ModelEvaluationResult` y a `format_protocol_markdown` como columna informativa con IC bootstrap (semilla fija).
  - [ ] Aplicarla a los cuatro modelos ya evaluados (contenido, popularidad, azar, SVD).
  - [ ] No modificar `HitRate@K`, `NDCG@K` ni el criterio de adopción.
- **Test de validación**
  - Tests unitarios: rango 1 sobre N candidatos da ≈ 1; rango N da ≈ 0; ausente se maneja; IC reproducible con semilla.
  - `python services/recommender-service/evaluate.py --offline --report` reproduce las columnas actuales del README sin cambios y agrega la nueva. El equipo informa la tabla.
- **Aprobación del usuario:** [ ] decisión FIX-Q2 · [ ] comprobación informada · [ ] mensaje de commit.

### Q4. `docs(readme): evaluación del recomendador sin sobreafirmaciones` [ ]

- **Decisiones que lo condicionan:** FIX-Q4, FIX-Q5, FIX-Q6.
- **Archivos previstos:** `README.md`.
- **Subtareas**
  - [ ] Reescribir la frase inicial de la sección (sin "alto rendimiento"; modelo real: contenido más popularidad para cold start).
  - [ ] Agregar el resultado del informe de señal (Q2) y la nueva columna de la tabla (Q3).
  - [ ] Explicar por qué se elige contenido: cobertura, explicabilidad, latencia y manejo de cold start; y por qué las métricas offline no discriminan.
  - [ ] Corregir los nombres de eventos y la mención de SVD en el warm start (el SVD se ajusta hoy aunque su peso es 0; ver `Plan_Fix_SVD_Condicional.md`).
  - [ ] Indicar qué datos usa la evaluación (FIX-Q6).
  - [ ] Agregar a "Límites conocidos" la ausencia de señal de preferencias del dataset sintético.
- **Test de validación**
  - Revisión de lectura contra §6.1 y §9 del enunciado.
  - Cada cifra del README coincide con la salida de `evaluate.py` y `diagnostics.py`.
  - `grep -n "alto rendimiento\|híbrido" README.md` revisado línea por línea.
- **Aprobación del usuario:** [ ] decisiones FIX-Q4, Q5 y Q6 · [ ] texto revisado · [ ] mensaje de commit.

## Criterio de salida de la rama

1. Tests de `recommender-service` en verde, con las pruebas de cordura nuevas.
2. `evaluate.py --offline --report` y `diagnostics.py` reproducen todas las cifras del README.
3. El README no contiene afirmaciones que la evidencia no respalde.
4. `scripts/measure_recommender_latency.py` sigue con p99 menor a 100 ms (no hay cambios de runtime).

## Riesgos

- El percentil medio puede mostrar que ningún modelo se distingue del azar: es el resultado esperado y es el contenido del README, no un defecto del plan.
- Si `--offline` usa el dataset crudo, el informe y la tabla deben presentarse como tales o recalcularse sobre datos curados con Docker.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno. El gating del entrenamiento de SVD se resuelve en `Plan_Fix_SVD_Condicional.md`, que depende del resultado de este plan.