# Plan E3a: Catálogo
 
**Rama:** `feat/catalogo`  
**Servicios involucrados:** `services/catalog-service`, `services/api-gateway`, `frontend`, `libs/flix_common`, `docker-compose.yml`, `scripts/`  
**Objetivo:** Exponer el primer flujo visible de punta a punta. `catalog-service` consume `data-reader` con `catalog_token`, `api-gateway` lo publica de forma segura bajo `/api/` y el frontend ofrece una interfaz sobria y fluida inspirada en Netflix (hero cinematográfico, carruseles horizontales, grilla con filtro de género y búsqueda por título, ficha técnica y críticas históricas paginadas), accesible en todo momento y tolerante a datos en curación.
 
**Dependencias:** Etapa E1 (capa de datos, mergeada en `main`). Prerrequisito de calidad: rama `fix/data-reader-orden-estable` del documento `Plan_Fix_Pre_E3a.md`.
 
**Fecha de cierre tentativa (plan general):** 26/11/2026.
 
> Estado de este documento: las decisiones E3a-D01 a E3a-D05 vienen del plan consolidado del equipo. Las decisiones E3a-P1 a E3a-P6 y E3a-P7 a E3a-P11 están **pendientes de aprobación**; ninguna se implementa hasta que el equipo las cierre.
 
---
 
## 1. Decisiones consolidadas
 
### E3a-D01: Paginación y búsqueda
- **Catálogo:** `GET /movies` de `data-reader` con `page` y `page_size`, que devuelve `OffsetPage[MovieSummary]` con `total`. El frontend usa `page_size=24`, múltiplo de las grillas responsivas de 2, 3, 4 y 6 columnas.
- **Búsqueda por título:** prefijo anclado (`^title`, insensible a mayúsculas) con debounce de 300 ms en el frontend. Sobre ~20.000 documentos el costo es aceptable aunque el flag `i` impida usar límites de rango del índice `{title: 1}`.
- **Reseñas:** `GET /movies/{movie_id}/reviews` paginado por offset (`page`, `page_size=10`), ordenable por `date` o `rating`.
- **Géneros:** `GET /genres` con caché en memoria en `data-reader` y en `catalog-service`.
### E3a-D02: Pósters y URLs externas
- Componente `Poster.tsx` conforme a `skills/flix-frontend-ui/references/patrones.md`: proporción 2:3 (`aspect-[2/3]`), `onError` que activa un contenedor de reemplazo (`bg-surface-hover`) con el título accesible (`role="img"`, `aria-label`), `loading="lazy"` salvo en el hero y la primera fila (`eager` y `fetchPriority="high"`).
- Ninguna imagen rota visible en pantalla.
- A verificar en el navegador (ver E3a-P11): 19.841 de 19.842 pósters del dataset provienen de `m.media-amazon.com`.
### E3a-D03: Disponibilidad continua y tolerancia a datos sin sanear (§4.A.3 y §7.6)
- El catálogo es navegable en todo momento, incluso durante el arranque en frío mientras `cleaning-agent` sanea.
- Ningún componente falla con años string o nulos, duraciones con texto, géneros string o ratings nulos.
- La limpieza es in situ (sin staging), de modo que una película duplicada puede desaparecer mientras alguien está en su ficha: el 404 de detalle es un estado normal de la interfaz y no un error.
### E3a-D04: Lenguaje visual y arquitectura del frontend
- Guía de estilo de `skills/flix-frontend-ui/SKILL.md`: paleta semántica (`bg #141414`, `surface #1f1f1f`, `accent #e11d2a`), carruseles arrastrables con `embla-carousel-react`, tarjetas con hover y foco accesible, menú desplegable con `@radix-ui/react-dropdown-menu` y riel de navegación vertical fijo (inferior en móvil).
- Dependencias aprobadas por la skill: `motion`, `embla-carousel-react`, `@radix-ui/react-dropdown-menu`, `@radix-ui/react-popover` (esta última se incorpora en E4 con el selector de usuario).
### E3a-D05: Redes y mínimo privilegio (§3)
- `catalog-service` en `backend` (recibe al gateway) y `messaging` (consulta `http://data-reader:8000`).
- `api-gateway` en `edge` y `backend`, sin RabbitMQ.
- `frontend` solo en `edge`, con proxy Nginx de `/api/` hacia el gateway. Nunca resuelve ni alcanza Mongo, RabbitMQ ni la capa de datos.
- Las redes no cambian respecto de la tabla del esqueleto.
---
 
## 2. Decisiones pendientes de aprobación
 
| # | Tema | Propuesta | Alternativas | Afecta |
| --- | --- | --- | --- | --- |
| E3a-P1 | Cliente de paginación | Agregar a `DataReaderClient` `list_movies(...) -> OffsetPage[MovieSummary]` y `list_reviews_by_movie(..., sort_by, sort_dir) -> OffsetPage[ReviewItem]`, con tests, sin tocar los métodos existentes (los usa `cleaning-agent`) | Cambiar el retorno de los métodos actuales; llamar `_request` directo desde el catálogo | Commit 1 |
| E3a-P2 | Orden estable y caché de géneros en el reader | Rama previa `fix/data-reader-orden-estable` (ver `Plan_Fix_Pre_E3a.md`), mergeada antes de seguir | Incluirlo en esta rama (viola una rama por funcionalidad); no tocar el reader | Commit 1 y grilla |
| E3a-P3 | Normalización de datos sucios para presentación | `catalog-service` expone `year: int\|None`, `genres: list[str]`, `runtime: int\|None`, `imdb_rating: float\|None` mediante una función pura y testeada; el frontend usa tipos estrictos | Pasar datos crudos y que cada componente los tolere (lectura literal de D03) | Commits 1, 3, 4 y 5 |
| E3a-P4 | Criterio de `/featured` | Primeras N películas del listado con póster y año numérico, completadas con `GET /movies/{id}` para traer `plot` (caché corta); sin cambios en el reader | `sort_by=imdb_rating` en el reader y tomar las mejor puntuadas | Commit 1 y hero |
| E3a-P5 | Salud, dependencias y empaquetado de `catalog-service` | `/health` verifica `data-reader` y la presencia de `catalog_token` (no RabbitMQ, que vuelve en E3b); `depends_on: data-reader: service_healthy`; el Dockerfile copia el directorio del servicio | Mantener también el chequeo de RabbitMQ | Commit 1 |
| E3a-P6 | Errores y límites | 404 del reader se propaga como 404; fallo de conexión o timeout como 503; `page_size` máximo 48 en catálogo y 50 en reseñas; endpoints `def` síncronos (el cliente usa `urllib`) | Migrar el cliente a `httpx` async (reescribe `flix_common`) | Commits 1 y 2 |
| E3a-P7 | Versiones del frontend | Subir `react`, `react-dom` y `@types/*` a 19 (la skill usa `inert` y `fetchPriority`), manteniendo `react-router-dom` 6 y Tailwind 3.4 con tokens en `tailwind.config.js` | Quedarse en React 18 y adaptar los snippets (`inert=""`, `fetchpriority`) | Commit 3 |
| E3a-P8 | Destino de `Dashboard.tsx` | Reemplazar `/` por `Catalogo`; el contenido de estado se rehace como banner en E3b y `Dashboard.tsx` se elimina en este commit para no dejar código muerto | Moverlo a una ruta sin enlace (`/estado`) hasta E3b | Commit 4 |
| E3a-P9 | Grilla | Scroll infinito (`useInfiniteQuery` más centinela) sobre páginas de 24 | Paginador con botones | Commit 4 |
| E3a-P10 | Riel de navegación | Ítems públicos mínimos (por ejemplo, solo "Inicio"); `/audit` nunca aparece; reemplaza a la navbar actual | Mantener la navbar con el logo y sumar el riel | Commit 4 |
| E3a-P11 | Pósters externos | `referrerPolicy="no-referrer"` en `<img>` si el hotlinking de Amazon lo requiere; el equipo verifica en el navegador cuántas URLs están muertas | Proxy de imágenes (descartado: requiere salida a internet fuera de `llm-service`) | Commit 3 |
 
---
 
## 3. Estado real del repo relevante para E3a
 
