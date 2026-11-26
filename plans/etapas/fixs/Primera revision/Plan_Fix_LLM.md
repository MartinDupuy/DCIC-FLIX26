# Plan de implementación: evidencia de uso real del LLM en la imputación

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Fix_LLM_Evidencia.md`.

Hito: que la corrida que evalúe la cátedra pueda demostrar, con datos de `/audit`, que el LLM resolvió la ambigüedad semántica de las reseñas sin rating, y que el sistema nunca presente una imputación léxica como si fuera del LLM.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. No se crea la rama ni se modifica código hasta aprobarlas, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`.

**Rama:** `fix/llm-evidencia` (sale de `main`; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| La procedencia ya existe: `imputation_method` (`llm` o `fallback`) viaja en el contrato y en cada auditoría | `libs/flix_common/.../contracts/audit.py`, `services/cleaning-agent/pipeline.py` (fase 6) |
| El agregado de `data-reader` agrupa por tipo de anomalía, entidad y método | `services/data-reader/main.py` (resumen de auditoría) |
| El tablero cuenta como "LLM" o "fallback" **cualquier** grupo con `imputation_method`, sin mirar `anomaly_type`; las auditorías `unresolvable_rating` también llevan el método, así que se contarían como imputaciones | `frontend/src/componentes/TableroAuditoria.tsx` líneas 25 a 30; `AuditMetricGroup` ya trae `anomaly_type` |
| `.env.example` trae `LLM_API_KEY=your_gemini_api_key_here`. Si se copia sin editar, `api_key_configured` da `true` y el servicio llama a Gemini con una clave inválida | `.env.example`, `services/llm-service/main.py` (`/health`) |
| El compose pasa `LLM_API_KEY: ${LLM_API_KEY:-}`: sin `.env` el servicio arranca sin clave | `docker-compose.yml` |
| El modelo por defecto es el alias `gemini-flash-lite-latest` | `docker-compose.yml`, `.env.example` |
| El README presenta la clave como "configuración opcional" | `README.md` líneas 42 a 53 |
| Los scripts de smoke tienen docstrings con los nombres viejos (`scripts/test_*.py`) | `scripts/smoke_llm_service.py`, `smoke_cleaning_pipeline.py`, `smoke_status_flow.py` |
| El frontend no tiene framework de tests (solo `tsc` y `vite build`) | `frontend/package.json` |

## Requisitos del enunciado que cubre

- §5.2: integración obligatoria de un LLM para al menos una tarea semántica que las reglas no resuelven (rating a partir del texto de reseñas con `rating: null`).
- §5.3: auditoría visualizable con justificaciones del LLM en `/audit`.
- §2: `docker compose up --build` sin pasos manuales (la clave entra por variable de entorno, nunca por pasos sobre el sistema).
- Regla del proyecto: la API key nunca se hardcodea, solo la ve `llm-service` y no llega al navegador.
- Rúbrica: Agente de limpieza e integración LLM (25%); "no usa LLM" cae en nivel insuficiente.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-V1 | Valor de ejemplo en `.env.example` | `LLM_API_KEY=` vacío, con el comentario explicativo | Dejar el marcador y hacer que `llm-service` detecte y rechace el valor de ejemplo (código extra para un caso evitable) | Evita llamadas inútiles con clave inválida y un `/health` engañoso |
| FIX-V2 | Conteo por método en el tablero | Contar `llm` y `fallback` solo para `imputed_rating` y mostrar `unresolvable_rating` en su propia tarjeta | Dejar el conteo actual si la verificación del commit V2 muestra que ya filtra por tipo | §5.3: métricas precisas; evita mostrar no resolubles como imputaciones |
| FIX-V3 | Cómo probar la lógica del tablero sin framework de tests | Extraer el conteo a una función pura (`frontend/src/utilidades/auditoria.ts`) y comprobarla con `npm run build` más la comparación manual contra `/api/audit/summary` | Agregar `vitest` como dependencia de desarrollo (nueva dependencia, requiere consenso) | Sin dependencias nuevas |
| FIX-V4 | Cómo se prueba que hubo imputaciones reales | Extender `scripts/smoke_cleaning_pipeline.py` con `--require-llm`: falla si `imputed_rating` con método `llm` es cero e imprime conteos y 3 justificaciones de ejemplo | Revisar `/audit` a ojo | Prueba reproducible pedida por la rúbrica |
| FIX-V5 | Entrega de la clave a los docentes (ratifica FIX-M2) | Clave fuera del repo, entregada por separado y colocada en `.env`; README con la sección "Evaluación con LLM real" y el texto exacto para el mensaje de entrega; sin clave el sistema degrada y lo muestra | (a) `.env` versionado: viola la regla de no hardcodear; (b) modelo local en la imagen: descartado antes por peso y calidad | Sin clave la corrida no demuestra §5.2; hay que asegurarse de que la cátedra la reciba |
| FIX-V6 | Modelo: alias `latest` o versión fija | Fijar una versión concreta validada con la clave del equipo (verificar el identificador vigente en la documentación del proveedor) en un único lugar | Mantener el alias (evita apagados pero puede cambiar el comportamiento durante la evaluación) | Reproducibilidad de la corrida de evidencia |
| FIX-V7 | Dónde queda la evidencia de la corrida real | Sección "Evidencia de la corrida con LLM" en el README: fecha, modelo, conteos por método y 3 justificaciones, sin la clave | Capturas manuales en `docs/` | La cátedra puede ver el uso del LLM aunque no ejecute con clave |

## Commits

### V1. `fix(infra): .env.example sin clave de ejemplo` [ ]

- **Decisión que lo condiciona:** FIX-V1.
- **Archivos previstos:** `.env.example`, `README.md` (el comando de copia).
- **Subtareas**
  - [ ] `.env.example`: dejar `LLM_API_KEY=` vacío con el comentario de degradación.
  - [ ] README: ajustar la instrucción para que el ejemplo no sugiera un valor.
  - [ ] Confirmar que `.env` sigue en `.gitignore`.
- **Test de validación**
  - `grep -n "^LLM_API_KEY=$" .env.example` devuelve una línea.
  - `cp .env.example .env && docker compose config | grep LLM_API_KEY` muestra la variable vacía; luego `rm .env`.
  - `docker compose up -d --build`: en `docker compose exec llm-service python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health').read())"` aparece `api_key_configured: false`.
  - `git diff --staged` sin secretos.
- **Aprobación del usuario:** [ ] decisión FIX-V1 · [ ] comprobación informada · [ ] mensaje de commit.

### V2. `fix(frontend): contar imputaciones por método sin mezclar no resolubles` [ ]

- **Decisiones que lo condicionan:** FIX-V2, FIX-V3.
- **Archivos previstos:** `frontend/src/utilidades/auditoria.ts` (nuevo), `frontend/src/componentes/TableroAuditoria.tsx`.
- **Subtareas**
  - [ ] Verificar primero con datos reales (`curl -s localhost:8080/api/audit/summary`) si hoy el tablero suma `unresolvable_rating` a la tarjeta de fallback; si no ocurre, cerrar el commit sin cambios de lógica y documentarlo (FIX-V2, alternativa).
  - [ ] Extraer a una función pura `contarImputaciones(breakdown)` que devuelva `{ llm, fallback, noResolubles }` filtrando por `anomaly_type`.
  - [ ] Mostrar `noResolubles` en una tarjeta propia, con las etiquetas "Imputadas por LLM", "Clasificador léxico de contingencia" y "Sin resolver".
  - [ ] Mantener el soporte del formato de objeto del `breakdown` que ya maneja el componente.
- **Test de validación**
  - `cd frontend && npm run build` sin errores de `tsc`.
  - Comparación manual: los números de las tres tarjetas coinciden con la suma por `anomaly_type` y `imputation_method` de `/api/audit/summary` (se documenta el comando `curl` usado).
  - `/audit` se sigue cargando por URL directa y no figura en la navegación (`scripts/smoke_status_flow.py`).
- **Aprobación del usuario:** [ ] decisiones FIX-V2 y FIX-V3 · [ ] comprobación informada · [ ] mensaje de commit.

### V3. `test(cleaning): exigir imputaciones reales por LLM en la corrida de evidencia` [ ]

- **Decisiones que lo condicionan:** FIX-V4.
- **Archivos previstos:** `scripts/smoke_cleaning_pipeline.py`, `services/cleaning-agent/tests/test_audit_consistency.py`.
- **Subtareas**
  - [ ] Función pura `validate_llm_provenance(audit_summary, require_llm)` que devuelve violaciones: sin imputaciones `llm` con `require_llm`; imputaciones `fallback` junto con `llm` se informan pero no fallan; los `unresolvable_rating` no cuentan como imputaciones.
  - [ ] Opción `--require-llm` que invoca la función y termina con código distinto de cero si hay violaciones.
  - [ ] Imprimir conteos por método y 3 justificaciones de ejemplo en formato Markdown listo para el README.
  - [ ] Actualizar los docstrings con los nombres actuales y el modo de ejecución real del script (hoy dicen `scripts/test_*.py`).
- **Test de validación**
  - Tests unitarios de la función pura: todo `llm`; mezcla `llm` y `fallback`; todo `fallback` con y sin `require_llm`; con no resolubles.
  - `python -m pytest -o pythonpath=services/cleaning-agent services/cleaning-agent/tests`, `ruff check scripts services/cleaning-agent`.
  - Docker: corrida con clave y `--require-llm` con salida 0; corrida sin clave y `--require-llm` con salida distinta de cero y mensaje claro.
- **Aprobación del usuario:** [ ] decisión FIX-V4 · [ ] comprobación informada (con y sin clave) · [ ] mensaje de commit.

### V4. `docs(llm): evaluación con clave real y evidencia de la corrida` [ ]

- **Decisiones que lo condicionan:** FIX-V5, FIX-V6, FIX-V7.
- **Archivos previstos:** `README.md`, `.env.example` (versión del modelo), `docker-compose.yml` (si el modelo por defecto cambia, en un único lugar).
- **Subtareas**
  - [ ] Validar con la clave del equipo el modelo fijado (FIX-V6) y registrar el identificador.
  - [ ] README: sección "Evaluación con LLM real" con pasos exactos (`cp .env.example .env`, editar, `docker compose up --build`), la aclaración de que la clave no está en el repo y el texto para el mensaje de entrega.
  - [ ] README: explicar qué se ve en `/audit` con y sin clave y la degradación al fallback.
  - [ ] README: pegar la salida real del script de V3 (fecha, modelo, conteos y 3 justificaciones, sin clave).
  - [ ] Quitar la formulación "configuración opcional" donde oculte el requisito de §5.2.
- **Test de validación**
  - Revisión de lectura del equipo contra §5.2 del enunciado.
  - `git grep -n "AIza" -- .` no encuentra claves; revisar también `git log --all -p -S"AIza" --oneline` antes de entregar.
  - Un clon limpio con `.env` de la clave de prueba termina la curación con imputaciones `llm` en `/audit`.
- **Aprobación del usuario:** [ ] decisiones FIX-V5, V6 y V7 · [ ] comprobación informada · [ ] mensaje de commit.

## Criterio de salida de la rama

1. Un clon sin `.env` arranca desatendido, termina la curación y `/audit` muestra todo como fallback, sin contarlo como LLM.
2. Un clon con la clave imputa con `llm`, `--require-llm` termina con salida 0 y el README tiene la evidencia.
3. El tablero separa imputaciones LLM, léxicas y no resolubles.
4. Sin secretos en el diff ni en el historial.

## Riesgos

- Si la cátedra ejecuta sin clave, la corrida no demuestra §5.2: la mitigación es la entrega de la clave (FIX-V5) y la evidencia del README (FIX-V7).
- Cuota o disponibilidad del proveedor durante la evaluación: el circuito de corte ya degrada al fallback y queda auditado.
- Cambiar de modelo puede alterar las justificaciones: la evidencia se genera después de fijar el modelo.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno en backend. La política de reintentos del proveedor ya se resolvió en `fix/llm-proveedor`.