# DCIC-Flix26

Plataforma de streaming y recomendación de películas del DCIC. Esqueleto distribuido de microservicios basado en eventos con Docker Compose.

---

## 📋 Requisitos previos

- **Docker** 24.0+ y **Docker Compose** v2.20+
- **Recursos para el LLM local por defecto (`ollama/ollama:0.40.18` + `qwen2.5:1.5b`):**
  - **RAM:** mínimo **4 GiB** libres para Docker Desktop/Engine (consumo medido de `flix-ollama`: **3.11 GiB**, liberado tras inactividad con `OLLAMA_KEEP_ALIVE=30s`).
  - **Disco:** ~**2 GiB** libres para la imagen de Ollama y el volumen persistente `ollama_models` (`qwen2.5:1.5b` ocupa ~986 MB).
  - **Red:** conexión a internet únicamente en el **primer arranque en frío** sin `.env` para descargar el modelo; los arranques posteriores reutilizan `ollama_models` sin descargar de nuevo (ejecutar `docker compose down -v` borra ese volumen).
- **Python** 3.10+ (opcional, para ejecutar la suite de verificación de redes y smokes en el host)

---

## 🚀 Inicio rápido

### 1. Clonar y arrancar en frío

```bash
# Arrancar todos los servicios desde cero construyendo las imágenes
docker compose up --build -d
```

El arranque inicial es 100% desatendido:
1. `secrets-init` genera 14 secretos criptográficos seguros en el volumen maestro `secrets_master` y los distribuye a volúmenes dedicados por servicio siguiendo el principio de mínimo privilegio.
2. `mongo` importa automáticamente las 19.842 películas y 61.488 reseñas y crea los usuarios con roles `reader_user` (solo lectura) y `writer_user` (lectura y escritura).
3. `rabbitmq` inicializa y `broker-init` configura los exchanges (`system.events`, `interactions`, `llm`), las 6 colas de mensajería y ciclo de vida, y crea los usuarios para cada servicio con mínimo privilegio.
4. Todos los microservicios arrancan en el orden correcto guiados por sus condiciones de salud (`service_healthy`).

### 2. Acceso a la aplicación

