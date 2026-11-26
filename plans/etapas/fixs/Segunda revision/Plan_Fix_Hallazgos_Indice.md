# Índice de planes de fix de los hallazgos 1.1 a 2.4

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Hallazgos_Indice.md`.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59 (12 días).

> **Estado:** todas las decisiones están **pendientes de aprobación**. No se crean ramas ni se modifica código hasta aprobarlas, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`. Los planes se escribieron después de leer el código real del repositorio (zip `DCIC-FLIX26-main`); el entorno de Claude no tiene Docker, así que toda comprobación con contenedores la corre el equipo.

## Qué se encontró al contrastar cada hallazgo con el código

Los ocho hallazgos se confirman. Al leer los archivos aparecieron matices que cambian el alcance de varios planes:

| Hallazgo | Matiz verificado en el código | Plan |
| --- | --- | --- |
| 1.1 y 1.2 Métricas en cero | `diagnostics.py` demuestra que el dataset no tiene señal de preferencias; el fix no es del modelo sino de la evidencia: probar que la harness discrimina cuando hay señal y reescribir la lectura de las métricas en el README | `Plan_Fix_Evaluacion_Paridad.md` |
| 1.3 Fuga y divergencias | Confirmadas las cuatro divergencias. Además, el bloque de armado del perfil está **copiado tres veces** en `evaluate.py` (contenido, RRF y fusión con SVD), y `partition_dataset` ordena por `str(r.date)` aunque `Review.date` es `datetime \| str`: la comparación de texto entre ambos tipos no es consistente (a confirmar contra lo que entrega el `loader`) | `Plan_Fix_Evaluacion_Paridad.md` |
| 1.4 Deduplicación sin sinopsis | El código es permisivo como se describe, pero `Plan_Fix_Revision_Externa.md` midió que en el dataset provisto ningún grupo (título, año) carece de sinopsis. Es un riesgo latente, no un efecto actual: el primer commit lo vuelve a medir | `Plan_Fix_Dedup_Sin_Sinopsis.md` |
| 2.1 Reseña optimista | No es cierto que no haya reconciliación: `DetallePelicula.tsx` sondea cada 1,5 s y limpia la tarjeta cuando aparece una reseña del mismo `user_id`. Los defectos reales son tres: (a) compara solo contra la página y el orden visibles, (b) compara por `user_id`, así que un re-voto coincide con la reseña vieja, (c) no tiene vencimiento ni estado de falla | `Plan_Fix_Resena_Confirmada.md` |
| 2.2 Arranque de 811,53 s | El tiempo sale de 2.130 reseñas en lotes secuenciales (`prefetch_count=1` en `llm-service`). La nota sobre `--observe` ya tiene solución: `smoke_status_flow.py` acepta `--timeout`; falta documentarlo como procedimiento | `Plan_Fix_Arranque_Lento_LLM.md` |
| 2.3 Sin recuperación tras `FAILED` | Confirmado. Además, el chequeo inicial de curación en `main.py` captura el error y deja al servicio en `waiting` sin reintentar | `Plan_Fix_Recuperacion_Recomendador.md` |
| 2.4 `good`, `nice`, `ok` | En el agente es una decisión aprobada (FIX-L5). En `user-service` y en `FormularioValoracion.tsx` esos patrones son **inalcanzables**: ambos exigen 10 caracteres como mínimo y todos los patrones cortos tienen menos. Son código muerto y las tres listas ya divergieron | `Plan_Fix_Comentarios_Basura.md` |

## Orden, dependencias y calendario propuesto (a aprobar)

