# Evidencia de Validación de Arranque y Tolerancia a Fallos

> **Fecha de ejecución:** `2026-11-26`  
> **Commit evaluado (`main` tras Planes 1–6):** `eb801d6` (desde clon limpio de `origin/main`)  
> **Estado:** Pasada final aprobada (Corridas A, C, D1, D3, D4, D5 y E en verde; Corrida B validada con clave Gemini y `LLM_CONCURRENCY=4`).

---

## 1. Entorno de Medición (FIX-G3)

| Parámetro | Valor |
| :--- | :--- |
| **Sistema Operativo** | `Windows-11-10.0.26300-SP0` |
| **CPU** | 28 hilos lógicos |
| **RAM** | ~31.7 GiB |
| **Docker Engine** | `29.8.2` |
| **Docker Compose** | `v5.6.0` |

---

## 2. Resumen de Corridas de Arranque

| Corrida | Escenario | Tiempo total hasta `ready` | Estado de servicios | Resultado |
| :--- | :--- | :---: | :--- | :--- |
| **A** | Arranque en frío sin `.env` (fallback, clon limpio `eb801d6`) | **49.41 s** (`up --build -d` + `--observe`; `cleaning` -> `indexing`: `3.74 s`, `indexing` -> `ready`: `13.36 s`) | 11/11 `healthy` / `exited (0)` | **Aprobada** (`HTTP 200` al primer `ready`) |
| **A-Local** | Arranque en frío sin `.env` con **Ollama local (`qwen2.5:1.5b`)** | **336.17 s** (`--observe`; **374.14 s** totales incl. descarga de `qwen2.5:1.5b` y presupuesto `300 s`) | 12/12 `healthy` / `exited (0)` | **Aprobada** (`llm: 132`, `83/83` red, `OLLAMA_MEM=3.111 GiB`) |
| **B** | Arranque en frío con `.env` (`LLM_API_KEY` activa, `LLM_CONCURRENCY=4`) | **178.82 s** (`--observe`; curación en `cleaning-agent`: **184.05 s**, ~`3 min`, frente a `811.53 s` secuenciales previos) | 11/11 `healthy` / `exited (0)` | **Aprobada** |
| **C** | Segundo arranque (`down` + `up -d` sin `-v`, clon limpio `eb801d6`) | **33.74 s** (`up -d` + `--observe`, `0.00 s` ya `ready`) | 12/12 `healthy` / `exited (0)` | **Aprobada** |

> **Observación recomendada:** Para acompañar un arranque en frío sin falsos positivos de timeout durante la fase 6, usar `python scripts/smoke_status_flow.py --observe --timeout 300` cuando hay `LLM_API_KEY` activa (o `--timeout 120` sin clave).

---

## 3. Detalle por Corrida

### Corrida A — Arranque en frío sin clave (fallback)
- **`verify_network.py`:** **76 pruebas exitosas, 0 fallidas** (aislamiento de redes `edge`, `backend`, `messaging`, `data`, `egress`, puertos y secretos por servicio).
- **`smoke_catalog_flow.py`:** **PASS** (19.153 películas, 25 géneros, paginación, filtros, búsqueda, detalle, 404 y `/api/audit` no expuesta en gateway).
- **`smoke_cleaning_pipeline.py`:** **PASS** (`llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`).
- **`smoke_interactions_flow.py`:** **PASS** (`[1/4]` a `[4/4]`: `GET /api/users` sin emails, rechazos 422, guardia `ready`, ingesta HTTP 202 y upsert).
- **`smoke_data_layer_roundtrip.py`:** Requiere ejecutarse dentro de la red Docker (en host no existe `/run/secrets/catalog_token`).

### Corrida B — Arranque en frío con clave Gemini (`LLM_CONCURRENCY=4`)
- **`smoke_status_flow.py --observe --timeout 600`:** **PASS** (`cleaning` -> `indexing` en `169.13 s`, `indexing` -> `ready` en `178.82 s`, `HTTP 200` al primer `ready` con 10 ítems para `usr_0001`).
- **`smoke_cleaning_pipeline.py --require-llm`:** **PASS**
  - **Imputadas por LLM (`llm`):** `1320`
  - **Imputadas por contingencia (`fallback`):** `360`
  - **No resolubles (`unresolvable_rating`):** `450`
  - **Ejemplos de justificaciones registradas:**
    1. `review=6af3753e68313c9a2da09b57` -> rating `3`: *"Película aceptable con altibajos en el ritmo, buena para pasar el rato."*
    2. `review=6af3753e68313c9a2da09b60` -> rating `3`: *"Visualmente atractiva pero carece de profundidad emocional."*
    3. `review=6af3753e68313c9a2da09b65` -> rating `4`: *"Dirección impresionante, gran estilo visual y excelente ritmo."*
- **`smoke_chat_flow.py`:** **6/6 PASS** (estado, 422, anti-alucinación en 3 recomendaciones, fuera de dominio, multi-turno y aislamiento de credenciales).
- **`smoke_translation_flow.py`:** **PASS** (traducción HTTP 200, rechazo 422, aislamiento de `LLM_API_KEY` y `llm_service_token`).
- **Bundle del frontend (`grep -r AIza /usr/share/nginx/html || true`):** Sin coincidencias.

### Corrida C — Segundo arranque (persistencia)
- **`cleaning-agent`:** Log `Warm start detectado: el catálogo ya se encuentra curado y consolidado` (no repite limpieza).
- **Conteos preservados:** `19153` películas en catálogo; `recommender-service` reconstruyó índices en **9.690 s** (omitiendo PureSVD).
- **`smoke_status_flow.py --observe`:** `phase='ready'`, `HTTP 200` con 10 ítems para `usr_0001`.

---

## 4. Corrida D — Tolerancia a Caídas

| Escenario | Acción | Resultado observado |
| :--- | :--- | :--- |
| **D1. Caída de `llm-service` antes de curar** | `docker compose down -v`, `up -d` y `docker compose stop llm-service` | **PASS:** tras 2 timeouts consecutivos en orden de envío (`LLM_CONCURRENCY=4`), `cleaning-agent` abrió el circuito, canceló lotes pendientes, activó fallback léxico y completó hasta `ready` en **56.83 s** (`--observe`, `llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`, `HTTP 200` al primer `ready`). |
| **D1-Ollama. Caída de `ollama` antes de curar** | `docker compose down -v`, `up -d` y `docker compose stop ollama` | **PASS:** `llm-service` detectó `ollama` inalcanzable al preparar el modelo, emitió `MODEL_NOT_READY` inmediato y `cleaning-agent` completó hasta `ready` en **14.36 s** (`--observe`, `llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`). |
| **D2. Caída de `cleaning-agent` por fase** | Validado en la suite automatizada de Plan 2 (`fix/auditoria-previa`) | **PASS:** reanudación por checkpoint sin duplicar auditoría. |
| **D3. Reinicio de `catalog-service` en `ready`** | `docker compose restart catalog-service` | **PASS:** reconcilió `phase='ready'` en **0.52 s** (`--observe`) y `GET /api/users/usr_0001/recommendations` devolvió `HTTP 200` (`10` ítems) sin intervención. |
| **D4. Caída de `data-writer` durante votación** | `docker compose stop data-writer`, `POST /api/interactions`, `start data-writer` | **PASS:** `POST` aceptado con `HTTP 202`; consulta `?interaction_id=<uuid>` devolvió `total=0` con `data-writer` detenido y `total=1` tras iniciarlo, confirmando la reconciliación por `interaction_id`. |
| **D5. Caída de `data-reader` durante reinicio de `recommender-service`** | `docker compose stop data-reader`, `docker compose restart recommender-service`, luego `docker compose start data-reader` | **PASS:** durante la caída el chequeo inicial reintentó con backoff; al volver `data-reader`, `recommender-service` recuperó `GET /api/users/usr_0001/recommendations` con `HTTP 200` automáticamente sin intervención manual. |

---

## 5. Corrida E — Higiene de Entrega

- **`python -m ruff check .`:** **All checks passed!** (0 errores en `libs/`, `services/` y `scripts/`).
- **`pytest` por componente (`520 passed` en total):**
  - `libs/flix_common`: **107 passed**
  - `api-gateway`: **45 passed**
  - `catalog-service`: **46 passed**
  - `cleaning-agent`: **67 passed**
  - `data-reader`: **41 passed**
  - `data-writer`: **28 passed**
  - `llm-service`: **56 passed**
  - `recommender-service`: **89 passed**
  - `user-service`: **41 passed**
- **Build de frontend (`npm run build`):** `590` módulos transformados (`tsc && vite build` en `1.75 s`).
- **`docker compose config -q`:** Exit code `0` (`COMPOSE_CONFIG_OK`).
- **Búsqueda de secretos (`git grep -n "AIza" -- .`):** Sin claves filtradas (solo patrones de verificación en documentación/tests).

---

## 6. Resolución de hallazgos previos

1. **Transición prematura a `ready` (`fix/indexacion-unica`):** Corregido en `services/recommender-service/consumer.py` disparando `trigger_indexing` únicamente ante `lifecycle.data.ready` (una sola línea `building` en arranque en frío; `smoke_status_flow.py --observe` pasa sin violaciones y obtiene `HTTP 200` en el primer `ready`).
2. **`scripts/smoke_interactions_flow.py`:** Eliminado el paso 5 obsoleto (`mongo_writer_password` literal), renumerado a `[1/4]`–`[4/4]`.
3. **Ruff `E501` y nombres de scripts:** Líneas largas envueltas y scripts renombrados a `scripts/smoke_chat_flow.py` y `scripts/smoke_translation_flow.py`.
