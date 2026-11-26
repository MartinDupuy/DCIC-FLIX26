# Plan de validación integral de arranque y evidencia de entrega

Ubicación sugerida en el repo: `plans/etapas/fixs/Plan_Validacion_Arranque.md`.

Hito: demostrar, desde un clon limpio y con salida registrada, que `docker compose up --build` levanta todo sin pasos manuales, que el arranque en frío y el segundo arranque se comportan como pide el enunciado y que el sistema tolera las caídas más probables.

Fecha de hoy: 25/11/2026. Entrega: 08/12/2026 23:59.

> **Estado:** todas las decisiones están **pendientes de aprobación**. Este plan casi no escribe código: es un protocolo de comprobación que corre el **equipo** (el entorno de Claude no tiene Docker) más dos commits de documentación con la evidencia. Se ejecuta dos veces: una vez cerrados los fixes y otra en el congelamiento.

**Rama:** `docs/evidencia-arranque` (sale de `main` después de integrar los otros fixes; un commit por punto, sin squash; merge `--no-ff`).

## Contexto verificado en el repositorio

| Hecho | Dónde |
| --- | --- |
| Suite de red con 57 pruebas y wrapper | `scripts/verify_network.py`, `scripts/verify-network.sh` |
| Scripts de integración y smoke ya existentes | `scripts/smoke_catalog_flow.py`, `smoke_cleaning_pipeline.py`, `smoke_data_layer_roundtrip.py`, `smoke_interactions_flow.py`, `smoke_llm_service.py`, `smoke_status_flow.py` |
| Medición offline de la limpieza y de latencia del recomendador | `scripts/measure_cleaning.py`, `scripts/measure_recommender_latency.py` |
| En el esqueleto, el arranque en frío total tardó 25 s con los servicios vacíos; con todos los servicios hay que medirlo de nuevo | `plans/Plan_del_esqueleto_de_DCIC-Flix26.md` (C11) |
| E7 dejó abiertas dos decisiones: criterio de congelamiento y qué hacer con lo que no llegue | `plans/Plan_de_desarrollo_de_microservicios_DCIC-Flix26.md` |
| Hay scripts de flujo sin renombrar (`test_chat_flow.py`, `test_translation_flow.py`) | `scripts/` |

## Requisitos del enunciado que cubre

- §2: un único comando, sin pasos manuales, desde un clon del repositorio.
- §4.A y §4.B: arranque en frío con limitación de opciones y segundo arranque en pocos segundos.
- §3: aislamiento de redes comprobado.
- §9: README con confirmación de funcionamiento de `/audit`.
- Rúbrica: Orquestación y redes (20 %), más evidencia para las demás.

## Decisiones abiertas

| # | Tema | Propuesta | Alternativas | Efecto en enunciado y rúbrica |
| --- | --- | --- | --- | --- |
| FIX-G1 | Criterio de congelamiento | Congelar funcionalidades el 05/12 a las 18:00; después solo correcciones y documentación, con la segunda ejecución del protocolo el 06 o 07/12 y el 08/12 como colchón | Congelar el 03/12; no congelar | Garantiza que la entrega evaluada es la ensayada |
| FIX-G2 | Dónde se guarda la evidencia | `docs/evidencia/arranque.md` versionado y resumido en el README | Solo en el README; no versionarla | El docente puede revisar los números sin ejecutar |
| FIX-G3 | Entorno de medición | Registrar sistema operativo, CPU, RAM y versiones de Docker y Compose (`docker version`, `docker compose version`) junto a cada tiempo | Sin registro | Los tiempos se interpretan en contexto |
| FIX-G4 | Guía de diagnóstico | Sección breve en el README: `docker compose ps`, logs por servicio y los fallos típicos (puerto 8080 ocupado, importación de Mongo en curso, curación sin clave en fallback) | Sin guía | Reduce fallos de evaluación por causas ajenas al código |
| FIX-G5 | Qué hacer con lo que no llegue | Documentar el alcance real en el README (funciones deseables incompletas, límites conocidos) | Ocultarlo | Coherente con la regla de honestidad de la entrega |

## Protocolo de comprobación

Todas las corridas parten de un clon nuevo (`git clone <url> flix-eval && cd flix-eval`), sin `.env` salvo donde se indica. Antes de empezar: `docker compose down -v` y `docker volume ls` sin volúmenes del proyecto. En cada corrida se anota el tiempo hasta `ready` y el estado de `docker compose ps`.

**Corrida A. Arranque en frío sin clave (fallback)**
1. `docker compose up --build -d`.
2. En paralelo: `python scripts/smoke_status_flow.py --observe` (ver `Plan_Fix_Estado_Recomendador.md`, commit E3).
3. Aprobada si: todo `healthy`; secuencia `cleaning`, `indexing`, `ready`; el frontend bloquea recomendaciones y valoraciones hasta `ready` y se desbloquea sin recargar; `/audit` carga por URL directa, no figura en la navegación y muestra métricas y detalle antes/después; las imputaciones figuran como fallback.
4. `scripts/verify-network.sh` con salida 0.
5. Smokes: `smoke_data_layer_roundtrip.py`, `smoke_catalog_flow.py`, `smoke_cleaning_pipeline.py`, `smoke_interactions_flow.py`.