- `DataReaderClient.get_movies` devuelve solo `items` (descarta `total`) y `get_reviews_by_movie` no acepta orden.
- `data-reader` ordena `/movies` solo por `year` descendente y las reseñas solo por `date`, sin desempate; en BSON los años string ordenan por encima de los numéricos.
- `_genres_cache` del reader no tiene invalidación.
- `catalog-service` no depende de `data-reader` en el compose, su Dockerfile copia solo `main.py` y su `/health` solo comprueba RabbitMQ.
- `catalog_token` ya existe en `secrets-init` y el reader ya autoriza a `catalog` en `/movies`, `/movies/{id}`, `/genres` y `/movies/{id}/reviews`.
- `MovieSummary` no incluye `plot`; `MovieDetail` sí.
- El frontend usa React 18.3, React Router 6 y Tailwind 3.4; `/` es `Dashboard`.
- Dataset: 19.842 películas, 321 años string y 113 nulos, 378 géneros string y 43 nulos, `plot` siempre presente.
---
 
## 4. Requisitos del enunciado que cubre
 
| Requisito | Cubierto en |
| --- | --- |
| §7.1 Exploración: posters, filtros por género, búsqueda por título | Commits 1, 3 y 4 |
| §7.2 Ficha: datos técnicos, `plot` y `fullplot`, reparto, director, críticas navegables | Commits 1 y 5 |
| §4.A.3 y §7.6 Catálogo, carátulas, sinopsis y reseñas accesibles durante el saneamiento | D03, Commits 1, 4 y 5 |
| §3 Mínimo privilegio: el frontend solo habla con el gateway; el catálogo accede a datos solo vía `data-reader` | D05, Commits 1 y 2 |
| §3 Desacoplamiento funcional | Commits 1 y 2 |
| §7 Interfaz atractiva, funcional y responsiva | Commits 3, 4 y 5 |
| §10 Rúbrica: calidad y consistencia del código | Transversal |
 
---
 
## 5. Redes
 
| Servicio | edge | backend | messaging | data | egress |
| --- | :-: | :-: | :-: | :-: | :-: |
| Frontend | ✓ |  |  |  |  |
| API Gateway | ✓ | ✓ |  |  |  |
| Catalog, User, Recommender |  | ✓ | ✓ |  |  |
| Data-Reader, Data-Writer |  |  | ✓ | ✓ |  |
 
Sin cambios de topología.
 
---
 
## 6. Commits
 
### Commit 1: `feat(catalog): endpoints de catalogo, detalle, reseñas y generos consumiendo de data-reader` [ ]
- **Rama:** `feat/catalogo`.
- **Funcionalidad única:** `catalog-service` deja de ser un stub y sirve el catálogo a partir de `data-reader`.
- **Archivos previstos:**
  - `libs/flix_common/src/flix_common/client.py` y tests: métodos de paginación con `total` y orden de reseñas (E3a-P1).
  - `services/catalog-service/`: `main.py` dividido en módulos (cliente, proyección, rutas), `Dockerfile` que copia el directorio, `requirements.txt` y `tests/`.
  - `docker-compose.yml`: `depends_on` de `data-reader` para `catalog-service` (E3a-P5).
- **Endpoints:** listado con `genre`, `title_search`, `page`, `page_size`; detalle; reseñas paginadas con `sort_by` y `sort_dir`; `/genres` con caché TTL; `/featured` (E3a-P4).
- **Comprobación:**
  - `pytest` y `ruff check` en `flix_common` y `catalog-service`.
  - `docker compose up --build` en verde con `catalog-service` `healthy`.
  - Consultas a `/movies?page=1&page_size=24`, `/movies/{id}`, `/movies/{id}/reviews` y `/genres` desde el contenedor.
  - `scripts/verify-network.sh` en verde.
### Commit 2: `feat(gateway): proxy inverso de rutas de catalogo hacia catalog-service` [ ]
- **Funcionalidad única:** el gateway reenvía de forma tipada `/api/movies*` y `/api/genres*` (y `/api/featured`) hacia `catalog-service`.
- **Archivos previstos:** `services/api-gateway/main.py` (o módulo de rutas) y `tests/`.
- Preserva parámetros de consulta y códigos de error (404 y 503 de E3a-P6) y no expone `/audit`.
- **Comprobación:**
  - Tests unitarios con transporte simulado.
  - `curl` a `/api/movies`, `/api/movies/{id}`, `/api/movies/{id}/reviews` y `/api/genres` a través del Nginx del frontend (puerto 8080).
  - El gateway sigue sin conexión a RabbitMQ.
