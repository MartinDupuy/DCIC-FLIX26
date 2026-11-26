# Plan de implementación: evaluación del recomendador con paridad y sin fuga (hallazgos 1.1, 1.2 y 1.3)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Evaluacion_Paridad.md`.

Hito: que la evaluación offline mida exactamente lo que sirve producción, sin fuga temporal, y que el README explique con evidencia por qué `HitRate@10` y `NDCG@10` valen cero en el dataset provisto.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**.

**Rama:** `fix/evaluacion-paridad` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| `user_train` incluye todas las reseñas del usuario menos la retenida, incluidas las posteriores en fecha (negativas o imputadas); también quedan en `train_reviews_global` | `services/recommender-service/evaluate.py`, `partition_dataset` |
| El orden de candidatas usa `str(r.date or "")`, y `Review.date` es `datetime \| str \| None`: comparar texto de un `datetime` con texto ISO mezcla separadores (espacio contra `T`). A confirmar contra lo que entrega `loader.py` | `evaluate.py`, `domain.py` |
| La evaluación pondera con `conf = 0.5` las reseñas imputadas; producción no distingue imputadas en el perfil ni en la media | `evaluate.py` frente a `user_recommender.py`, `_build_index` |
| Producción completa con populares si `len(recs) < top_n`; `evaluate_content_model` no completa | `user_recommender.py` frente a `evaluate.py` |
| El percentil usa `1 + sum(sim_row > t_score)` (rango optimista entre empates); el top-K desempata con `np.lexsort((indices, -scores))` | `evaluate.py` |
| El bloque que arma el perfil (media, pesos, fallback a `>= 3.0`, normalización) está copiado tres veces: contenido, RRF y fusión con SVD | `evaluate.py` |
| `diagnostics.py --signal` midió concentración real `0.1072` frente a `0.1073` permutada (`p = 0.7612`) y correlación usuario-IMDb `0.0034` | `README.md`, `diagnostics.py` |
| Las pruebas de cordura con historiales sintéticos existen para el recomendador de usuario, pero no pasan por la harness de evaluación | `tests/test_user_recommender.py` |
| La mitad de reporte (IDs impares) se declara "ciega, evaluada una sola vez" | docstring de `evaluate.py`, `README.md` |

**Sobre 1.1 y 1.2:** con datos sin señal ningún modelo personalizado supera al azar; el motor no tiene un defecto que corregir. Lo corregible es la evidencia: demostrar que la harness sí discrimina cuando hay señal y reescribir la lectura de las métricas. Mientras la harness tenga fuga y divergencias (1.3), el cero no es una prueba limpia, así que 1.3 va primero.

## Requisitos del enunciado que cubre

- §6 Estrategia del motor documentada y justificada en el README.
- §6.2 Baja latencia y prohibición de recalcular en la petición: no se modifica el camino de consulta; solo el armado del índice y la evaluación offline.
- §9 README con explicación profunda de la estrategia y justificación del modelo.
- Rúbrica: Motor de recomendaciones (25%) y Calidad y consistencia del código (5%, bloque triplicado).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| EV-1 | Perfil de usuario compartido | Extraer a un módulo nuevo `profile.py` la construcción del perfil (media, pesos centrados, peso 0,5 para imputadas, fallback), usado por `UserRecommenderIndex` y por las tres evaluaciones. Producción pasa a respetar el 0,5 de la decisión N2 | (b) Copiar el 0,5 solo a producción y dejar el bloque triplicado. (c) Quitar el 0,5 de la evaluación y documentarlo | (a) elimina las divergencias de raíz y el código repetido. Cambia levemente las recomendaciones de usuarios con reseñas imputadas |
| EV-2 | Recorte temporal | La historia de entrenamiento de cada usuario evaluado son sus reseñas con fecha **estrictamente anterior** a la retenida, con fechas normalizadas a `datetime` UTC; las posteriores salen también de `train_reviews_global`. Las reseñas sin fecha se conservan y se cuentan en las estadísticas | (b) Corte global por fecha: más estricto, pero las fechas del dataset son en parte sintéticas. (c) Mantener leave-one-out y documentar la fuga | (a) elimina la fuga con un cambio acotado. Reduce los usuarios elegibles (mínimo de 5 reseñas previas) |
| EV-3 | Relleno con populares | La evaluación usa la misma función de ranking que producción (extraída del cuerpo de `_build_index`), con el mismo relleno, y reporta una columna nueva con la proporción de posiciones ocupadas por relleno | (b) Reportar dos variantes, con y sin relleno. (c) Solo documentar la diferencia | (a) mide lo que el usuario ve. Con la señal débil del dataset, el relleno puede dominar la lista y hay que decirlo |
| EV-4 | Desempate del percentil | Rango por punto medio de los empates (`1 + #(score > t) + n_empates / 2`, donde `n_empates` cuenta las películas con puntaje igual al de la retenida, sin contarla a ella), que es el estándar y no favorece al que empata. El top-K sigue desempatando por índice; un test comprueba que `rank <= K` coincide con la pertenencia al top-K | (b) Desempate por índice idéntico al `lexsort`: consistente con el top-K, pero el percentil depende del orden de las películas. (c) Dejar el rango optimista | Con muchas películas empatadas en cero, el rango optimista infla el percentil; (a) y (b) lo corrigen |
| EV-5 | Prueba de la harness con señal | Test que construye un dataset sintético con preferencias por género plantadas, corre `partition_dataset` y la evaluación con el ranking de producción, y exige `HitRate@10` claramente superior al azar; con la señal permutada, el resultado debe ser indistinguible del azar | (b) Opción `evaluate.py --synthetic` documentada, sin test. (c) No agregar | (a) convierte el "cero" en evidencia: la harness discrimina cuando hay señal |
| EV-6 | Mitad ciega | Reevaluar la mitad de reporte una vez, tras corregir la harness, y declararlo en el README (la corrección cambia el protocolo, así que la evaluación previa deja de ser comparable) | Conservar los números de reporte anteriores sin regenerarlos | Mantiene la honestidad del protocolo; el costo es una corrida más |
| EV-7 | Lectura de métricas en el README | Reescribir el bloque: qué mide cada métrica, que `HitRate` y `NDCG` en cero son indistinguibles del azar en este dataset (con las cifras de `diagnostics.py`), que la cobertura mide diversidad y no calidad, y la tabla regenerada tras EV-1 a EV-4 | (b) Agregar diversificación (MMR) para "mejorar" cobertura: cambia producción y no responde al hallazgo | (a) responde a 1.1 y 1.2 sin tocar el modelo |

## Commits

### EV1. `refactor(recommender): perfil de usuario compartido entre producción y evaluación`
- **Rama:** `fix/evaluacion-paridad`
- **Requisitos:** §6, rúbrica de código.
- **Archivos previstos:** `services/recommender-service/profile.py` (nuevo), `user_recommender.py`, `evaluate.py` (los tres bloques pasan a usar el módulo), `tests/test_profile.py` (nuevo), `tests/test_user_recommender.py`, `tests/test_evaluate.py`.
- **Comprobación:** `pytest` del servicio y `ruff check` en verde; el diff de `evaluate.py` elimina las dos copias sobrantes del bloque; un script de comparación corrido por el equipo confirma que las recomendaciones de producción no cambian salvo para usuarios con reseñas imputadas.

### EV2. `fix(recommender): partición temporal sin fuga`
- **Archivos previstos:** `evaluate.py`, `tests/test_evaluate.py`.
- **Comprobación:** tests nuevos: una reseña posterior a la retenida no aparece ni en `user_train` ni en `train_reviews_global`; fechas `datetime` y texto ISO se ordenan bien; reseñas sin fecha se conservan y se cuentan. `ruff check`.

### EV3. `fix(recommender): evaluación con el ranking y el relleno de producción`
- **Archivos previstos:** `user_recommender.py` (función de ranking por usuario extraída de `_build_index`), `evaluate.py`, `tests/test_evaluate.py`, `tests/test_user_recommender.py`.
- **Comprobación:** test de equivalencia: para un conjunto de usuarios, el top-N de la evaluación coincide con el de `UserRecommenderIndex`; la columna de relleno se calcula. La latencia de consulta no se toca; el equipo corre `scripts/measure_recommender_latency.py` y confirma que sigue por debajo de 100 ms.

### EV4. `fix(recommender): desempate del percentil consistente con el top-K`
- **Archivos previstos:** `evaluate.py`, `tests/test_evaluate.py`.
- **Comprobación:** tests con empates exactos (varias películas con la misma similitud que la retenida) para el punto medio; propiedad `rank <= K` equivale a pertenecer al top-K.

### EV5. `test(recommender): la harness discrimina con señal sintética`
- **Archivos previstos:** `tests/test_evaluate_signal.py` (nuevo).
- **Comprobación:** con señal plantada, `HitRate@10` supera al azar con margen amplio; con señal permutada, el IC del percentil contiene al del azar. Los datos se generan con semilla fija.

### EV6. `docs(readme): resultados regenerados y lectura de las métricas`
- **Archivos previstos:** `README.md`.
- **Comprobación:** el equipo corre `python evaluate.py --offline --report` sobre el `main` con los commits anteriores y pega la tabla regenerada; el texto aclara que la mitad de reporte se reevaluó tras corregir la harness. Revisión punto por punto contra §6 y §9.

## Riesgos y criterios de salida

- Los números de la tabla cambian; los umbrales de adopción (N5) pueden dar otros dictámenes. Hay que aceptar lo que salga y documentarlo.
- EV1 toca `user_recommender.py`, que es el camino de construcción del índice: cualquier error afecta las recomendaciones servidas. Por eso EV1 exige la comparación de recomendaciones antes y después.
- **Criterio de salida:** la evaluación y producción comparten perfil, ranking y relleno; no hay fuga temporal comprobada por tests; el README explica el cero con evidencia reproducible.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno. `README.md` es el único archivo compartido con otros planes (`Plan_Fix_Comentarios_Basura.md`, `Plan_Fix_Dedup_Sin_Sinopsis.md` y `Plan_Fix_Arranque_Lento_LLM.md`): mergear en el orden del índice.