**Corrida B. Arranque en frío con clave**
1. `cp .env.example .env`, completar `LLM_API_KEY`, `down -v`, `up --build -d`.
2. `python scripts/smoke_cleaning_pipeline.py --require-llm` con salida 0 (ver `Plan_Fix_LLM_Evidencia.md`, commit V3).
3. Probar traducción y chat desde el frontend; confirmar que la clave no aparece en el bundle (`docker compose exec frontend sh -c "grep -r AIza /usr/share/nginx/html || true"` sin resultados) ni en las respuestas del gateway.

**Corrida C. Segundo arranque**
1. Con el sistema de A o B: `docker compose down` y `docker compose up -d` (sin `-v`).
2. Aprobada si: no se repite la limpieza (logs del agente), `ready` en segundos con el tiempo registrado, secretos y datos intactos (conteos de películas y reseñas iguales).

**Corrida D. Caídas**
1. `docker compose stop llm-service` antes de un arranque en frío: la curación termina en tiempo acotado con fallback auditado.
2. `docker kill flix-cleaning-agent` en cada fase de la curación: ver el procedimiento de `Plan_Fix_Auditoria_Previa.md`.
3. `docker compose restart catalog-service` con el sistema `ready`: vuelve a `ready` sin intervención.
4. `docker compose stop data-writer`, emitir un voto desde el frontend, volver a iniciar el servicio: el voto se persiste sin pérdida y una interacción malformada va a la cola de mensajes fallidos (según `smoke_interactions_flow.py`).

**Corrida E. Higiene de entrega**
1. `ruff check .` sin errores.
2. Tests por componente: `python -m pytest libs/flix_common` y, para cada servicio, `python -m pytest -o pythonpath=services/<servicio> services/<servicio>/tests`.
3. `docker compose config -q`; `git status` limpio; `.env` ignorado.
4. Sin secretos: `git grep -n "AIza" -- .` y `git log --all -p -S"AIza" --oneline` sin resultados; revisar que `.env.example` solo tenga `LLM_API_KEY=` y, si se aprueba, el modelo.
5. Checklist del enunciado punto por punto contra el README (§2 a §9).

## Commits

### G1. `docs(readme): guía de diagnóstico de arranque` [ ]

- **Decisiones que lo condicionan:** FIX-G4, FIX-G5.
- **Archivos previstos:** `README.md`.
- **Subtareas**
  - [ ] Sección "Diagnóstico" con los comandos y los fallos típicos de FIX-G4.
  - [ ] Sección "Alcance real" con lo que no llegó o llegó parcial (FIX-G5).
- **Test de validación:** el equipo sigue la guía en un clon limpio y comprueba que cada comando existe y da la salida descrita.
- **Aprobación del usuario:** [ ] decisiones FIX-G4 y FIX-G5 · [ ] comprobación informada · [ ] mensaje de commit.

### G2. `docs: evidencia de arranque en frío y segundo arranque` [ ]

- **Decisiones que lo condicionan:** FIX-G2, FIX-G3.
- **Archivos previstos:** `docs/evidencia/arranque.md` (nuevo), `README.md` (resumen y enlace).
- **Subtareas**
  - [ ] Ejecutar las corridas A a E y volcar: fecha, entorno (FIX-G3), tiempo hasta `ready` en frío y en segundo arranque, salida resumida de `verify-network`, de las smokes y de `--observe`, y el resultado de cada caída de la corrida D.
  - [ ] Pegar el bloque de evidencia del LLM de `Plan_Fix_LLM_Evidencia.md` si corresponde.
  - [ ] README: tabla corta con los tiempos y el enlace al documento.
- **Test de validación:** todos los criterios de aprobación de las corridas A a E cumplidos o, si alguno falla, abierto como fix antes de continuar; las cifras del documento coinciden con las salidas registradas.
- **Aprobación del usuario:** [ ] decisiones FIX-G2 y FIX-G3 · [ ] salidas de las corridas informadas · [ ] mensaje de commit.

### G3. `docs: evidencia final tras el congelamiento` [ ]

- **Decisión que lo condiciona:** FIX-G1.
- **Archivos previstos:** `docs/evidencia/arranque.md`, `README.md`.
- **Subtareas**
  - [ ] Repetir las corridas A, C, D y E sobre el commit congelado, desde un clon nuevo de `main`.
  - [ ] Actualizar fecha, hash del commit evaluado y tiempos.
  - [ ] Renombrar `scripts/test_chat_flow.py` y `scripts/test_translation_flow.py` a `smoke_*.py` si no se hizo antes y actualizar sus referencias.
- **Test de validación:** salida 0 en todas las corridas sobre el hash registrado; el hash coincide con `git rev-parse HEAD` de `main`.
- **Aprobación del usuario:** [ ] decisión FIX-G1 · [ ] corridas finales informadas · [ ] mensaje de commit.

## Criterio de salida

- Corridas A a E aprobadas sobre el commit de entrega, con evidencia versionada.
- `main` desde un clon limpio levanta todo con `docker compose up --build` sin pasos manuales.
- README con confirmación de `/audit`, diagnóstico y alcance real.

## Riesgos

- Los tiempos de arranque dependen de la máquina y de la red (descarga de imágenes); por eso se registran con su entorno.
- Si una corrida revela un defecto tarde, el congelamiento obliga a corregir solo lo necesario y repetir A, C, D y E.
- El 08/12 solo es colchón: la última corrida completa debe terminar el 07/12.

## Cambios necesarios en otros servicios (anotados, no implementados acá)

- Ninguno por sí mismo; los defectos que aparezcan se abren como fixes con su propio plan.