### Commit 3: `feat(frontend): tokens de diseño, cliente react-query y componentes base inspirados en netflix` [ ]
- **Funcionalidad única:** base visual y de datos del frontend.
- **Archivos previstos:**
  - `frontend/package.json`: `motion`, `embla-carousel-react`, `@radix-ui/react-dropdown-menu` y, según E3a-P7, React 19.
  - `frontend/tailwind.config.js`: tokens semánticos (colores, `gutter`, `shadow-card`, `animate-menu-in`); `frontend/src/index.css` con base, esqueleto y `reduced-motion`.
  - `frontend/index.html` y `frontend/src/main.tsx`: clases de fondo con tokens y `MotionConfig reducedMotion="user"`.
  - `frontend/src/api/` y `frontend/src/tipos.ts`: tipos del contrato del gateway y cliente con `useQuery` y `useInfiniteQuery`.
  - `frontend/src/componentes/`: `Poster.tsx`, `TarjetaPelicula.tsx`, `EsqueletoTarjeta.tsx`.
- **Comprobación:** `npm run build` (incluye `tsc`) sin errores, bundle sin URLs internas ni claves, `docker compose up --build` en verde.
### Commit 4: `feat(frontend): vista principal de exploracion con hero, carruseles por genero y busqueda` [ ]
- **Funcionalidad única:** pantalla de exploración en `/`.
- **Archivos previstos:** `frontend/src/pages/Catalogo.tsx`, `Hero.tsx`, `Fila.tsx`, `MenuGeneros.tsx`, `RielNavegacion.tsx`, `useCentinela.ts`, barra de búsqueda con debounce de 300 ms y grilla filtrable; actualización de `App.tsx` y del router; baja de `Dashboard.tsx` (E3a-P8).
- `/audit` sigue cargada con `React.lazy` y sin enlace en el riel.
- **Comprobación:**
  - Navegar, filtrar por género, buscar por título y abrir una ficha.
  - Funciona durante un arranque en frío (`down -v` y `up`) con la curación en curso.
  - Revisión a 360, 768 y 1440 px, con teclado y con `prefers-reduced-motion`.
  - La fila muestra la tarjeta siguiente asomando.
### Commit 5: `feat(frontend): ficha de detalle con sinopsis, reparto y criticas paginadas con validacion e2e` [ ]
- **Funcionalidad única:** ficha `/pelicula/:id` y validación de punta a punta.
- **Archivos previstos:** `frontend/src/pages/DetallePelicula.tsx` (datos técnicos, reparto, director, `plot` y `fullplot`, críticas paginadas con orden por fecha o rating, estado "película no disponible" ante 404) y `scripts/test_catalog_flow.py` (flujo del catálogo vía gateway).
- **Comprobación:**
  - `python scripts/test_catalog_flow.py` en verde.
  - Ficha navegable con reseñas paginadas.
  - Frontend sin resolución de Mongo ni RabbitMQ (`scripts/verify-network.sh` en verde).
  - Arranque en frío completo y segundo arranque con el catálogo usable.
  - Respuestas del catálogo con tiempos razonables sobre ~20.000 películas.
---
 
## 7. Riesgos y criterios de salida
 
**Riesgos**
- Posters muertos o bloqueados por hotlinking: mitigado por el reemplazo con título (D02), pendiente de verificar (E3a-P11).
- Orden inconsistente entre páginas durante el arranque en frío: mitigado por el desempate del reader; el orden por año cambia al terminar la curación (los años string ordenan distinto que los numéricos) y la grilla puede reordenarse una vez.
- Película consolidada por la deduplicación mientras se la mira: estado "no disponible" en la ficha.
- Versión de React: resuelta en E3a-P7 antes del Commit 3.
- Dependencias nuevas del frontend: limitadas a las aprobadas por la skill.
**Criterio de salida de la etapa**
- Los 5 commits en `[x]` con su comprobación.
- Merge a `main` con `--no-ff` o pull request.
- Desde un clon limpio de `main`: `docker compose up --build` y `scripts/verify-network.sh` en verde.
- Catálogo, filtros, búsqueda y ficha funcionando también durante la curación.
---
 
## 8. Cambios necesarios en otros servicios (pendientes, no implementados aquí)
 
- `data-reader`: desempate por `_id`, TTL de la caché de géneros y revisión del health (ver `Plan_Fix_Pre_E3a.md`).
- E3b: `catalog-service` incorpora de nuevo la conexión a RabbitMQ para consumir eventos de `system.events`; el estado real reemplaza al banner provisorio.
- E4: `@radix-ui/react-popover` para el selector de usuario.
- E6a: el selector de idioma reutiliza las fichas y reseñas de esta etapa.
 