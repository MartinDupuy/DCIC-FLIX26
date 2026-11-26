# Plan de implementación: comentarios basura y validación de reseñas (hallazgo 2.4)

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Comentarios_Basura.md`.

Hito: dejar documentada y acotada la regla que trata `ok`, `nice` y `good` como basura en el agente, y eliminar la validación duplicada e inalcanzable en `user-service` y en el frontend.

Fecha de hoy: 26/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** decisiones **pendientes de aprobación**.

**Rama:** `fix/comentarios-validacion` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| `TRASH_PATTERNS` del agente incluye `ok`, `nice`, `good`, `idk`, `movie` y `1234` bajo el comentario "FIX-L5"; el contraste previo registró entre 85 y 97 apariciones de cada una como anomalías inyectadas | `services/cleaning-agent/rules/reviews.py`, `Plan_Fix_Revision_Externa.md` |
| Cada reseña con comentario basura se purga completa, voto incluido | `reviews.py`, `Plan_Fix_Revision_Critica.md` (FIX-L5) |
| `user-service` y el frontend exigen un comentario de al menos 10 caracteres | `services/user-service/main.py`, `validate_comment`; `FormularioValoracion.tsx`, `validarFormulario` |
| Con ese mínimo, todos los patrones de menos de 10 caracteres son inalcanzables: `n/a`, `na`, `-`, `--`, `---`, `asdf`, `prueba`, `ok`, `nice`, `good`, `idk`, `movie`, `1234` | ambos archivos |
| Los patrones que sí se alcanzan son `no comment` (10 caracteres), `sin comentario` y `no hay comentario`, además de la expresión de solo símbolos | ambos archivos |
| Existen tres listas distintas: la del agente (con `none`, `null`, `test`, `...`, entre otras), la de `user-service` y la del frontend, con contenidos que ya divergen | `reviews.py`, `main.py`, `FormularioValoracion.tsx` |
| Un usuario real puede publicar `good movie` (10 caracteres) pero no `Loved it!` (9) | mismas validaciones |

**Lectura del hallazgo:** la preocupación de que "en un sistema real bloquearían comentarios breves legítimos" es cierta para el agente, que opera solo sobre el dataset de la cátedra; para usuarios en vivo, lo que bloquea comentarios cortos es el mínimo de 10 caracteres, no la lista. Los patrones cortos de la validación en vivo son código muerto, y las tres listas copiadas son un riesgo de inconsistencia.

## Requisitos del enunciado que cubre

- §5.1 Purgar o clasificar comentarios spam o basura.
- §7.4 El usuario califica y escribe su reseña en la misma acción.
- Rúbrica: Calidad y consistencia del código (5%): sin código muerto ni duplicación sin revisar.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| BS-1 | Regla del agente | Mantener FIX-L5 tal cual (decisión aprobada, justificada por anomalías inyectadas) y documentar en el README la regla, su justificación y su alcance: aplica al dataset de la cátedra, no a comentarios de usuarios en vivo | (b) Purgar solo el comentario y conservar el voto: devuelve unas 537 reseñas con rating válido al recomendador y exige `unset` de `comment` en el writer; cambia las métricas de `/audit`. (c) Sacar `ok`, `nice` y `good` de la lista: reintroduce anomalías inyectadas | (a) no cambia métricas ni código del agente. (b) y (c) obligan a rehacer la medición y la coherencia de `/audit` |
| BS-2 | Validación en vivo | Dejar en `user-service` y en el frontend solo lo alcanzable: longitud (10 a 1000), expresión de solo símbolos y las tres frases multipalabra | (b) Mantener las listas completas por prudencia: conserva código muerto. (c) Compartir una lista única desde `flix_common`: el frontend no puede importarla y el agente tiene otra semántica | Mismo comportamiento observable, menos código; la lista del agente queda como única lista de anomalías del dataset |
| BS-3 | Mínimo de caracteres | Mantener 10: el enunciado pide una reseña, y el mínimo es lo que filtra la basura de verdad | Bajar a 5 para permitir comentarios cortos legítimos, y entonces conservar `ok`, `nice` y `good` en la validación | Bajar el mínimo reabre la discusión que BS-2 cierra; solo conviene si el equipo valora más los comentarios breves |

## Commits

### BS1. `refactor(user): validación de comentario sin patrones inalcanzables`
- **Rama:** `fix/comentarios-validacion`
- **Archivos previstos:** `services/user-service/main.py`, `services/user-service/tests/test_interactions.py`.
- **Comprobación:** tests: `ok`, `good` y similares siguen rechazados por longitud (mismo código 422 y mismo mensaje de longitud); `no comment`, `sin comentario`, `no hay comentario` y `??????????` rechazados por contenido; un comentario válido de 10 o más caracteres pasa. `ruff check`. `scripts/smoke_interactions_flow.py` sigue en verde (equipo, con Docker).

### BS2. `refactor(frontend): validación alineada con user-service`
- **Archivos previstos:** `frontend/src/componentes/FormularioValoracion.tsx`.
- **Comprobación:** `npm run build` sin errores; el formulario muestra los mismos mensajes para comentario corto, largo, frases vacías y símbolos.

### BS3. `docs(readme): alcance de la regla de comentarios basura`
- **Archivos previstos:** `README.md`.
- **Comprobación:** el texto indica qué comentarios purga el agente, por qué (anomalías inyectadas, con la cifra del dataset), que no aplica a usuarios en vivo y qué valida `user-service`.

## Riesgos y criterios de salida

- Riesgo bajo: no cambia el agente ni el comportamiento observable. Si el equipo elige BS-1 (b) o (c), el plan crece: hay que repetir `scripts/measure_cleaning.py`, actualizar `test_audit_consistency.py` y revisar `/audit`, y deja de ser un fix de bajo costo.
- **Criterio de salida:** una sola lista de anomalías del dataset (la del agente), validación en vivo sin código muerto y regla documentada con su justificación.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno.