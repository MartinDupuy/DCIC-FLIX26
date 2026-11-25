# Plan: películas y series en el riel lateral (DCIC-Flix26)

Mejora 5 de 5 de la serie de agregados de frontend posteriores al plan E0 a E7. Cada mejora se planifica, se aprueba y se implementa por separado.

- **Rama propuesta:** `feat/peliculas-series`.
- **Alcance:** es el plan más grande de la serie. Toca backend en cinco puntos (`flix_common`, `data-reader`, `catalog-service`, `api-gateway`) además del frontend, porque hoy ningún servicio permite filtrar por tipo de contenido. El motivo está en el diagnóstico.
- **Pedido original:** en el panel lateral izquierdo, debajo de los íconos de inicio y de historial, agregar dos opciones más: una que lleve a películas y otra a series.
- **Orden de trabajo:** este plan modifica `Catalogo.tsx`, `App.tsx` y `mensajes.ts`, que también tocan los planes 1 y 3. Se recomienda implementarlo en último lugar, con esos planes ya mergeados y la rama creada desde el `main` actualizado.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, archivos completos, comprobación corrida por el equipo, aprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas. Este cambio no maneja claves.
- El frontend solo habla con el gateway. El acceso a Mongo sigue mediado por `data-reader`.

## Diagnóstico

- El dataset tiene el campo `type` en los 19.842 documentos, con solo dos valores: `movie` (19.609) y `series` (233). No hay valores corruptos en ese campo.
- Ningún servicio filtra por `type`. La cadena actual de `GET /api/movies` es: gateway, `catalog-service`, `ReaderClient.list_movies` (en `flix_common`), `data-reader` y Mongo. Todos aceptan `genre` y `title_search`, ninguno acepta tipo.
- `MovieFilter` (contrato en `flix_common`) tampoco tiene un campo de tipo, y `_build_movies_query` de `data-reader` arma la consulta solo con género, título, año y valoración.
- Un filtro del lado del cliente no sirve: el catálogo está paginado en el servidor, así que filtrar en el navegador devolvería páginas incompletas o vacías.
- La proyección liviana del catálogo (`MOVIE_SUMMARY_PROJECTION`) no incluye `type`. No hace falta agregarlo: las vistas nuevas filtran por consulta y no muestran el tipo en cada tarjeta.
- `RielNavegacion` ya recibe una lista de ítems desde `App.tsx` y los dibuja tanto en la barra vertical de escritorio como en la barra inferior móvil. Agregar dos entradas a esa lista alcanza para el riel.
- `Catalogo.tsx` concentra los controles (menú de géneros, búsqueda), la grilla con scroll infinito y, en la vista de inicio, el hero, las recomendaciones y las filas por género. Todo eso se activa con `modoFiltrado`.
- El estado de filtros de `Catalogo` es local. Al navegar entre `/peliculas` y `/series` con el mismo componente, React podría conservar el género y la búsqueda del tipo anterior si no se fuerza un remontaje.
- El menú de géneros (`/api/genres`) es global: no depende del tipo.

## Decisiones

### D1. Qué muestran las páginas de películas y series

| Opción | Pros | Contras |
| --- | --- | --- |
| **A. Reutilizar `Catalogo` con una prop `tipo` (recomendada)**: sin hero, sin recomendaciones y sin filas por género, solo controles y grilla | Poco código nuevo. Mismos filtros de género y búsqueda, mismo scroll infinito y misma caché. | `Catalogo.tsx` suma otra condición. Hay que forzar el remontaje al cambiar de tipo. |
| B. Página nueva `CatalogoPorTipo` y extracción de `GrillaCatalogo` desde `Catalogo` | Separación clara de responsabilidades. | Refactor grande de un archivo que los planes 1 y 3 también modifican. Mayor riesgo de regresión. |
| C. Experiencia completa por tipo (hero y filas por género filtradas por tipo) | Más rica visualmente para películas. | Solo hay 233 series, por lo que la mayoría de las filas por género saldrían casi vacías. Implica más consultas y mucho más trabajo. |

### D2. Cómo viaja el filtro por el backend

- Parámetro `media_type` con valores `movie` y `series`, de punta a punta: frontend, gateway, `catalog-service`, `ReaderClient.list_movies`, `data-reader`. Se evita llamarlo `type` para no ocultar el builtin de Python en las firmas.
- Un alias de tipo `MediaType = Literal["movie", "series"]` definido una sola vez en `flix_common` y reutilizado en todos los servicios, de modo que un valor inválido recibe 422 de FastAPI sin código extra.
- En Mongo el filtro es una igualdad estricta sobre `type`.
- `/movies/count` no se modifica: ningún consumidor lo usa con filtros y agregar el parámetro sería código sin uso.

**Recomendación:** la propuesta anterior. La alternativa de un endpoint dedicado para series duplicaría el listado, la paginación y los tests.

### D3. Orden y ubicación de los accesos en el riel

Siguiendo el pedido: Inicio, Historial, Películas, Series, de arriba hacia abajo. Íconos en SVG inline, igual que los actuales (una claqueta para películas y una pantalla para series). En móvil la barra inferior pasa de 2 a 4 ítems.

### D4. Rutas

`/peliculas` y `/series`. El detalle ya usa `/pelicula/:id`. `NavLink` compara por segmento de ruta, por lo que `/peliculas` no se marca como activo dentro de una ficha.

### D5. Título de la grilla en las vistas por tipo

En una vista por tipo sin filtros, el encabezado de la grilla muestra el nombre de la sección con el total (por ejemplo "Películas (19.609)"). Con filtros activos se mantiene el texto actual de resultados de búsqueda.

## Diseño

### Backend

| Archivo | Cambio |
| --- | --- |
| `libs/flix_common/.../contracts/data_reader.py` | Define `MediaType` y agrega `media_type: MediaType \| None = None` a `MovieFilter`. |
| `libs/flix_common/.../client.py` | `list_movies` recibe `media_type` y lo envía como parámetro de consulta si está presente. `get_movies` lo hereda por `model_dump(exclude_none=True)` sin cambios. |
| `services/data-reader/main.py` | `get_movies` acepta `media_type`, lo pasa a `MovieFilter`, y `_build_movies_query` agrega `query["type"] = media_type`. Se combina con el filtro de género por AND. |
| `services/catalog-service/main.py` | `list_movies` acepta `media_type` y lo reenvía al cliente. |
| `services/api-gateway/main.py` | `get_movies` acepta `media_type` y lo reenvía en los parámetros hacia `catalog-service`. |

No cambian permisos RBAC, redes, colas, compose ni `docker-compose.yml`. Los demás consumidores de `MovieFilter` (agente de limpieza, recomendador) no se ven afectados porque el campo nuevo es opcional y se omite cuando es nulo.

### Frontend

| Archivo | Cambio |
| --- | --- |
| `api/cliente.ts` | `FiltrosCatalogo` suma `media_type` y `obtenerPeliculas` lo agrega a la consulta si está presente. |
| `pages/Catalogo.tsx` | Nueva prop opcional `tipo`. Una variable `esInicio = !tipo && !modoFiltrado` reemplaza a `!modoFiltrado` en las secciones exclusivas del inicio (hero, recomendaciones, filas). La clave de la grilla incluye `tipo` y la consulta envía `media_type`. Encabezado según D5. |
| `App.tsx` | Rutas `/peliculas` y `/series`, cada una con su `key` para forzar el remontaje, y dos ítems nuevos en `itemsRiel` con sus íconos. |
| `i18n/mensajes.ts` | `nav_peliculas` y `nav_series` en los 6 idiomas. Textos propuestos: es "Películas" y "Series", en "Movies" y "TV Series", pt "Filmes" y "Séries", fr "Films" y "Séries", de "Filme" y "Serien", it "Film" y "Serie". |

`RielNavegacion.tsx` no cambia. La vista de inicio (`/`) sigue mezclando películas y series como hoy.

## Commits

El orden va de abajo hacia arriba, de modo que cada commit deja el sistema coherente y arrancando.

### C1. `feat(common): filtro por tipo en MovieFilter y list_movies`

- **Archivos:** `data_reader.py` (contrato) y `client.py` de `flix_common`, más sus tests.
- **Comprobación:** `pytest` y `ruff check` de `flix_common` en verde. Un test del cliente confirma que `media_type` viaja como parámetro y que no se envía cuando es nulo.

### C2. `feat(data-reader): filtro por tipo en el listado de películas`

- **Archivos:** `services/data-reader/main.py` y sus tests.
- **Comprobación:**
  - `pytest` y `ruff check` de `data-reader` en verde.
  - Con la pila levantada, `GET /movies?page=1&page_size=5&media_type=series` devuelve solo series, y con `media_type=movie` solo películas.
  - Un valor inválido recibe 422.
  - Combinado con `genre`, aplica ambos filtros.

### C3. `feat(catalog): filtro por tipo en el listado de películas`

- **Archivos:** `services/catalog-service/main.py` y sus tests.
- **Comprobación:** `pytest` y `ruff check` de `catalog-service` en verde, y el parámetro llega a `data-reader`.

### C4. `feat(gateway): filtro por tipo en /api/movies`

- **Archivos:** `services/api-gateway/main.py` y sus tests.
- **Comprobación:**
  - `pytest` y `ruff check` de `api-gateway` en verde.
  - `GET /api/movies?media_type=series&page_size=5` devuelve series con `total` cercano a 233.
  - `media_type=movie` devuelve un total cercano a 19.609.
  - El resto de los parámetros siguen funcionando.
  - La suite `scripts/verify-network.sh` sigue en verde.

### C5. `feat(frontend): vistas de películas y series`

- **Archivos:** `api/cliente.ts`, `pages/Catalogo.tsx`, `App.tsx` (solo rutas) y `i18n/mensajes.ts`.
- **Comprobación:**
  1. `/peliculas` y `/series`, abiertas por URL directa, muestran solo controles y grilla, sin hero, recomendaciones ni filas por género.
  2. `/series` muestra alrededor de 233 títulos con scroll infinito, y `/peliculas` alrededor de 19.609.
  3. El filtro por género y la búsqueda funcionan dentro de cada tipo.
  4. Al pasar de `/peliculas` a `/series`, el género y la búsqueda se reinician.
  5. La vista de inicio `/` se comporta igual que antes.
  6. Los títulos se ven en los 6 idiomas.

### C6. `feat(frontend): accesos a películas y series en el riel lateral`

- **Archivos:** `App.tsx` (ítems y SVG del riel).
- **Comprobación:**
  1. En escritorio, el riel muestra Inicio, Historial, Películas y Series en ese orden, con el ítem activo marcado.
  2. En móvil, la barra inferior muestra los 4 ítems sin desbordar con ninguno de los 6 idiomas, incluso en un ancho de 320 px.
  3. Dentro de una ficha de película no queda activo "Películas".
  4. La navegación por teclado y los `aria-label` funcionan.

### Validación previa de Claude

`ruff` y `pytest` de `flix_common`, `data-reader`, `catalog-service` y `api-gateway` si sus dependencias se pueden instalar en el entorno de Claude, más `tsc` y `vite build` del frontend. Lo que requiera Docker lo corre el equipo.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| El cambio de `flix_common` obliga a reconstruir todas las imágenes | Es esperable con el build context en la raíz. El campo nuevo es opcional y los consumidores existentes no lo envían. |
| Los totales (233 y 19.609) pueden variar tras la curación por la deduplicación de películas | Los números del plan se toman del dataset crudo; el criterio de comprobación es "cercano a", y los reales se pueden contrastar con `/audit`. |
| El menú de géneros no se filtra por tipo, por lo que en `/series` algunos géneros pueden dar cero resultados | La vista ya muestra el mensaje de "no se encontraron películas". Si molesta, se puede acotar el menú por tipo como mejora aparte. |
| El estado local de `Catalogo` se arrastra al cambiar de ruta | Se fuerza el remontaje con `key` por tipo en las rutas. |
| La vista de inicio sigue mezclando series y películas | Es el comportamiento actual y no fue parte del pedido. Si se quisiera excluir las series del inicio, sería una decisión aparte. |
| Conflictos de merge con los planes 1 y 3 en `Catalogo.tsx`, `App.tsx` y `mensajes.ts` | Implementar este plan al final, sobre el `main` actualizado. Los cambios en `mensajes.ts` solo agregan claves. |

## Criterio de salida

- Seis commits en `feat/peliculas-series`.
- Tests y `ruff` de los cuatro componentes de backend en verde, y `npm run build` sin errores.
- `docker compose up --build` en verde desde un clon limpio, suite de red sin cambios.
- Checklists manuales de C2, C4, C5 y C6 completas.
- Merge a `main` con `--no-ff` o pull request.

## Cambios necesarios en otros servicios

Forman parte de este mismo plan: `flix_common`, `data-reader`, `catalog-service` y `api-gateway` (C1 a C4). No cambian `user-service`, `recommender-service`, `llm-service`, `cleaning-agent`, el compose ni las redes.

## Mejoras de la serie

1. Carrusel hero de 5 películas.
2. Expansión de las tarjetas tapada en los carruseles.
3. Más carruseles de géneros.
4. Historial de opiniones con el título de la película.
5. Opciones de películas y series en el riel lateral (este plan).
6. Candidata: componente compartido para los tres carruseles horizontales.
7. Candidata: orden por valoración en las filas de género (`data-reader` ya soporta `sort_by`; faltaría exponerlo en `catalog-service` y en el gateway).
8. Candidata: menú de géneros filtrado por tipo.