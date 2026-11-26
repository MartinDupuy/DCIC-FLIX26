# Índice de planes de fixes de la revisión externa

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_Revision_Externa_Indice.md`.

Contexto: contraste de la revisión externa (`DCIC-Flix26_mejoras_priorizadas.md`) con el repositorio y el dataset. Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59 (13 días).

Cada plan sigue el ciclo de `skills/flix-commit-cycle/SKILL.md`: decisiones abiertas, aprobación, implementación, comprobación, aprobación y commit. Todas las decisiones están pendientes.

## Qué entra y qué no

| Ítem de la revisión | Veredicto tras el contraste | Plan |
| --- | --- | --- |
| P0.1 Estado del recomendador | Confirmado | `Plan_Fix_Estado_Recomendador.md` |
| P1.1 Consistencia de auditoría | Confirmado (reabre FIX-R6) | `Plan_Fix_Auditoria_Previa.md` |
| P0.3 Evidencia del LLM | Parcial: la procedencia ya existe; hay un marcador engañoso en `.env.example` y un posible conteo mezclado en el tablero | `Plan_Fix_LLM_Evidencia.md` |
| P0.2 Métricas del recomendador | Premisa refutada (el dataset no tiene señal); se reduce a pruebas de cordura y README honesto | `Plan_Fix_Recomendador_Evaluacion.md` |
| P2.1 No entrenar SVD con peso cero | Confirmado; depende de P0.2 | `Plan_Fix_SVD_Condicional.md` |
| P0.4 Arranque limpio y evidencia | Protocolo del equipo | `Plan_Validacion_Arranque.md` |
| P1.2 Reseñas "ok/nice/good" como basura | **Descartado**: son anomalías inyectadas (85 a 97 apariciones cada una, igual que `none` y `test`); decisión FIX-L5 vigente | sin plan |
| P1.3 Deduplicación sin sinopsis | **Descartado**: ningún grupo título y año carece de sinopsis en el dataset | sin plan |
| P2.3 Simplificar `secrets-init` | **Descartado**: decisión cerrada y verificada (fix de secretos por servicio) | sin plan |
| P1.4, P1.5, P1.6, P1.7, P2.4, P2.5, P2.6 | Fuera de este paquete: menor prioridad o ya cubiertos; se reabren si sobra tiempo tras el congelamiento | sin plan |

## Orden, dependencias y calendario propuesto (a aprobar)

| Orden | Plan | Rama | Depende de | Cierre tentativo |
| --- | --- | --- | --- | --- |
| 1 | Estado del recomendador | `fix/estado-recomendador` | `main` | 26/11 | X
| 2 | Auditoría previa | `fix/auditoria-previa` | `main` (independiente del anterior) | 28/11 | X
| 3 | Evidencia del LLM | `fix/llm-evidencia` | `main`; necesita la clave del equipo | 29/11 | X
| 4 | Evaluación del recomendador | `fix/recomendador-evaluacion` | `main` | 01/12 | X
| 5 | SVD condicional | `fix/recomendador-svd-condicional` | plan 4 | 02/12 | X
| 6 | Validación de arranque, primera pasada | `docs/evidencia-arranque` | planes 1 a 5 integrados | 03/12 | X
| 7 | Congelamiento y pasada final | `docs/evidencia-arranque` | todo | congela 05/12 18:00; pasada final 06 o 07/12 | X

Los planes 1 y 2 tocan servicios distintos (catálogo y agente de limpieza) y pueden avanzar en paralelo en ramas independientes. Los planes 1, 3, 4, 5 y 6 editan el `README.md`: conviene mergear en el orden de la tabla e integrar `main` antes de cada merge para evitar conflictos de texto.

## Reglas heredadas

- Cada commit deja `docker compose up --build` en verde; sin squash ni reescritura de historia; merge `--no-ff` y arranque comprobado desde un clon limpio.
- Credenciales nunca hardcodeadas; `LLM_API_KEY` solo entra por `.env` a `llm-service` y nunca llega al navegador.
- Cada decisión se consensúa antes de implementarse y se alinea con el enunciado.
- Estilo homogéneo, `ruff` limpio, sin código muerto ni dependencias superfluas.
- El entorno de Claude no tiene Docker: las comprobaciones con contenedores las corre el equipo.

## Si el tiempo no alcanza

Se recorta en este orden: SVD condicional (plan 5), luego las pruebas de percentil medio del plan 4 (commit Q3). Nunca se recortan los planes 1, 2 y 3 ni la validación de arranque.