# Plan: manejo de películas y series sin póster ni reseñas (DCIC-Flix26)

Fix de catálogo y presentación posterior a la serie de 5 mejoras de frontend. Se planifica, aprueba e implementa por separado.

- **Rama propuesta:** `fix/peliculas-sin-poster`.
- **Alcance:** `services/data-reader` (priorización en listados) y `frontend` (filtrado en carruseles de género y placeholder visual en `Poster.tsx`). No se modifican contratos HTTP, `cleaning-agent`, `recommender-service`, `api-gateway`, `catalog-service` ni `docker-compose.yml`.
- **Problema original:** existen numerosas películas y series sin póster (o con URL de imagen caída) y con como máximo una reseña. En las primeras páginas de la grilla y en los carruseles de géneros aparecen como recuadros grises planos con texto, degradando la experiencia visual.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, comprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas.

## Diagnóstico

- **No son anomalías de datos:** La ausencia de `poster` o tener 0–1 reseñas pertenece a la *cola larga* (*long tail*) natural del dataset MFlix. Eliminar estos documentos en `cleaning-agent` causaría pérdida de títulos válidos para búsquedas por texto, el chatbot cinéfilo y recomendaciones basadas en contenido (*content-based*).
- **Ordenamiento actual en `services/data-reader/main.py`:** `get_movies` ordena por `[("year", -1), ("_id", 1)]` (o por `imdb.rating` / `imdb.votes` cuando se indica `sort_by`). Un estreno reciente sin póster aparece en la página 1 junto a películas con póster.
- **Carruseles en `frontend/src/componentes/FilaGenero.tsx`:** A diferencia de `usePeliculasHero.ts` (que filtra por `Boolean(p.poster && p.title)`), `FilaGenero` renderiza todos los ítems devueltos por `/api/movies`, mostrando tarjetas sin imagen en las filas destacadas del inicio.
- **Fallback en `frontend/src/componentes/Poster.tsx`:** Cuando `!src || fallo`, renderiza únicamente `<div className="... bg-surface-hover ...">{textoTitulo}</div>`, sin jerarquía visual ni tratamiento gráfico acorde al resto de la interfaz.

## Decisiones

### D1. Qué hacer con los títulos sin póster y con ≤ 1 reseña en MongoDB

| Opción | Pros | Contras |
| --- | --- | --- |
| **A. Conservarlos en la base y priorizar los que tienen póster al listar (recomendada)** | No se pierde catálogo ni metadatos. Las búsquedas por título y el chatbot siguen encontrándolos. El recomendador por contenido sigue funcionando. | Al llegar al final del scroll infinito siguen apareciendo tarjetas sin póster (mitigado por D3). |
| B. Eliminarlos en `cleaning-agent` | Desaparecen por completo de la UI. | Destruye datos válidos, reduce el catálogo de series (ya acotado a ~221) y rompe reseñas o referencias existentes. |
| C. Ocultarlos con un filtro duro `poster != null` en `GET /movies` | Nunca se ven tarjetas sin póster en la grilla. | El usuario no encontraría películas legítimas al buscarlas por nombre. |

**Recomendación: A.** Conservar la integridad del catálogo y resolver el problema por ordenamiento y presentación.

### D2. Mecanismo de priorización en `data-reader`

En `get_movies` (cuando se usa paginación por offset para el catálogo público y no hay `title_search`), usar un pipeline de agregación liviano:
1. `$match`: mismo `query` actual de `_build_movies_query`.
2. `$addFields`: `_has_poster` booleano/numérico (`1` si `poster` no es `null` ni `""`, `0` en caso contrario).
3. `$sort`: `{"_has_poster": -1, ...sort_spec}` (preserva el orden cronológico `year: -1` o por rating/votos dentro de cada grupo, colocando los títulos sin póster al final).
4. `$skip`, `$limit` y `$project` con `MOVIE_SUMMARY_PROJECTION`.

