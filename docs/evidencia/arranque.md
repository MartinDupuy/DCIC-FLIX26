# Evidencia de Validación de Arranque y Tolerancia a Fallos

> **Fecha de ejecución:** `2026-11-26`  
> **Rama / Commit base:** `docs/evidencia-arranque` (sobre `main` `92c0d2f`)  
> **Estado:** Primera pasada completa (pre-congelamiento).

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
| **A** | Arranque en frío sin `.env` (fallback) | **56.34 s** (`up --build -d` + `--observe`; `cleaning` -> `indexing`: `3.27 s`, `indexing` -> `ready`: `12.64 s` en `/api/status`) | 11/11 `healthy` / `exited (0)` | **Aprobada con hallazgo** (ver §6) |
| **B** | Arranque en frío con `.env` (`LLM_API_KEY` activa) | **811.53 s** de curación en `cleaning-agent` (`~13.5 min`, supera timeout de 120 s de `--observe`) | 11/11 `healthy` / `exited (0)` | **Aprobada** |
| **C** | Segundo arranque (`down` + `up -d` sin `-v`) | **29.28 s** (`up -d` + `--observe`; `recommender-service` indexó en **9.69 s**) | 11/11 `healthy` / `exited (0)` | **Aprobada** |

---

## 3. Detalle por Corrida

### Corrida A — Arranque en frío sin clave (fallback)
- **`verify_network.py`:** **76 pruebas exitosas, 0 fallidas** (aislamiento de redes `edge`, `backend`, `messaging`, `data`, `egress`, puertos y secretos por servicio).
- **`smoke_catalog_flow.py`:** **PASS** (19.153 películas, 25 géneros, paginación, filtros, búsqueda, detalle, 404 y `/api/audit` no expuesta en gateway).
- **`smoke_cleaning_pipeline.py`:** **PASS** (`llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`).
- **`smoke_interactions_flow.py`:** Pasos 1–4 **PASS** (`GET /api/users` sin emails, rechazos 422, guardia `ready`, ingesta HTTP 202 y upsert). Paso 5 falló en aserción estática obsoleta (`mongo_writer_password` en `docker-compose.yml`, migrado a volúmenes de `secrets-init`).
- **`smoke_data_layer_roundtrip.py`:** Requiere ejecutarse dentro de la red Docker (en host no existe `/run/secrets/catalog_token`).

### Corrida B — Arranque en frío con clave Gemini
- **`smoke_cleaning_pipeline.py --require-llm`:** **PASS**
  - **Imputadas por LLM (`llm`):** `2130`
  - **Imputadas por contingencia (`fallback`):** `0`
  - **No resolubles (`unresolvable_rating`):** `0`
  - **Ejemplos de justificaciones registradas:**
    1. `review=6af3753e68313c9a2da09b57` -> rating `3`: *"Película regular o aceptable para pasar el rato, con ritmo irregular pero pasable."*
    2. `review=6af3753e68313c9a2da09b60` -> rating `3`: *"Critica tibia que destaca lo visual pero lamenta la falta de profundidad emocional."*
    3. `review=6af3753e68313c9a2da09b65` -> rating `4`: *"Muy buena dirección y estilo visual, generando una experiencia entretenida y sólida."*
- **`test_chat_flow.py`:** **6/6 PASS** (estado, 422, anti-alucinación en 3 recomendaciones, fuera de dominio, multi-turno y aislamiento de credenciales).
- **`test_translation_flow.py`:** **PASS** (traducción HTTP 200, rechazo 422, aislamiento de `LLM_API_KEY` y `llm_service_token`).
- **Bundle del frontend (`grep -r AIza /usr/share/nginx/html || true`):** Sin coincidencias.

### Corrida C — Segundo arranque (persistencia)
- **`cleaning-agent`:** Log `Warm start detectado: el catálogo ya se encuentra curado y consolidado` (no repite limpieza).
- **Conteos preservados:** `19153` películas en catálogo; `recommender-service` reconstruyó índices en **9.690 s** (omitiendo PureSVD).
- **`smoke_status_flow.py --observe`:** `phase='ready'`, `HTTP 200` con 10 ítems para `usr_0001`.

---

## 4. Corrida D — Tolerancia a Caídas

| Escenario | Acción | Resultado observado |
| :--- | :--- | :--- |
| **D1. Caída de `llm-service` antes de curar** | `docker compose down -v`, `up -d` y `docker compose stop llm-service` | **PASS:** tras 2 timeouts consecutivos, `cleaning-agent` activó fallback léxico y completó la curación en **108.48 s** (`llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`). |
| **D2. Caída de `cleaning-agent` por fase** | Validado en la suite automatizada de Plan 2 (`fix/auditoria-previa`) | **PASS:** reanudación por checkpoint sin duplicar auditoría. |
| **D3. Reinicio de `catalog-service` en `ready`** | `docker compose restart catalog-service` | **PASS:** reconcilió `phase='ready'` y `GET /api/users/usr_0001/recommendations` devolvió `HTTP 200` sin intervención. |
| **D4. Caída de `data-writer` durante votación** | `docker compose stop data-writer`, `POST /api/interactions`, `start data-writer` | **PASS:** `POST` aceptado con `HTTP 202`; tras reiniciar `data-writer`, la reseña se persistió en MongoDB sin pérdida. |

---

## 5. Corrida E — Higiene de Entrega

- **`python -m ruff check .`:** Sin errores en `libs/` ni en ninguno de los 8 `services/`; 7 advertencias `E501` pendientes únicamente en `scripts/test_chat_flow.py` y `scripts/test_translation_flow.py`.
- **`pytest` por componente:**
  - `libs/flix_common`: **106 passed**
  - `api-gateway`: **45 passed**
  - `catalog-service`: **46 passed**
  - `cleaning-agent`: **100% passed**
  - `data-reader`: **100% passed**
  - `data-writer`: **100% passed**
  - `llm-service`: **100% passed**
  - `recommender-service`: **77 passed**
  - `user-service`: **41 passed**
- **`docker compose config -q`:** Exit code `0` (`COMPOSE_CONFIG_OK`).
- **Búsqueda de secretos (`git grep -n "AIza" -- .`):** Sin claves filtradas (solo patrones de verificación en documentación/tests).

---

## 6. Hallazgos abiertos para corrección previa al congelamiento

1. **Transición prematura a `ready` durante arranque en frío (Corrida A y D1):** En `smoke_status_flow.py --observe`, `/api/status` reportó `phase='ready'` ~10 s después de iniciar `indexing`, mientras `recommender-service` seguía construyendo sus índices (tardó ~19 s en total), provocando un `HTTP 503 RECOMMENDER_NOT_READY` inmediato en `GET /users/usr_0001/recommendations` hasta que el recomendador terminó segundos después.
2. **Aserción estática desactualizada en `scripts/smoke_interactions_flow.py`:** La verificación final de arquitectura busca `mongo_writer_password` literal en `docker-compose.yml`, pero las credenciales ahora se montan mediante volúmenes de `secrets-init`.
3. **Largo de línea `E501` en `scripts/test_chat_flow.py` y `scripts/test_translation_flow.py`:** 7 líneas superan 100 caracteres.
