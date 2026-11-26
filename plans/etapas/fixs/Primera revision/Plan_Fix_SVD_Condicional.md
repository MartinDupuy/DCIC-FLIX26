# Plan de implementación: no entrenar PureSVD cuando su peso es cero

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_SVD_Condicional.md`.

Hito: que el recomendador solo construya los artefactos que realmente usa en producción, acortando el arranque y eliminando trabajo muerto, sin cambiar ninguna recomendación.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. **Depende de `Plan_Fix_Recomendador_Evaluacion.md`:** si ese plan cambiara la configuración adoptada (peso de SVD distinto de cero), este plan se reformula. No se crea la rama hasta aprobar las decisiones.

**Rama:** `fix/recomendador-svd-condicional` (sale de `main` actualizado; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| `DEFAULT_W_SVD = 0.0` y `DEFAULT_W_POPULARITY = 0.0`; el contenido pesa 1,0 | `services/recommender-service/fusion.py` |
| `UserRecommenderIndex` recibe `svd_model` y `w_svd`; solo usa SVD si `w_svd > 0` y el modelo está ajustado | `services/recommender-service/user_recommender.py` (`has_svd`) |
| El estado del servicio ajusta el modelo PureSVD (`_fit_svd()`) en cada indexación, sin condición | `services/recommender-service/state.py` |
| La indexación completa toma ~8,4 s según el README | `README.md`, sección "Ciclo de vida, Idempotencia y Warm Start" |
| `evaluate.py` y la grilla `--svd-grid` usan `svd_model.py` para reproducir el dictamen N7 | `services/recommender-service/evaluate.py`, `svd_model.py` |
| El warm start de `catalog-service` ya tolera una ventana en `indexing` (ver `Plan_Fix_Estado_Recomendador.md`), así que acortar la indexación mejora directamente el tiempo hasta `ready` | `plans/etapas/fixs/Plan_Fix_Estado_Recomendador.md` |

## Requisitos del enunciado que cubre

- §4.B: segundo arranque en pocos segundos.
- §6.2: precomputar en el arranque, sin trabajo innecesario ni cálculo por petición.
- §2 y rúbrica de código (5 %): sin código muerto ni artefactos superfluos en runtime.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-W1 | De dónde sale el peso que decide si se entrena | Parámetro `w_svd` del constructor del estado, con default `DEFAULT_W_SVD`; sin variable de entorno nueva | Variable de entorno `RECOMMENDER_W_SVD` (más superficie de configuración sin necesidad) | Menos configuración que explicar y probar |
| FIX-W2 | Qué hacer con el código de SVD | Mantener `svd_model.py`, `evaluate.py` y la grilla como experimento documentado y reproducible (dictamen N7); lo que cambia es que el runtime no lo construye con peso cero | Eliminar el módulo y dejar solo los resultados históricos en el README (pierde reproducibilidad del experimento) | El código usado por la evaluación no es código muerto; el de runtime sí lo era |
| FIX-W3 | Cómo se acredita la mejora | Medir antes y después la duración de indexación (el servicio ya la informa en el evento `recommender.ready`) y registrarla en el README | No medir | Evidencia para §4.B y para la validación de arranque |

## Commits

### W1. `refactor(recommender): peso de SVD inyectable en el estado del servicio` [ ]

- **Decisión que lo condiciona:** FIX-W1.
- **Archivos previstos:** `services/recommender-service/state.py`, `services/recommender-service/main.py` (si construye el estado), tests de `state` y `lifecycle`.
- **Subtareas**
  - [ ] Leer `state.py` y `main.py` para localizar la construcción de `RecommenderState`, `_fit_svd()` y el pase de `svd_model` y `w_svd` a `UserRecommenderIndex`.
  - [ ] Agregar `w_svd: float = DEFAULT_W_SVD` al constructor y pasarlo a `UserRecommenderIndex` en lugar del default implícito.
  - [ ] Sin cambio de comportamiento: el modelo se sigue ajustando.
  - [ ] Tests: el valor inyectado llega al índice de usuarios.
- **Test de validación:** `python -m pytest -o pythonpath=services/recommender-service services/recommender-service/tests`, `ruff check services/recommender-service`.
- **Aprobación del usuario:** [ ] decisión FIX-W1 · [ ] comprobación informada · [ ] mensaje de commit.

### W2. `refactor(recommender): omitir el entrenamiento de PureSVD con peso cero` [ ]

- **Decisión que lo condiciona:** FIX-W2.
- **Archivos previstos:** `services/recommender-service/state.py`, tests de `lifecycle` y `user_recommender`.
- **Subtareas**
  - [ ] Ejecutar `_fit_svd()` solo si `w_svd > 0`; con peso cero, `svd_model` queda en `None`.
  - [ ] Verificar que `UserRecommenderIndex` y el cálculo de razones (`collaborative`) funcionan con `svd_model=None` (ya hay una rama `has_svd`).
  - [ ] Test con espía: con `w_svd=0` no se llama a `_fit_svd`; con `w_svd>0` se llama y aparecen razones `collaborative`.
  - [ ] Test de equivalencia: sobre el catálogo sintético, las recomendaciones con `w_svd=0` son idénticas a las de la versión anterior (golden en el propio test).
  - [ ] Dejar `svd_model.py` y `evaluate.py` sin cambios (FIX-W2).
- **Test de validación**
  - Tests del servicio y `ruff` en verde.
  - Docker, equivalencia funcional: con el sistema `ready` en `main` y luego en la rama, guardar `curl -s localhost:8080/api/users/usr_000N/recommendations` para 20 usuarios (la ruta exacta se verifica en `services/api-gateway/main.py`) y comparar con `diff`: sin diferencias.
  - `python scripts/measure_recommender_latency.py`: p99 menor a 100 ms.
  - `python services/recommender-service/evaluate.py --offline --report`: la tabla del README no cambia.
- **Aprobación del usuario:** [ ] decisión FIX-W2 · [ ] comprobación informada · [ ] mensaje de commit.

### W3. `docs(readme): tiempo de indexación y SVD como experimento` [ ]

- **Decisión que lo condiciona:** FIX-W3.
- **Archivos previstos:** `README.md`.
- **Subtareas**
  - [ ] Medir en `main` y en la rama la duración de indexación (campo de intervalos del evento `recommender.ready` o los logs del servicio) y registrar ambas cifras.
  - [ ] Reemplazar la cifra de 8,4 s por la medida actual y quitar a SVD de la lista de lo que construye el warm start.
  - [ ] Describir PureSVD como experimento reproducible (`--svd-grid`) cuyo peso adoptado es cero.
- **Test de validación:** las cifras del README coinciden con la medición informada por el equipo; revisión de lectura.
- **Aprobación del usuario:** [ ] medición informada · [ ] texto revisado · [ ] mensaje de commit.

## Criterio de salida de la rama

1. Con peso cero no se ajusta SVD y las recomendaciones son idénticas a las de `main`.
2. La indexación es más corta (cifra registrada) y el warm start vuelve a `ready` en menos tiempo.
3. Tests, `ruff` y `scripts/verify-network.sh` en verde.

## Riesgos

- Si `Plan_Fix_Recomendador_Evaluacion.md` termina adoptando un peso de SVD distinto de cero, W2 no aplica y el plan se reduce a documentar.
- El ahorro puede ser menor que el esperado si el costo dominante es la construcción del índice de contenido; en ese caso el commit se justifica por eliminar trabajo muerto y W3 lo dice con la cifra real.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno.