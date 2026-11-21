# Plan de correcciones previas a E3a
 
**Ramas:** `fix/data-reader-orden-estable` y `chore/limpieza-repo` (una rama por funcionalidad, un commit por punto, sin squash)  
**Servicios involucrados:** `services/data-reader`, `libs/flix_common`, `plans/`, y los puntos que absorbe `feat/catalogo` (ver sección 3)  
**Objetivo:** corregir los defectos detectados al leer el repo (`main`) antes de construir el catálogo, de modo que la grilla, los géneros y las reseñas de E3a no hereden comportamientos inestables, y ordenar los restos del esqueleto que contradicen las convenciones del proyecto.
 
> Estado: todos los puntos están **pendientes de aprobación**. Ninguno se implementa hasta que el equipo los cierre, siguiendo el ciclo de `skills/flix-commit-cycle/SKILL.md`. Cada commit deja `docker compose up --build` en verde. Las comprobaciones con contenedores las corre el equipo.
 
---
 
## 1. Hallazgos
 
| # | Hallazgo | Dónde | Gravedad | Destino |
| --- | --- | --- | --- | --- |
| F1 | Orden no determinista en listados paginados por offset: `/movies` ordena solo por `year` descendente y `/movies/{id}/reviews` solo por `date`, sin desempate. Con `skip` puede haber ítems repetidos u omitidos entre páginas. Afecta también al `cleaning-agent`: `_fetch_all_movies` en `pipeline.py` recorre las ~20.000 películas con `get_movies(PaginationParams(page, page_size=500))`, es decir, en modo offset sobre ese mismo orden, y de ahí salen la deduplicación y el diagnóstico | `services/data-reader/main.py` (`get_movies`, `get_reviews_by_movie`, `get_reviews_by_user`), `services/cleaning-agent/pipeline.py` | Alta (E3a y completitud de la limpieza) | Rama `fix/data-reader-orden-estable` |
| F2 | `_genres_cache` es permanente y no tiene función de invalidación (usuarios y auditoría sí la tienen). Un valor calculado durante la curación queda congelado | `services/data-reader/main.py` (`get_genres`) | Media | Rama `fix/data-reader-orden-estable` |
| F3 | Con el flag `i` y datos sucios, el orden por `year` mezcla tipos: en BSON los strings ordenan por encima de los números, así que las primeras páginas del arranque en frío son las películas con año sucio, y el orden cambia al terminar la limpieza | `get_movies` y datos de `movies` | Media (limitación conocida, no se corrige) | Documentado; riesgo en `Plan_E3a_Catalogo.md` |
| F4 | `DataReaderClient` descarta `total` en `get_movies` y no acepta orden en `get_reviews_by_movie`; varias anotaciones de retorno dicen `list[dict]` pero el método devuelve una página (`dict`): `get_reviews_by_movie`, `get_reviews_by_user`, `get_reviews_batch`, `get_users`, `get_audit_details` | `libs/flix_common/src/flix_common/client.py` | Alta para E3a (paginación) y baja (anotaciones) | Paginación: Commit 1 de `feat/catalogo`. Anotaciones: rama `chore/limpieza-repo` |
| F5 | `catalog-service`: sin `depends_on` de `data-reader` en el compose, el Dockerfile copia solo `main.py` y `/health` solo comprueba RabbitMQ | `docker-compose.yml`, `services/catalog-service/` | Alta para E3a | Absorbido por Commit 1 de `feat/catalogo` |
| F6 | Restos del esqueleto en el frontend que contradicen la skill de UI: paleta `slate-*` en `index.html` y `App.tsx`, footer "Skeleton C9", `Dashboard` como página principal y comentarios explicativos (dos en `Dashboard.tsx`, uno en `vite.config.ts`, dos en `nginx.conf`) | `frontend/` | Baja | Absorbido por Commits 3 y 4 de `feat/catalogo` |
| F7 | Versiones del frontend (React 18.3, React Router 6) distintas de las que asumen los snippets de la skill (React 19: `inert`, `fetchPriority`) | `frontend/package.json` | Media | Decisión E3a-P7, Commit 3 de `feat/catalogo` |
| F8 | `check_mongo()` del reader intenta una escritura de prueba (`insert_one({"_test": True})`) en cada healthcheck (cada 10 s). Hoy falla por el rol `read`, pero si el rol fuera `readWrite` insertaría un documento basura en `movies` antes de reportar `degraded` | `services/data-reader/main.py` | Baja (hoy no ocurre) | Rama `fix/data-reader-orden-estable` (opcional) |
| F9 | Planes duplicados: `plans/etapas/fixs/Plan_Fix_Contratos_HTTP.md` y `Plan_Fix_E0.md` son idénticos (`diff` sin diferencias) | `plans/etapas/fixs/` | Baja | Rama `chore/limpieza-repo` |
| F10 | El plan de E3a no está versionado en `plans/etapas/` | `plans/` | Baja | Rama `chore/limpieza-repo` |
 
---
 
## 2. Decisiones pendientes de aprobación
 
| # | Tema | Propuesta | Alternativas |
| --- | --- | --- | --- |
| FIX-P1 | Forma del desempate (F1) | Segunda clave de orden `_id` ascendente en `/movies` (tras `year`) y en `/movies/{id}/reviews` (tras el campo elegido); `/users/{id}/reviews` igual | Orden compuesto sobre un índice nuevo `{year: -1, _id: 1}` (requiere tocar `data-writer` o `mongo-init.sh`) |
| FIX-P2 | Caché de géneros (F2) | TTL de 60 s con reloj inyectable, igual que la caché de usuarios, más `invalidate_genres_cache()` | Eliminar la caché del reader (el catálogo ya cachea) |
| FIX-P3 | Healthcheck del reader (F8) | Verificar el rol solo con `connectionStatus` y dejar de intentar escribir | Dejarlo como está |
| FIX-P4 | Anotaciones del cliente (F4) | Corregir los tipos de retorno para reflejar páginas (`dict[str, Any]`) sin cambiar el comportamiento, con tests | No tocarlas hasta que algún consumidor las necesite |
| FIX-P5 | Plan duplicado (F9) | Conservar `Plan_Fix_E0.md` (nombre por etapa) y eliminar `Plan_Fix_Contratos_HTTP.md` | Conservar el otro nombre; conservar ambos |
 
---
 
## 3. Puntos absorbidos por `feat/catalogo`
 
No tienen rama propia porque pertenecen a la funcionalidad del catálogo (una rama por funcionalidad):
 
- **F4 (paginación del cliente):** Commit 1, decisión E3a-P1.
- **F5 (`catalog-service`):** Commit 1, decisión E3a-P5.
- **F6 (restos del esqueleto):** Commits 3 y 4; los comentarios de `nginx.conf` y `vite.config.ts` se revisan con el mismo criterio de "sin comentarios explicativos".
- **F7 (versiones):** Commit 3, decisión E3a-P7.
---
 
## 4. Ramas y commits
 
### Rama `fix/data-reader-orden-estable` (prerrequisito de `feat/catalogo`)
 
#### Commit 1: `fix(data-reader): desempate por id en listados paginados por offset` [ ]
- **Cubre:** F1 (FIX-P1).
- **Archivos previstos:** `services/data-reader/main.py`, `services/data-reader/tests/test_reader_movies_reviews.py`.
- **Alcance:** `sort([("year", -1), ("_id", 1)])` en `/movies` en modo offset; `sort([(campo, dirección), ("_id", 1)])` en reseñas por película; `("date", -1), ("_id", 1)` en reseñas por usuario. El modo cursor (`_id` ascendente) no cambia.
- **Comprobación:**
  - `pytest` y `ruff check` en `services/data-reader`; un test comprueba el orden de las claves pasadas a `sort` con una colección simulada.
  - `docker compose up --build` en verde y `data-reader` `healthy`.
  - Paginar páginas 1 y 2 de `/movies` y verificar que no hay ids repetidos entre ambas.
  - `pytest` en `services/cleaning-agent` y `python scripts/test_cleaning_pipeline.py` (lo corre el equipo): las métricas de la curación no empeoran respecto de antes del fix.
  - `scripts/verify-network.sh` en verde.
#### Commit 2: `fix(data-reader): ttl e invalidacion de la cache de generos` [ ]
- **Cubre:** F2 (FIX-P2).
- **Archivos previstos:** `services/data-reader/main.py`, `services/data-reader/tests/test_reader_movies_reviews.py`.
- **Alcance:** `_genres_cache` con marca de tiempo, TTL de 60 s con reloj inyectable y doble chequeo bajo lock, siguiendo el patrón de `get_cached_users`; función `invalidate_genres_cache()`.
- **Comprobación:** tests de expiración con reloj inyectable; `/genres` devuelve el mismo resultado que antes en el arranque en frío y refleja cambios tras el TTL.
#### Commit 3 (opcional): `fix(data-reader): healthcheck sin escritura de prueba` [ ]
- **Cubre:** F8 (FIX-P3).
- **Archivos previstos:** `services/data-reader/main.py`, `services/data-reader/tests/test_auth.py` o nuevo test de health.
- **Alcance:** `check_mongo()` determina el rol con `connectionStatus` y no ejecuta `insert_one`.
- **Comprobación:** tests unitarios del health con roles `read` y `readWrite` simulados; `docker compose up --build` en verde y `data-reader` `healthy` con rol de solo lectura.
**Cierre de rama:** todos los commits en `[x]`, merge a `main` con `--no-ff` o pull request, `docker compose up --build` desde un clon limpio y `scripts/verify-network.sh` en verde. Recién después se crea `feat/catalogo` desde `main` actualizado.
 
### Rama `chore/limpieza-repo` (independiente, no bloquea E3a)
 
#### Commit 1: `docs(plans): eliminar plan de fix duplicado y versionar plan de e3a` [ ]
- **Cubre:** F9 (FIX-P5) y F10.
- **Archivos previstos:** baja de `plans/etapas/fixs/Plan_Fix_Contratos_HTTP.md` (o del otro, según FIX-P5); alta de `plans/etapas/Plan_E3a_Catalogo.md` y de `plans/etapas/fixs/Plan_Fix_Pre_E3a.md`.
- **Comprobación:** `git status` limpio; ninguna referencia a los nombres eliminados (`grep -rn "Plan_Fix_Contratos_HTTP" .`); `docker compose up --build` no se ve afectado.
#### Commit 2 (opcional): `refactor(common): tipos de retorno del cliente reflejan paginas` [ ]
- **Cubre:** F4, parte de anotaciones (FIX-P4).
- **Archivos previstos:** `libs/flix_common/src/flix_common/client.py` y `libs/flix_common/tests/test_client.py`.
- **Alcance:** corregir anotaciones en `get_reviews_by_movie`, `get_reviews_by_user`, `get_reviews_batch`, `get_users` y `get_audit_details` sin cambiar su comportamiento; verificar con `grep` que `cleaning-agent`, `scripts/test_data_layer_roundtrip.py` y `scripts/test_cleaning_pipeline.py` no dependen de las anotaciones actuales.
- **Comprobación:** `pytest` y `ruff check` en `flix_common`; los scripts de integración siguen en verde cuando el equipo los corre.
---
 
## 5. Orden de ejecución
 
1. Aprobar FIX-P1 a FIX-P5.
2. `fix/data-reader-orden-estable` (Commits 1 y 2, y 3 si se aprueba) y merge a `main`.
3. `feat/catalogo` desde `main` actualizado (Commit 1 con las decisiones E3a-P1 a E3a-P6 aprobadas).
4. `chore/limpieza-repo` en paralelo, sin bloquear nada.
## 6. Riesgos y criterios de salida
 
- **Riesgo:** el desempate por `_id` no elimina el reordenamiento que produce la limpieza (F3); solo evita repeticiones y omisiones entre páginas dentro de un mismo estado de los datos. Se documenta en el plan de E3a.
- **Riesgo:** el `cleaning-agent` recorre las películas en modo offset (`_fetch_all_movies` en `pipeline.py`, páginas de 500), por lo que el fix cambia el orden sobre el que trabaja. Es el cambio deseado (hoy el orden sin desempate puede omitir o repetir películas entre páginas), pero se verifica con los tests de `cleaning-agent` y con `scripts/test_cleaning_pipeline.py` antes del merge, y un arranque en frío completo debe terminar con las mismas métricas de anomalías que antes.
- **Observación fuera de alcance:** `_fetch_all_reviews` en `pipeline.py` llama a `self.reader._request(...)` directamente, saltándose el cliente. No se corrige acá; se anota como antecedente de la decisión E3a-P1.
- **Criterio de salida:** rama de fix mergeada con `docker compose up --build` y `scripts/verify-network.sh` en verde; plan duplicado eliminado; `feat/catalogo` puede ramificarse desde un `main` sin los defectos F1 y F2.
## 7. Cambios necesarios en otros servicios
 
Ninguno adicional. Los puntos que tocan `catalog-service`, `api-gateway` y `frontend` están en `Plan_E3a_Catalogo.md`.
 