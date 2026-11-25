# Plan: título de la película en el historial de opiniones (DCIC-Flix26)

Mejora 4 de 5 de la serie de agregados de frontend posteriores al plan E0 a E7. Cada mejora se planifica, se aprueba y se implementa por separado.

- **Rama propuesta:** `feat/historial-titulos`.
- **Alcance:** a diferencia de los planes 1 a 3, este toca backend (`data-reader` y `user-service`) además del frontend. El motivo está en el diagnóstico.
- **Pedido original:** en la ventana de historial, cuando se muestra el historial de opiniones, en lugar de `Película: <código>` mostrar `Película: <título>`.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, archivos completos, comprobación corrida por el equipo, aprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas. Los tokens de servicio siguen leyéndose desde `/run/secrets`; este cambio no agrega ninguno.

## Diagnóstico

- La vista imprime `Película: {r.movie_id}` porque el backend nunca devuelve el título. `UserReviewPublic` (en `user-service`) solo tiene `id`, `movie_id`, `user_id`, `user_name`, `rating`, `comment` y `date`, y las reseñas guardadas en Mongo tampoco incluyen el título. Cambiar solo el frontend no alcanza.
- El gateway reenvía la respuesta de `user-service` sin transformarla (`forward_user_request`). Un campo nuevo en `user-service` llega al navegador sin tocar el gateway.
- `data-reader` ya tiene `POST /movies/batch` (películas por lista de ids, con `MoviesBatchParams` y el método `get_movies_batch` en `flix_common`). Su matriz de permisos no incluye a `user_service`: hoy solo `catalog`, `recommender` y `cleaning_agent`. Además, el handler usa `SCOPE_MOVIES_READ` en lugar de su propia entrada `POST:/movies/batch`.
- `user_service` sí puede leer películas de a una (`GET:/movies/{movie_id}`) y ya lo hace para validar interacciones. Pedirlas por lote no abre una superficie de datos nueva, pero sí modifica la matriz RBAC, por lo que se deja explícito para aprobación.
- `MoviesBatchParams` exige al menos un id (`min_length=1`), por lo que no debe llamarse al lote con una lista vacía.
- Infraestructura: ninguna. `user-service` ya habla con `data-reader` por HTTP; no hay redes, colas ni cambios de compose.
- Observación fuera de alcance: en la misma vista están hardcodeados en español "Página X de Y", "Anterior", "Siguiente" y el `aria-label` de la sección. No se modifican salvo pedido explícito.

## Decisiones

### D1. De dónde sale el título

| Opción | Pros | Contras |
| --- | --- | --- |
| A. El frontend pide cada película (`GET /api/movies/{id}`) | Cero backend. | 15 peticiones por página (N+1), parpadeo de títulos, y se trae la ficha completa solo para leer un campo. |
| B. Endpoint nuevo `/api/movies/batch` (gateway y `catalog-service`) consultado por el frontend | `user-service` queda intacto. Reutilizable por otras vistas. | Dos viajes en serie (historial y luego títulos), con parpadeo. Toca gateway, `catalog-service` y frontend. |
| **C. `user-service` agrega `movie_title` a cada reseña usando el lote de `data-reader` (recomendada)** | Una sola petición y sin parpadeo. El gateway no cambia. El frontend solo agrega un campo opcional. | Amplía el permiso de `user_service` en la matriz RBAC. El lote devuelve documentos crudos completos, más datos de los necesarios entre servicios internos. |
| D. `data-reader` hace un `$lookup` en `get_reviews_by_user` | Un único acceso a Mongo. | Cambia el modelo compartido `ReviewItem` de `flix_common` y afecta a todos los consumidores. Mayor radio de impacto. |

**Recomendación: C.** El costo de datos crudos es chico (una página de 15 películas en tráfico interno) y no justifica modificar el handler del lote, que el agente de limpieza necesita crudo.

### D2. Qué mostrar si la película no existe

Hay reseñas huérfanas durante el arranque en frío (el agente las elimina al curar). Se propone mostrar el texto "Película no disponible" sin enlace, en lugar del código, porque un enlace a una ficha inexistente daría 404. Alternativa: mostrar el código como hoy. **Recomendación: el texto.**

### D3. Traducir la etiqueta "Película"

Hoy está hardcodeada en español. Se propone la clave `historial_pelicula` en los 6 idiomas, junto con la del texto de D2 (`historial_pelicula_no_disponible`), para que el historial siga la selección de idioma como el resto de la interfaz. **Recomendación: hacerlo.**

### D4. Si falla la consulta de títulos

Si el lote de `data-reader` da error, el historial no debe fallar: `user-service` registra un warning y devuelve las reseñas con `movie_title: null`, que el frontend muestra con el texto de D2. **Recomendación: degradación elegante** en lugar de devolver un error 5xx.

## Diseño

### `services/data-reader/auth.py`

- Agregar `user_service` a la entrada `POST:/movies/batch` de `ENDPOINT_SCOPES`.
- Definir `SCOPE_MOVIES_BATCH` a partir de esa entrada.

### `services/data-reader/main.py`

- `get_movies_batch` pasa a depender de `SCOPE_MOVIES_BATCH` en lugar de `SCOPE_MOVIES_READ`. `GET /movies` y el resto de las rutas no cambian de permisos.

### `services/user-service/main.py`

