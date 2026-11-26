# Plan de implementación: reseña confirmada tras el HTTP 202 (hallazgo 2.1)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Resena_Confirmada.md`.

Hito: que la interfaz distinga entre "encolada" y "publicada", y que el estado visible se reconcilie con lo realmente persistido en Mongo, también cuando la persistencia demora o falla.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**.

**Rama:** `fix/resena-confirmada` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| Tras `await enviarInteraccion(...)` (HTTP 202) el formulario arma una reseña optimista y llama a `onReviewEnviada` | `frontend/src/componentes/FormularioValoracion.tsx`, `handleSubmit` |
| La página guarda la reseña en `reviewProcesando`, sondea la lista cada 1,5 s y la limpia cuando `res.items` contiene una reseña con el mismo `user_id` | `frontend/src/pages/DetallePelicula.tsx`, `useQuery(['resenas', ...])` |
| La comparación mira solo `res.items`, es decir la página y el orden actuales: si el usuario está en la página 2 o ordena por puntaje, la reseña nueva puede no estar en la lista | `DetallePelicula.tsx` |
| Si el usuario ya tenía una reseña de esa película (re-voto), la vieja coincide por `user_id` y la tarjeta desaparece antes de que se persista el cambio | `DetallePelicula.tsx` |
| No hay vencimiento: si el mensaje termina en `interactions.failed` la tarjeta queda en "procesando" y el sondeo sigue cada 1,5 s para siempre | `DetallePelicula.tsx` |
| `data-writer` guarda `interaction_id` en cada reseña, nueva o actualizada, y publica `review.persisted` en `system.events` | `services/data-writer/consumer.py` |
| `interaction_id` no se expone en ninguna lectura (reader, catálogo, gateway, `UserReviewPublic` ni el tipo `Resena` del frontend) | `grep` sobre `services/`, `libs/` y `frontend/src` |
| El gateway no tiene acceso a RabbitMQ por diseño, así que no puede reenviar `review.persisted` al navegador | tabla de redes del esqueleto |

El título del hallazgo menciona "sin reconciliar con `review.persisted`". Ese evento no puede llegar al navegador sin romper la topología (el gateway no está en `messaging`); la reconciliación correcta es contra el estado persistido en Mongo, que es de lo que `review.persisted` es solo una notificación.

## Requisitos del enunciado que cubre

- §7.4 Interacción unificada con flujo asincrónico (encolado, consumidor desacoplado, persistencia).
- §3 Ingesta asincrónica y resiliencia, sin acoplar el cliente a la base.
- §10 Rúbrica de mensajería (sin pérdida ni estados engañosos) y de frontend (UX y errores).

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| RO-1 | Clave de reconciliación | `interaction_id` (el `idempotency_key` que el formulario ya genera y el backend ya guarda). Una reseña queda confirmada solo si la lectura devuelve ese `interaction_id` | (b) `user_id` y fecha mayor al envío: frágil con relojes distintos. (c) Seguir con `user_id` | Elimina los falsos positivos del re-voto sin tocar el flujo asincrónico |
| RO-2 | Cómo se consulta | Reusar el historial del usuario, `GET /api/users/{user_id}/reviews`, primera página: la reseña recién persistida tiene la fecha más reciente. Se expone `interaction_id` en `UserReviewPublic` y en el contrato de reseñas de reader. A verificar al implementar que el orden por defecto del historial sea por fecha descendente | (b) Endpoint dedicado `GET /api/interactions/{id}` con estado `pending` o `persisted`: más claro, pero agrega una operación RPC nueva al contrato de `data-reader`, un endpoint en `user-service` y otro en el gateway. (c) Seguir comparando contra la lista pública de la película | (a) cambia menos capas y no depende de la paginación de la película. (b) vale la pena solo si se quiere un estado explícito en la API |
| RO-3 | Vencimiento | Tras 30 s sin confirmación la tarjeta pasa a "Aún no confirmada", se corta el sondeo y aparece "Verificar de nuevo" y "Descartar". No se reenvía solo: el upsert por (usuario, película) lo haría seguro, pero reenviar sin que el usuario lo sepa oculta fallas | (b) Sondeo con backoff hasta 2 minutos antes de rendirse. (c) Sin vencimiento | Evita el estado "procesando" eterno, que hoy contradice §7.4 |
| RO-4 | Texto de los estados | "En cola" mientras no esté confirmada (no "publicada"), "Publicada" al confirmarse y "Aún no confirmada" al vencer, con las cadenas en `i18n/mensajes.ts` | Mantener "Procesando" | Mejora la honestidad de la interfaz sin cambiar el flujo |

## Commits

### RO1. `feat(data): exponer interaction_id en las lecturas de reseñas`
- **Rama:** `fix/resena-confirmada`
- **Requisitos:** §7.4, §3.
- **Archivos previstos:** `libs/flix_common/src/flix_common/contracts/data_reader.py` y su test, `services/data-reader/main.py` (proyección), `services/user-service/main.py` (`UserReviewPublic` y mapeo en `/users/{id}/reviews`), `services/api-gateway/main.py` solo si filtra campos, tests de `data-reader` y `user-service`.
- **Comprobación:** tests unitarios con una reseña que trae `interaction_id` y otra del dataset original sin el campo (debe salir `null`, nunca error); `ruff check`; `scripts/smoke_interactions_flow.py` ampliado para afirmar que, tras persistir, el historial devuelve el `interaction_id` enviado.

### RO2. `fix(frontend): reseña confirmada por interaction_id con vencimiento`
- **Archivos previstos:** `frontend/src/componentes/FormularioValoracion.tsx`, `frontend/src/pages/DetallePelicula.tsx`, `frontend/src/hooks/useConfirmacionResena.ts` (nuevo, concentra el sondeo y el vencimiento), `frontend/src/tipos.ts`, `frontend/src/i18n/mensajes.ts`.
- **Alcance:** el formulario entrega el `interaction_id` junto con la reseña en cola; el hook consulta el historial del usuario, compara por `interaction_id`, y expone `en_cola`, `confirmada` y `no_confirmada`; al confirmarse se invalida `['resenas', id]` para refrescar la lista real.
- **Comprobación:** `npm run build` sin errores (el repo no tiene tests de frontend). Con Docker, el equipo prueba: voto normal (aparece "En cola" y luego la reseña real); re-voto sobre una película ya votada (la tarjeta no desaparece hasta que cambia el contenido); voto con la lista ordenada por puntaje y en la página 2; `docker compose stop data-writer`, votar, esperar 30 s y ver "Aún no confirmada", luego `start data-writer` y "Verificar de nuevo".

### RO3. `docs(evidencia): corrida de reseña confirmada`
- **Archivos previstos:** `docs/evidencia/arranque.md` (la prueba D4 ya existente se amplía con el resultado visible en la interfaz).

## Riesgos y criterios de salida

- Si el orden del historial de usuario no es por fecha descendente, RO-2 (a) no encuentra la reseña en la primera página; se detecta al leer `/users/{id}/reviews` y, de ser así, se pasa a la alternativa (b).
- **Criterio de salida:** ninguna reseña queda indefinidamente en "procesando" y un re-voto no se da por confirmado hasta que Mongo refleja el cambio.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- `README.md`: la línea de límites conocidos sobre recomendaciones tras nuevos votos sigue vigente; no cambia con este plan.