| Orden | Plan | Rama | Depende de | Cierre tentativo |
| --- | --- | --- | --- | --- |
| 1 | Recuperación del recomendador (2.3) | `fix/recomendador-recuperacion` | `main` | 27/11 |
| 2 | Reseña confirmada (2.1) | `fix/resena-confirmada` | `main` | 29/11 |
| 3 | Evaluación con paridad (1.1, 1.2, 1.3) | `fix/evaluacion-paridad` | `main` | 02/12 |
| 4 | Deduplicación sin sinopsis (1.4) | `fix/dedup-sin-sinopsis` | `main` | 02/12 |
| 5 | Comentarios basura (2.4) | `fix/comentarios-validacion` | `main` | 02/12 |
| 6 | Arranque lento con LLM (2.2) | `fix/llm-concurrencia` | `main`; necesita la clave del equipo | 03/12 |
| 7 | Nueva pasada de validación de arranque | `docs/evidencia-arranque` | planes 1 a 6 | 04 y 05/12 |

Los planes 1 a 5 tocan servicios distintos y pueden avanzar en paralelo entre integrantes. Los planes 3, 4, 5 y 6 editan `README.md`: conviene mergear en el orden de la tabla e integrar `main` antes de cada merge. Congelamiento sugerido: 05/12 18:00; 06 a 08/12 quedan de colchón.

## Interacción con la validación ya hecha

`docs/evidencia/arranque.md` registra una pasada final sobre el commit `73afebd`. Cualquier merge de estos planes la invalida para los servicios que toca. Por eso el plan 7 repite, como mínimo, las corridas A (frío sin clave), C (segundo arranque) y las pruebas D3 y D4 sobre el `main` final, y agrega las comprobaciones nuevas (recuperación del recomendador y reseña confirmada).

## Reglas heredadas

- Cada commit deja `docker compose up --build` en verde; sin squash ni reescritura de historia; merge `--no-ff` con arranque comprobado desde un clon limpio.
- Una rama dedicada por plan, un commit por punto.
- Credenciales nunca hardcodeadas; `LLM_API_KEY` solo entra por `.env` a `llm-service` y nunca llega al navegador. Ningún plan cambia la tabla de redes.
- Cada decisión se consensúa antes de implementarse y se alinea con el enunciado.
- Estilo homogéneo, `ruff` limpio, sin código muerto ni comentarios genéricos.

## Trazabilidad con la rúbrica

| Criterio | Peso | Planes que lo tocan |
| --- | :-: | --- |
| Orquestación y redes en Docker | 20% | Recuperación del recomendador, arranque lento |
| Agente de limpieza e integración LLM | 25% | Deduplicación, arranque lento, comentarios basura (documentación) |
| Motor de recomendaciones | 25% | Evaluación con paridad, recuperación del recomendador |
| Frontend, UX y funciones LLM | 20% | Reseña confirmada |
| Mensajería asincrónica (RabbitMQ) | 5% | Reseña confirmada |
| Calidad y consistencia del código | 5% | Evaluación con paridad (bloque triplicado), comentarios basura (código muerto) |

## Si el tiempo no alcanza

Se recorta en este orden: concurrencia del LLM (plan 6, queda solo su documentación), luego la deduplicación (plan 4, es latente), luego `EV-5` del plan 3. Nunca se recortan los planes 1 y 2 ni la nueva pasada de arranque.

## Decisiones abiertas por plan

Cada plan las detalla con propuesta, alternativas y efecto. Resumen para aprobar de una vez:

| Plan | Decisiones |
| --- | --- |
| Recuperación del recomendador | RC-1 mecanismo, RC-2 visibilidad, RC-3 dónde vive la supervisión, RC-4 chequeo inicial |
| Reseña confirmada | RO-1 clave de reconciliación, RO-2 cómo se consulta, RO-3 vencimiento, RO-4 texto de estados |
| Evaluación con paridad | EV-1 perfil compartido, EV-2 recorte temporal, EV-3 relleno popular, EV-4 desempate del percentil, EV-5 prueba con señal sintética, EV-6 mitad ciega, EV-7 README |
| Deduplicación sin sinopsis | DD-1 evidencia mínima, DD-2 extensión del clúster único, DD-3 auditoría |
| Comentarios basura | BS-1 regla del agente, BS-2 validación en vivo, BS-3 mínimo de caracteres |
| Arranque lento con LLM | AL-1 estrategia, AL-2 corte con concurrencia, AL-3 procedimiento y evidencia |