- `UserReviewPublic` suma `movie_title: str | None = None`.
- En `get_user_reviews`, después de leer la página: reunir los `movie_id` únicos y, si hay alguno, llamar a `reader.get_movies_batch(ids)`. Con una página vacía no se llama. Construir un mapa `id → título` con el título sin espacios sobrantes (en el arranque en frío los títulos aún pueden traer espacios) y asignarlo a cada reseña.
- Si el lote falla, aplicar D4.
- El tamaño máximo está cubierto: `page_size` llega a 500 y el lote admite 500.

### `frontend/src/tipos.ts`

- `Resena` suma `movie_title?: string | null`. Es opcional porque `Resena` también se usa en las reseñas de la ficha de película, que no lo traen.

### `frontend/src/pages/HistorialUsuario.tsx`

- El enlace muestra `{t('historial_pelicula')}: {r.movie_title}` y mantiene `to={/pelicula/${r.movie_id}}`.
- Sin título (D2): texto "Película no disponible" sin enlace.
- Se agregan `min-w-0` y `break-words` para que un título largo no desborde el contenedor flex.

### `frontend/src/i18n/mensajes.ts`

- Dos claves nuevas en los 6 idiomas (D3).

No cambian el gateway, `flix_common`, `docker-compose.yml` ni las redes.

## Commits

### C1. `feat(data-reader): lectura de películas por lote para user-service`

- **Archivos:** `services/data-reader/auth.py`, `services/data-reader/main.py`, `services/data-reader/tests/test_auth.py`.
- **Contenido:** el cambio RBAC descripto arriba y casos de test: `user_service` recibe 200 en `/movies/batch`, y el resto de la matriz sigue igual (por ejemplo, que no pueda leer `GET /movies` ni reseñas por lote).
- **Comprobación:** `pytest` y `ruff check` de `data-reader` en verde, y `docker compose up --build` en verde.

### C2. `feat(user-service): título de película en el historial de reseñas`

- **Archivos:** `services/user-service/main.py`, `services/user-service/tests/test_users.py`.
- **Contenido:** el campo `movie_title`, el enriquecimiento por lote y la degradación de D4.
- **Tests:**
  - historial con títulos;
  - película ausente del lote (`movie_title: null`);
  - fallo del lote (el endpoint responde 200);
  - página vacía (sin llamada al lote);
  - títulos con espacios sobrantes.
- **Comprobación:** `pytest` y `ruff check` de `user-service` en verde. Con la pila levantada, `GET /api/users/usr_0001/reviews` devuelve `movie_title` en cada item.

### C3. `feat(frontend): título de la película en el historial`

- **Archivos:** `frontend/src/tipos.ts`, `frontend/src/pages/HistorialUsuario.tsx`, `frontend/src/i18n/mensajes.ts`.
- **Comprobación:**
  1. El historial muestra "Película: <título>", con enlace a la ficha.
  2. En Network hay una sola petición de reseñas por página y la respuesta ya trae `movie_title`.
  3. Una reseña con película inexistente muestra "Película no disponible", sin enlace y sin romper la página (caso natural durante el arranque en frío, por las reseñas huérfanas).
  4. La etiqueta cambia con el selector de idioma, en los 6 idiomas.
  5. Una opinión nueva enviada desde una ficha aparece en el historial con su título.
  6. Un título largo no desborda la tarjeta.

### Validación previa de Claude

`ruff` y `pytest` de `data-reader` y `user-service` si sus dependencias se pueden instalar en el entorno de Claude, más `tsc` y `vite build` del frontend. Lo que requiera Docker lo corre el equipo, incluyendo `scripts/verify-network.sh` para confirmar que la topología no cambió.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| Ampliar el RBAC de `data-reader` | Es una sola entrada, cubierta por test de matriz, y `user_service` ya lee esas mismas películas una por una. |
| El lote devuelve documentos crudos completos | Son hasta 15 películas por página en tráfico interno. Si más adelante pesa, se puede agregar un endpoint de títulos dedicado (reabre D1). |
| Títulos con espacios o tipos inesperados durante la curación | Se normaliza con `strip()` y se tolera un título ausente o no textual. |
| Más latencia en el historial | Una consulta por lote sobre un máximo de 15 ids por página, resuelta por `_id`; despreciable frente al resto de la petición. |
| Conflicto de merge en `mensajes.ts` con el plan 1 | Ambos solo agregan claves; la resolución es trivial al mergear en orden. |

## Criterio de salida

- Tres commits en `feat/historial-titulos`.
- Tests y `ruff` de `data-reader` y `user-service` en verde, y `npm run build` sin errores.
- `docker compose up --build` en verde desde un clon limpio y suite de red sin cambios.
- Checklist manual del commit C3 completa.
- Merge a `main` con `--no-ff` o pull request.

## Cambios necesarios en otros servicios

Forman parte de este mismo plan (C1 y C2): `data-reader` y `user-service`. El gateway, `catalog-service`, `flix_common` y el compose no cambian.

## Mejoras de la serie

1. Carrusel hero de 5 películas.
2. Expansión de las tarjetas tapada en los carruseles.
3. Más carruseles de géneros.
4. Historial de opiniones con el título de la película (este plan).
5. Opciones de películas y series en el riel lateral izquierdo, bajo inicio e historial.
6. Candidata: componente compartido para los tres carruseles horizontales.
7. Candidata: orden por valoración en las filas de género (requiere backend).