- **Frontend (SPA en React + Nginx):** [http://localhost:8080](http://localhost:8080)
- **Dashboard de estado:** [http://localhost:8080/](http://localhost:8080/)
- **Panel de auditoría:** [http://localhost:8080/audit](http://localhost:8080/audit)
- **Estado del API Gateway (vía proxy inverso):** [http://localhost:8080/api/status](http://localhost:8080/api/status)

> **Nota:** El puerto `8080` del frontend es el **único** puerto expuesto hacia el host en todo el sistema. Las bases de datos, el broker de mensajería y los servicios de dominio están totalmente aislados dentro de redes Docker internas.

---

## 🤖 Configuración del Proveedor LLM y Degradación Elegante

La plataforma soporta inferencia semántica (§5.2), traducción (E6a) y chat cinéfilo (E6b) mediante dos proveedores intercambiables bajo la misma interfaz (`LlmProvider`):

1. **Modo por defecto sin `.env` ni `LLM_API_KEY` (Ollama local — §2 y §5.2):**
   - Con `docker compose up --build -d` desde un clon limpio y sin archivo `.env`, `llm-service` selecciona automáticamente el servicio local **`ollama`** (`ollama/ollama:0.40.18`, modelo **`qwen2.5:1.5b`**), en la red `egress` sin puertos expuestos al host.
   - En el primer arranque, `llm-service` descarga `qwen2.5:1.5b` en segundo plano al volumen `ollama_models` (el banner de la UI muestra *"Preparando modelo"* con el progreso) sin bloquear el catálogo, y comienza a consumir `llm.requests` apenas el modelo queda verificado (`model_ready: true`).
   - En los arranques siguientes (`docker compose down && docker compose up -d`), el modelo ya está en `ollama_models` y no se vuelve a descargar. Nota: la calidad de traducción y chat con el SLM local de 1.5B es menor que con Gemini.
2. **Cambio opcional a Google Gemini (con clave de API):**
   ```bash
   cp .env.example .env
   # Editar .env y definir LLM_API_KEY=<clave_entregada_por_separado>
   docker compose down -v && docker compose up --build -d
   ```
   Si `LLM_API_KEY` está definida, `llm-service` cambia automáticamente a **`gemini`** (sin tocar el resto de los servicios). La clave ingresa únicamente a `llm-service` y nunca llega al navegador ni a otros contenedores.
3. **Topes, degradación elegante y auditoría en `/audit`:**
   - **Presupuesto y timeouts:** `cleaning-agent` acota la espera por lote (`LLM_BATCH_TIMEOUT=240s`, `LLM_BATCH_SIZE=10`) y el presupuesto global (`LLM_TOTAL_BUDGET_SEC=300s`). Si el presupuesto vence o si `ollama`/internet fallan en el primer arranque (`MODEL_NOT_READY`), activa el *circuit breaker* y delega las reseñas restantes al clasificador léxico de contingencia (`imputation_method: "fallback"`), garantizando que el sistema llegue siempre a `ready`.
   - **Tablero `/audit`:** Separa explícitamente **Imputadas por LLM** (auditando `llm_provider`, `llm_model` y `llm_justification` por registro), **Clasificador léxico de contingencia** (`fallback`, nunca contado como LLM) y **Sin resolver** (`unresolvable_rating`).
4. **Tiempos medidos y verificación reproducible:**
   - **Arranque en frío sin `.env` (Ollama `qwen2.5:1.5b`):** **336.17 s** en `--observe` (**374.14 s** totales incluyendo descarga del modelo; `llm: 132` en presupuesto `300 s`, `fallback: 868`, `unresolvable_rating: 1130`).
   - **Arranque en frío con `LLM_API_KEY` (Gemini, `LLM_CONCURRENCY=4`):** **178.82 s** en `--observe` (`184.05 s` de curación; `llm: 1320`, `fallback: 360` por *rate limit* 429, `unresolvable_rating: 450`).
   - **Arranque en caliente (volúmenes preservados):** **33.74 s** totales (`0.00 s` ya `ready`).
   - **Falla simulada (`ollama` detenido / sin internet en descarga):** `ready` en **14.36 s** vía fallback léxico (`llm: 0`, `fallback: 930`, `unresolvable_rating: 1200`).
   - **Comandos de observación y verificación:**
     - `python scripts/smoke_status_flow.py --observe --timeout 600` (sin `.env` con Ollama) o `--timeout 300` (con `LLM_API_KEY`).
     - `python scripts/smoke_cleaning_pipeline.py --require-llm` (valida `llm > 0` y lista 3 justificaciones de ejemplo).

---

## 🛑 Detención y persistencia

### Detener preservando volúmenes (segundo arranque rápido)

```bash
docker compose down
```

Al volver a ejecutar `docker compose up -d`:
- Las contraseñas en los volúmenes de secretos (`secrets_master`, `secrets_mongo`, etc.) persisten intactas (mismos hashes).
- Los datos de MongoDB en `mongo_data` y las colas de RabbitMQ en `rabbitmq_data` no se pierden ni se reimportan.

### Reinicio limpio desde cero

Para destruir los volúmenes, secretos y bases de datos y volver al estado inicial puro:

```bash
docker compose down -v
docker compose up --build -d
```

---

## 🛠️ Diagnóstico de Arranque

Comandos básicos para inspeccionar el estado del stack:

```bash
# Verificar estado de contenedores (todos deben estar healthy o exited 0 en init)
docker compose ps

# Consultar logs por servicio
docker compose logs -f cleaning-agent
docker compose logs -f recommender-service
docker compose logs -f catalog-service
docker compose logs -f llm-service
```

Fallos típicos y cómo resolverlos:
- **Puerto `8080` ocupado:** Si `frontend` falla al enlazar `0.0.0.0:8080`, liberar el proceso local que usa ese puerto o ajustar el mapeo en `docker-compose.yml`.
- **Importación de MongoDB o curación en curso:** En el primer arranque (`down -v`), `mongo` importa los archivos `.json.gz` y `cleaning-agent` ejecuta las 6 fases de curación antes de que `recommender-service` pase a `ready`. Durante esa ventana (`cleaning` $\rightarrow$ `indexing`), `/api/status` muestra el progreso y el frontend bloquea recomendaciones y valoraciones hasta `ready`.
- **Curación sin `LLM_API_KEY` (modo fallback):** Si no existe `.env` o no se definió `LLM_API_KEY`, `llm-service` informa `api_key_configured: false` y `cleaning-agent` activa su *circuit breaker* delegando al clasificador léxico local (`imputation_method: "fallback"`), lo cual queda auditado en `/audit`.

---

## 📌 Alcance Real del Sistema

- **Cubierto en esta entrega:** Orquestación completa en un único comando (`docker compose up --build`), aislamiento de redes (`edge`, `backend`, `messaging`, `data`, `egress`) y secretos por servicio, pipeline de curación idempotente de 6 fases con auditoría antes/después en `/audit`, catálogo con búsqueda y filtros, recomendaciones basadas en contenido (estrategia A+) y películas similares con latencia `p99 < 10 ms`, valoraciones asíncronas vía RabbitMQ e integración opcional con Google Gemini (imputación semántica, traducción y chat) con degradación elegante sin clave.
- **Regla de deduplicación (`cleaning-agent`):** Agrupa por `(título normalizado, año)` y subagrupa por sinopsis; cuando falta sinopsis, solo fusiona si coincide `imdb.id` o el conjunto normalizado de `directors` (conservando sin fusionar los casos ambiguos; `689` duplicadas purgadas sobre el dataset provisto).
- **Regla de comentarios basura (`cleaning-agent` vs. validación en vivo):** El agente purga en fase 1 comentarios espurios o placeholders inyectados en el dataset provisto (`1.491` reseñas, incluyendo `ok`, `nice`, `good`, `idk`, `none`, `null`, `test`, que aparecen entre 85 y 97 veces como anomalías sintéticas según `FIX-L5`). Esa lista aplica únicamente a la curación del dataset histórico; en vivo, `user-service` y el frontend validan longitud (`10–1000` caracteres), cadenas de solo símbolos y frases vacías (`no comment`, `sin comentario`, `no hay comentario`).
- **Límites conocidos:** PureSVD se mantiene como experimento offline (`--svd-grid`) con peso `0.0` en producción dada la ausencia de señal de preferencias en el dataset provisto; las nuevas reseñas enviadas en sesión actualizan incrementalmente el perfil de contenido del usuario afectado ante `lifecycle.review.persisted` (verificable con `python scripts/smoke_incremental_profile.py`).

### Evidencia de Arranque y Tolerancia a Fallos

Las corridas completas de arranque en frío (con y sin `LLM_API_KEY`), segundo arranque, pruebas de caídas, higiene de entrega y entorno de medición están registradas en [docs/evidencia/arranque.md](docs/evidencia/arranque.md):

| Corrida | Escenario | Tiempo medido | Resultado |
| :--- | :--- | :---: | :--- |
| **A** | Arranque en frío sin `.env` (fallback, clon limpio `eb801d6`) | **49.41 s** (`up --build -d` + `--observe`; `ready` en `13.36 s`) | Aprobada (0 violaciones, `HTTP 200` al primer `ready`) |
| **A-Local** | Arranque en frío sin `.env` con **Ollama local (`qwen2.5:1.5b`)** | **336.17 s** (`--observe`; **374.14 s** totales incl. descarga) | Aprobada (`llm: 132`, `83/83` red, `3.111 GiB` RAM) |
| **B** | Arranque en frío con `LLM_API_KEY` (`LLM_CONCURRENCY=4`) | **178.82 s** (`--observe`; curación en **184.05 s**, vs. `811.53 s` secuenciales) | Aprobada (`1.320` LLM / `360` fallback / `450` sin resolver, `smoke_chat_flow` 6/6, `smoke_translation_flow` OK) |
| **C** | Segundo arranque (volúmenes preservados + `recommender_artifacts`) | **29.89 s** totales (`3.771 s` carga de artefactos sin reconstrucción) | Aprobada (`smoke_recommender_warm_start.py`, `19.153` películas) |
| **D** | Tolerancia a caídas (`ollama`, `llm-service`, `catalog-service`, `data-writer`) | Fallback `14.36–56.83 s` / reconciliación `0.53 s` | Aprobada |

---

## 🔍 Verificación automatizada de redes y aislamiento

El proyecto incluye una suite automatizada multiplataforma de verificación de aislamiento de redes y segregación de secretos:

```bash
# Ejecutable directamente con Python
python scripts/verify_network.py

# O en entornos Linux / macOS / Git Bash
./scripts/verify-network.sh
```

La suite valida:
- **Capa estática:** inspecciona `docker compose config` verificando que cada servicio esté únicamente en las redes autorizadas y que ningún contenedor interno publique puertos en el host.
- **Sondas dinámicas:** ejecuta pruebas de resolución DNS y de conectividad TCP directa por IP (usando las IPs reales asignadas por Docker) para garantizar el aislamiento físico entre redes bridge.
- **Controles positivos y negativos:** verifica conectividad autorizada (p. ej. `llm-service` hacia internet) y aislamiento estricto (p. ej. `frontend` y servicios de dominio inalcanzables hacia MongoDB y RabbitMQ).

---

## 🏗️ Arquitectura y Topología de Redes

```mermaid
flowchart TD
    subgraph Host["Host (Usuario)"]
        Browser["Navegador Web (:8080)"]
    end

    subgraph EdgeNet["Red edge"]
        Frontend["frontend (Nginx :80)"]
        Gateway["api-gateway (:8000)"]
    end

    subgraph BackendNet["Red backend"]
        Catalog["catalog-service (:8000)"]
        Recommender["recommender-service (:8000)"]
        UserService["user-service (:8000)"]
        LlmService["llm-service (:8000)"]
    end

    subgraph MessagingNet["Red messaging"]
        RabbitMQ[("RabbitMQ 4.0 (:5672)")]
        CleaningAgent["cleaning-agent"]
        DataReaderMsg["data-reader"]
        DataWriterMsg["data-writer"]
    end

    subgraph DataNet["Red data"]
        Mongo[("MongoDB 7.0 (:27017)")]
    end

    subgraph EgressNet["Red egress"]
        Internet["Internet (Gemini API)"]
    end

    Browser -->|HTTP :8080| Frontend
    Frontend -->|Proxy /api| Gateway
    Gateway -->|HTTP Interno| Catalog
    Gateway -->|HTTP Interno| Recommender
    Gateway -->|HTTP Interno| UserService
    Gateway -->|HTTP Interno| LlmService

    Catalog -.->|lifecycle.catalog| RabbitMQ
    Recommender -.->|lifecycle.recommender| RabbitMQ
    UserService -.->|interactions| RabbitMQ
    CleaningAgent -.->|system.events / llm.requests| RabbitMQ
    LlmService -.->|llm.responses| RabbitMQ
    DataWriterMsg -.->|system.events| RabbitMQ

    CleaningAgent -->|HTTP /movies, /reviews| DataReaderMsg
    CleaningAgent -->|HTTP /reviews, /audit| DataWriterMsg
    Catalog -->|HTTP /movies, /genres, /audit| DataReaderMsg

    DataReaderMsg -->|Solo Lectura| Mongo
    DataWriterMsg -->|Lectura / Escritura| Mongo

    LlmService -->|HTTPS Egress| Internet
```


### Justificación de las redes

1. **`edge` (pública controlada):** Conecta el cliente externo con la SPA de frontend. Solo el frontend expone el puerto `8080` al host. El API Gateway vive en `edge` y `backend`, actuando como único punto de entrada a los servicios de dominio.
2. **`backend` (interna, sin salida):** Conecta el API Gateway con los microservicios de dominio (`catalog`, `recommender`, `user`, `llm`). Aislada de internet y de las bases de datos.
3. **`messaging` (interna, sin salida):** Espina dorsal de eventos asíncronos mediante RabbitMQ 4.0. Permite la comunicación desacoplada por eventos (`system.events`) entre servicios de dominio, el Cleaning-Agent y los adaptadores de datos.
4. **`data` (interna, sin salida):** Red de máxima seguridad para la base de datos MongoDB. **Únicamente** los contenedores `data-reader` y `data-writer` tienen acceso a ella; ningún servicio de dominio ni el gateway pueden alcanzarla.
5. **`egress` (salida a internet):** Dedicada exclusivamente al `llm-service` para consultar APIs externas de Modelos de Lenguaje. Ningún otro servicio del sistema tiene acceso a internet.

---

## 📊 Matriz de Servicios, Redes y Puertos

| Servicio | Contenedor | Redes | Volúmenes | Puertos expuestos |
| :--- | :--- | :--- | :--- | :---: |
| **frontend** | `flix-frontend` | `edge` | Ninguno | `8080:80` (host) |
| **api-gateway** | `flix-api-gateway` | `edge`, `backend` | Ninguno | Interno (8000) |
| **catalog-service** | `flix-catalog-service` | `backend`, `messaging` | `secrets_catalog` (ro) | Interno (8000) |
| **recommender-service**| `flix-recommender-service` | `backend`, `messaging` | `secrets_recommender` (ro) | Interno (8000) |
| **user-service** | `flix-user-service` | `backend`, `messaging` | `secrets_user` (ro) | Interno (8000) |
| **llm-service** | `flix-llm-service` | `backend`, `messaging`, `egress` | `secrets_llm` (ro) | Interno (8000) |
| **cleaning-agent** | `flix-cleaning-agent` | `messaging` | `secrets_cleaning` (ro) | Interno (8000) |
| **data-reader** | `flix-data-reader` | `messaging`, `data` | `secrets_reader` (ro) | Interno (8000) |
| **data-writer** | `flix-data-writer` | `messaging`, `data` | `secrets_writer` (ro) | Interno (8000) |
| **rabbitmq** | `flix-rabbitmq` | `messaging` | `rabbitmq_data`, `secrets_rabbitmq` (ro) | Interno (5672) |
| **mongo** | `flix-mongo` | `data` | `mongo_data`, `secrets_mongo` (ro) | Interno (27017) |
| **secrets-init** *(efímero)* | `flix-secrets-init` | Ninguna (`network_mode: none`) | `secrets_master`, 10 volúmenes de servicio (rw) | Ninguno |
| **broker-init** *(efímero)* | `flix-broker-init` | `messaging` | `secrets_broker_init` (ro) | Ninguno |

---

## 🧠 Motor de Recomendaciones (Etapa 5 y 5b)

El sistema incorpora un motor de recomendación basado en contenido (`recommender-service`) según la **estrategia A+**, desacoplado mediante eventos y con latencias de inferencia inferiores a 10 ms en el benchmark local.

### 1. Diagnóstico de Datos y Densidad Matricial (Commit 2)

A partir del dataset curado (19.842 películas y 2.002 usuarios con 61.168 reseñas), se ejecutó un diagnóstico exhaustivo de dispersión y distribución (`diagnostics.py`):

| Métrica Diagnóstica | Valor Observado | Implicancia Metodológica |
| :--- | :---: | :--- |
| **Esparsidad de la Matriz** | **99.8452%** (densidad 0.1548%) | Extrema escasez de co-ocurrencias usuario-película; riesgo severo de colapso de cobertura en modelos colaborativos. |
| **Películas sin Reseñas** | 7.364 (37.11% del catálogo) | No pueden recibir señal colaborativa ni review soup; su cobertura depende 100% de metadatos de contenido. |
| **Reseñas Imputadas (LLM)** | 10.593 (17.32% de los ratings) | Requieren aislamiento estricto para no propagar sesgos o alucinaciones del modelo de lenguaje al filtrado colaborativo. |
| **Reseñas por Usuario** | Min: 5, p50: 30, Max: 88 | Todos los usuarios superan el umbral de elegibilidad (≥5 reseñas de entrenamiento). |
| **Reseñas por Película (con reseñas)** | Min: 1, p50: 2, p95: 19, Max: 227 | Distribución fuertemente de cola larga (*long-tail*). |

**Diagnóstico de Señal de Preferencias (`diagnostics.py --offline --signal`):**
- **Usuarios evaluados ($\ge 2$ reseñas con género):** 2.002
- **Concentración real de géneros:** `0.1072` vs. **permutada** (200 permutaciones, `seed=42`): `0.1073` (**p-valor empírico:** `0.7612`)
- **Correlación rating usuario vs. IMDb (61.127 pares):** `0.0034`

La ausencia de concentración por género por encima del azar ($p = 0.7612$) y la correlación prácticamente nula con la calidad IMDb ($r = 0.0034$) indican que las reseñas del dataset provisto no exhiben una señal de preferencia de usuario detectable por contenido ni por filtrado colaborativo; por ello, el comportamiento del motor se valida además mediante pruebas de cordura con historiales sintéticos en `tests/test_user_recommender.py`.

### 2. Procedencia y Tratamiento de Calificaciones (Decisiones N1 y N2)

- **Auditoría vía Data-Reader (N1):** En la inicialización, el `DataLoader` consulta el endpoint de auditoría (`/audit/details`) de `data-reader` y recupera en una única pasada el conjunto de IDs de anomalías `imputed_rating`. La inconsistencia de versiones o falta de auditoría provoca un fallo explícito en lugar de asumir ratings originales.
- **Separación por Modelo (N2):**
  - **Filtrado Colaborativo (SVD):** Excluye estrictamente las calificaciones imputadas, entrenando exclusivamente sobre las 50.575 reseñas originales.
  - **Recomendador de Contenido:** Admite reseñas imputadas para el texto de metadatos, pero atenúa la confianza de su rating a $w_i = 0.5$ en el centrado del perfil.
  - **Películas Vistas:** Las películas calificadas con reseñas tanto originales como imputadas se excluyen de las recomendaciones para evitar redundancias de consumo.

### 3. Protocolo de Evaluación y Criterio de Adopción (Decisiones N3, N4 y N5)

Se diseñó un protocolo de evaluación offline temporal y reproducible (`evaluate.py`), libre de fuga de información (*zero data leakage*):
1. **Hold-out Temporal:** Para cada usuario se retiene su última reseña positiva ($r \ge 4.0$) con rating original en orden cronológico como verdad de referencia (*ground truth*).
2. **Cero Fuga:** El catálogo, vocabularios TF-IDF, IDF, medias de usuario y matrices SVD se ajustan exclusivamente con el conjunto de entrenamiento.
3. **Partición Par/Impar Estable (N4):**
   - **Mitad de Ajuste / Tune (IDs pares):** 1.002 usuarios, utilizada para sintonizar hiperparámetros, pesos y decidir la adopción.
   - **Mitad de Informe / Test (IDs impares):** 1.000 usuarios, mantenida ciega e intocada hasta la validación final del sistema.
4. **Criterio Formal de Adopción (N5):** Una mejora solo se adopta si supera a la línea base en $\bar{\Delta}\text{ NDCG@10} \ge 2 \cdot SE$ ($t \ge 2.0$) en la mitad de ajuste **sin degradar la cobertura relativa en más de un 20%** ($\Delta\text{ Coverage@10} \ge -20\%$). Resultados con $1 \cdot SE \le \bar{\Delta} < 2 \cdot SE$ se clasifican como inconclusos.
5. **Fuente de Datos en Modo Offline:** El parámetro `--offline` de `diagnostics.py` y `evaluate.py` lee directamente los archivos crudos `dataset/movies.json.gz` y `dataset/reviews.json.gz` (sin pasar por `data-reader` ni la curación en MongoDB); en ejecución en línea contra el stack, el servicio consume los datos curados desde `data-reader`.

### 4. Búsqueda en Grilla, Evidencia Experimental y Decisiones de Adopción

#### A. Mezcla de Popularidad por Fusión RRF (Commit 4 - Decisión N6)
Fusión de rangos con $k=60$ ($w_{\text{content}}=1.0$ fijo, $w_{\text{pop}} \in [0.05, 1.0]$):
- $w_{\text{pop}} \in [0.05, 0.50]$: $\bar{\Delta} = 0.0000$ ($t = 0.00$).
- $w_{\text{pop}} = 1.00$: $\bar{\Delta} = +0.0016$ ($t = 1.38 < 2.0$), pero Coverage@10 cae un **$-39.7\%$** (de 3.430 a 2.068 películas).
- **Dictamen N5:** **NO ADOPTADA** la mezcla de popularidad en perfiles personalizados ($w_{\text{pop}} = 0.0$ por defecto). Se reserva únicamente para cold start.

#### B. Review Soup en el Índice de Contenido (Commit 5 - Decisión N8)
Bloque TF-IDF adicional con el texto concatenado de comentarios por película y normalización con denominador fijo $\sqrt{w_{\text{meta}}^2 + w_{\text{reviews}}^2}$:
- $w_{\text{reviews}} = 0.2$: $\bar{\Delta} = 0.0000$ ($t = 0.00$), cobertura $-7.2\%$.
- $w_{\text{reviews}} = 0.5$: $\bar{\Delta} = +0.0008$ ($t = 1.40 < 2.0$), cobertura cae un **$-32.6\%$** (a 2.312 películas).
- $w_{\text{reviews}} = 1.0$: $\bar{\Delta} = +0.0012$ ($t = 1.72 < 2.0$), cobertura cae un **$-45.0\%$**.
- **Dictamen N5:** **NO ADOPTADA** ($w_{\text{reviews}} = 0.0$ por defecto).

#### C. Filtrado Colaborativo PureSVD (Commits 6 y 7 - Decisión N7)
Implementación propia con `scipy.sparse.linalg.svds` (`random_state=42`) y puntuación por fold-in matricial ($r_u V_k V_k^T$):
- **Selección Aislada:** La variante binarizada ($r \ge 4.0$) con $k=10$ superó a las matrices centradas ($NDCG=0.0033$, $\Delta$ vs Contenido $= +0.0033, t=+2.05 \ge 2.0$).
- **Fusión y Búsqueda en Grilla ($w_{\text{svd}} \in [0.05, 1.0]$):**
  - $w_{\text{svd}} \in [0.05, 0.85]$: $\bar{\Delta} = 0.0000$ ($t = 0.00$).
  - $w_{\text{svd}} = 0.90$: $\bar{\Delta} = +0.0007$ ($t = 1.41 < 2.0$), cobertura $-8.0\%$ (Inconcluso).
  - $w_{\text{svd}} = 1.00$: $\bar{\Delta} = +0.0027$ ($t = 1.80 < 2.0$), cobertura cae un **$-33.9\%$** (a 2.267 películas).
  - SVD primario ($w_{\text{svd}}=1.0, w_{\text{content}}=0.0$): cobertura colapsa un **$-92.3\%$** (apenas 265 títulos únicos recomendados a 1.000 usuarios).
- **Dictamen N5:** **NO ADOPTADA** la incorporación de SVD en la mezcla final ($w_{\text{svd}} = 0.0$ por defecto). El módulo `svd_model.py` y la grilla `--svd-grid` se conservan como experimento reproducible, pero en tiempo de ejecución el servicio omite el entrenamiento de PureSVD cuando $w_{\text{svd}} = 0$.

### 5. Tabla Real de Resultados y Confirmación en Test (Reevaluada tras Paridad y Cero Fuga)

La configuración final adoptada preserva la estrategia **A+ Contenido Puro ($w_{\text{content}}=1.0, w_{\text{pop}}=0.0, w_{\text{svd}}=0.0$)** y comparte exactamente el mismo perfil (`profile.py`, incluyendo atenuación $0.5$ para imputadas), ranking y relleno popular que producción. La mitad de reporte se reevaluó una vez tras corregir la fuga temporal y el desempate por punto medio en la harness (`evaluate.py --offline --report`):

| Partición | Modelo / Estrategia | HitRate@10 | NDCG@10 | Coverage@10 | Películas Únicas | Relleno Pop. | Percentil medio (IC 95%) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Ajuste (Pares)** | **A+ Contenido Puro (Adoptada)** | **0.0000** | **0.0000** | **0.1742** | **3.456** | **0.0%** | **0.4974 [0.4790, 0.5153]** |
| Ajuste (Pares) | Popularidad Bayesiana | 0.0060 | 0.0028 | 0.0006 | 12 | — | 0.7627 [0.7438, 0.7806] |
| Ajuste (Pares) | PureSVD Aislado ($k=10$) | 0.0050 | 0.0033 | 0.0134 | 265 | — | — |
| Ajuste (Pares) | Azar Uniforme (Random) | 0.0000 | 0.0000 | 0.3949 | 7.835 | — | 0.5000 [0.4828, 0.5177] |
| **Informe (Impares)** | **A+ Contenido Puro (Adoptada)** | **0.0010** | **0.0010** | **0.1720** | **3.412** | **0.0%** | **0.5051 [0.4877, 0.5230]** |
| Informe (Impares) | Popularidad Bayesiana | 0.0050 | 0.0028 | 0.0007 | 13 | — | 0.7948 [0.7778, 0.8130] |
| Informe (Impares) | PureSVD Aislado ($k=10$) | 0.0060 | 0.0020 | 0.0134 | 266 | — | — |
| Informe (Impares) | Azar Uniforme (Random) | 0.0010 | 0.0005 | 0.3963 | 7.863 | — | 0.4992 [0.4801, 0.5167] |

*Lectura de métricas:* `HitRate@10` y `NDCG@10` miden acierto y orden en el top-10; `Coverage@10` mide diversidad de catálogo (no calidad predictiva); `Percentil medio` ubica la película retenida sobre todo el catálogo no visto con desempate por punto medio. Sobre este dataset, `HitRate@10` (`0.0000`/`0.0010`), `NDCG@10` (`0.0000`/`0.0010`) y el percentil medio de A+ (`0.4974`/`0.5051`) son estadísticamente indistinguibles del azar (`0.5000`/`0.4992`), lo que coincide con la ausencia de señal de preferencias medida por `diagnostics.py --signal` (`p = 0.7612`, `r = 0.0034`). A su vez, `tests/test_evaluate_signal.py` demuestra que la harness sí discrimina (`HitRate@10` y percentil $> 0.80$) cuando existe señal sintética de género y vuelve al azar al permutarla.

### 6. Explicabilidad Multi-Fuente y Contratos Frontend (Commits 8 y 9 - Decisión N10)

- **Determinación de Fuente Dominante:** `compute_rrf_single_user` rastrea la contribución RRF de cada fuente activa por película, seleccionando la predominante como motivo (`content`, `collaborative` o `popular`).
- **Contratos en Gateway y Frontend:**
  - `content`: expone el título de origen calificado en el historial y los atributos compartidos (género, director, reparto).
  - `collaborative`: expone afinidad con usuarios de gustos similares.
  - `popular`: indicador de título destacado en el catálogo para usuarios cold start.
  - Fallback defensivo: cualquier estrategia no contemplada se renderiza con texto genérico en español sin romper la interfaz.

### 7. Benchmarking y Latencia Extremo a Extremo

Medido mediante `scripts/measure_recommender_latency.py` contra el puerto público `8080` (recorriendo Browser $\rightarrow$ Nginx Frontend $\rightarrow$ API Gateway $\rightarrow$ Recommender Service), con conexión persistente HTTP/1.1 y descarte de 15 peticiones de calentamiento:

| Métrica / Endpoint | Muestras | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `/api/users/{id}/recommendations` | 100 | 4.49 | 5.66 | 7.31 | 8.10 | 9.20 |
| `/api/movies/{id}/similar` | 100 | 4.47 | 6.15 | 8.19 | 8.80 | 8.83 |
| **Global (Ambos endpoints)** | **200** | **4.47** | **5.93** | **7.87** | **8.80** | **9.20** |

- **SLA cumplido:** $p99 = 8.80\text{ ms} \ll 100\text{ ms}$ (umbral máximo permitido).

### 8. Ciclo de Vida, Idempotencia y Warm Start

- **Fases del Sistema y Bloqueos:**
  1. `cleaning` (`recommender_ready: false`): curación inicial de datos en curso. Se bloquean las recomendaciones y la emisión de valoraciones/reseñas.
  2. `indexing` (`recommender_ready: false`): curación completada (`progress: 100`), esperando que `recommender-service` termine de construir sus índices en memoria. Siguen bloqueadas las recomendaciones y las valoraciones hasta confirmar la operatividad del recomendador.
  3. `ready` (`recommender_ready: true`): índices operativos; el frontend desbloquea automáticamente las recomendaciones y el formulario de valoraciones sin recargar la página.
- **Consumo de Eventos y Sonda de Reconciliación:** El recomendador escucha `lifecycle.data.ready` en RabbitMQ (`lifecycle.recommender`) y al finalizar el indexado publica `lifecycle.recommender.ready`. Además, `catalog-service` sondea periódicamente `/health` del recomendador mientras permanece en `indexing` para reconciliar `ready` ante reinicios aislados del catálogo.
- **Estados de Transición:** `waiting` $\rightarrow$ `building` $\rightarrow$ `ready` (o `failed` con reintentos acotados, supervisión de recuperación con backoff exponencial en `supervise_recovery()` y salida controlada si se agota el tope para reinicio por Docker).
- **Warm Start con Artefactos Persistidos (P12 / F2):** En el primer arranque, `recommender-service` persiste atómicamente (`npz` + manifiesto JSON con checksum SHA-256) los índices precomputados en el volumen `recommender_artifacts`. En un segundo arranque con la misma huella (`data_version`, configuración y conteos), carga los artefactos directamente en **3.771 s** sin recalcular TF-IDF, vecinos ni perfiles (verificable con `python scripts/smoke_recommender_warm_start.py`: **29.89 s** totales con `HTTP 200` inmediato). Si falta o está corrupto, reconstruye automáticamente como respaldo.
- **Reinicio Aislado del Recomendador:** La máquina de estados del catálogo es estrictamente monótona (`ready` no retrocede). Si `recommender-service` se reinicia de forma aislada con el sistema ya operativo, responderá temporalmente `503 recommender_not_ready` durante ~8–9 s mientras reconstruye los índices en memoria.
- **Tolerancia a Caídas y Consistencia de Auditoría (`cleaning-agent`):**
  - El pipeline ejecuta **auditar primero y escribir después** en todas las fases (1 a 6), persiste un *checkpoint* por fase en `curation_state.phase` y utiliza inserciones idempotentes (`$setOnInsert` sobre `(entity_type, entity_id, anomaly_type)`) en `audit_log`.
  - Si el agente se reinicia a mitad de una fase, la reanudación repite la fase sobre datos aún intactos (o aplica las mutaciones faltantes) sin perder el estado *"antes"* ni duplicar registros de auditoría.
  - En la **fase 6** (imputación semántica), antes de invocar al LLM consulta las auditorías `imputed_rating` y `unresolvable_rating` ya existentes para aplicar directamente el rating auditado y evitar divergencias o llamadas redundantes.
  - *Limitación conocida:* si la curación fuera abortada definitivamente sin reiniciar, `audit_log` podría conservar entradas de la última fase incompleta aún no aplicadas sobre los documentos; en operación normal (`restart: unless-stopped`), el reinicio automático completa la escritura y sana el estado.
- **Desbloqueo Reactivo en Frontend:** La interfaz muestra el banner de progreso durante `cleaning` e `indexing` y desbloquea las secciones de recomendación en tiempo real mediante el sondeo de `/api/status` (`recommender_ready: true`).

### 9. Límites Conocidos y Posibles Mejoras

- **Ausencia de Señal de Preferencias en el Dataset Provisto:** El análisis de permutación (`diagnostics.py --offline --signal`) muestra que las reseñas del dataset no presentan concentración de géneros por usuario por encima del azar ($p = 0.7612$) ni correlación con el puntaje IMDb ($r = 0.0034$). Esto limita la capacidad predictiva offline sobre este dataset; la correcta diferenciación por contenido ante historiales consistentes se verifica mediante pruebas de cordura sintéticas.
- **Actualización Incremental en Línea (P13 / F4):** Ante cada evento `lifecycle.review.persisted` emitido por `data-writer` en `system.events`, `recommender-service` actualiza de forma idempotente (deduplicando por `event_id`) el perfil de contenido, las películas vistas y el top-N del usuario afectado sin reentrenar todo el catálogo (verificable con `python scripts/smoke_incremental_profile.py`).
- **Posibles Extensiones:**
  - Vecinas latentes en películas similares combinando factores latentes de SVD con similitud coseno de contenido.
  - Agrupación por género en carriles adicionales de la página principal.

---

## 📁 Estructura del Repositorio

```
dcic-flix26/
├── libs/
│   └── flix_common/          # Paquete Python compartido (secretos, logger, health, messaging)
├── services/
│   ├── api-gateway/          # Reverse proxy y agregador de estado del sistema
│   ├── catalog-service/      # Servicio de dominio de películas y catálogo
│   ├── recommender-service/  # Servicio de recomendación
│   ├── user-service/         # Servicio de usuarios y perfiles
│   ├── llm-service/          # Adaptador de modelos de lenguaje externos (egress)
│   ├── cleaning-agent/       # Agente asíncrono de limpieza y curación
│   ├── data-reader/          # Adaptador de lectura a MongoDB (rol solo lectura)
│   └── data-writer/          # Adaptador de escritura a MongoDB (rol lectura/escritura)
├── frontend/                 # SPA en React 18, TypeScript, Vite, Tailwind CSS y Nginx
├── infra/
│   ├── mongo/                # Scripts de inicialización y creación de usuarios de MongoDB
│   ├── rabbitmq/             # Topología (definitions.json) y script de broker-init
│   └── secrets-init/         # Generador criptográfico de secretos
├── dataset/                  # Dataset provisto de películas y reseñas comprimidas
├── scripts/
│   ├── verify_network.py     # Suite automatizada de verificación de aislamiento de red
│   └── verify-network.sh     # Wrapper ejecutable Unix/macOS/Git Bash
├── docker-compose.yml        # Orquestación declarativa completa
├── .env.example              # Variables de entorno opcionales (LLM_API_KEY)
├── .gitattributes            # Normalización estricta de saltos de línea LF
└── README.md                 # Este documento
```