Cuando existe `title_search`, se mantiene la consulta directa por relevancia/año para que la coincidencia exacta por nombre no quede relegada si le falta imagen.

### D3. Mejora del fallback visual en `Poster.tsx`

En lugar de un bloque plano gris, renderizar un afiche tipográfico minimalista dentro del `aspect-[2/3]`:
- Fondo con degradado sutil (`bg-gradient-to-b from-surface-hover via-surface to-bg`) y borde discreto.
- Ícono SVG de claqueta o fotograma en baja opacidad.
- Título centrado con tipografía legible y `line-clamp-4` para que títulos largos no desborden.

### D4. Filtrado visual en `FilaGenero.tsx`

En los carruseles horizontales de géneros del inicio, priorizar o filtrar ítems que posean `poster` (si hay al menos uno con póster en la respuesta), manteniendo coherencia con `usePeliculasHero.ts`.

## Diseño

| Archivo | Cambio |
| --- | --- |
| `services/data-reader/main.py` | En `get_movies` (paginación por offset sin `title_search`), aplicar ordenamiento compuesto con `_has_poster: -1` antes del `sort_spec` elegido. |
| `services/data-reader/tests/test_candidates_filter.py` | Tests verificando que los títulos con póster preceden a los sin póster y que `title_search` conserva el comportamiento directo. |
| `frontend/src/componentes/Poster.tsx` | Rediseñar el estado fallback (`!src \|\| fallo`) con degradado, ícono SVG discreto y `line-clamp-4`. |
| `frontend/src/componentes/FilaGenero.tsx` | Filtrar ítems con `poster` cuando existan en el lote recibido para los carruseles de inicio. |

No cambian `flix_common`, `catalog-service`, `api-gateway`, `cleaning-agent`, `recommender-service`, `docker-compose.yml` ni las redes.

## Commits

### C1. `fix(data-reader): priorizar películas con póster en el listado paginado`

- **Archivos:** `services/data-reader/main.py`, `services/data-reader/tests/test_candidates_filter.py`.
- **Comprobación:**
  - `pytest` y `ruff check` de `data-reader` en verde.
  - Con la pila levantada, las primeras páginas de `GET /api/movies` y `GET /api/movies?media_type=series` muestran títulos con póster.
  - Buscar por `title_search` sigue devolviendo la película aunque no tenga póster.

### C2. `fix(frontend): mejorar fallback de póster y filtrar carruseles de género`

- **Archivos:** `frontend/src/componentes/Poster.tsx`, `frontend/src/componentes/FilaGenero.tsx`.
- **Comprobación:**
  - `npm run build` (`tsc && vite build`) sin errores.
  - En el inicio (`/`), los carruseles de géneros no muestran recuadros vacíos.
  - Al navegar hasta el final de la grilla o buscar un título sin póster/con URL rota, el placeholder se ve estilizado y sin desbordes.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| Latencia de `$addFields` + `$sort` en colección de ~19k documentos | El `$match` filtra primero (por `type` o `genre`) y el conjunto total es pequeño (~19k); se mantiene dentro de pocos milisegundos. |
| URLs de póster no nulas en DB pero que devuelven 404 en el navegador | El navegador dispara `onError` en `<img>` y `Poster.tsx` muestra el nuevo fallback estilizado. |
| Un género muy específico con pocas películas donde ninguna tenga póster | `FilaGenero` solo aplica el filtro si `itemsConPoster.length > 0`; si todas carecen de póster, muestra las tarjetas con el fallback mejorado en lugar de ocultar la fila. |

## Criterio de salida

- Dos commits en `fix/peliculas-sin-poster`.
- Tests y `ruff` de `data-reader` en verde, y `npm run build` en frontend sin errores.
- `docker compose up --build` en verde.
- Checklist manual de C1 y C2 verificada en vivo.
- Merge a `main` con `--no-ff` o pull request.
