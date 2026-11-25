# Plan: carrusel hero de 5 películas (DCIC-Flix26)

Mejora 1 de 5 de la serie de agregados de frontend posteriores al plan E0 a E7. Cada mejora se planifica, se aprueba y se implementa por separado.

- **Rama:** `feat/hero-carrusel`, creada desde `main`.
- **Alcance:** solo frontend. No se tocan backend, contratos, compose ni topología de redes, así que la suite `scripts/verify-network.sh` y el arranque no se ven afectados.
- **Pedido original:** un carrusel de 5 películas expandidas al inicio del menú principal, de las cuales una es la que hoy figura en el hero y las otras 4 son aleatorias, que cambian de una a otra cada 5 segundos.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, archivos completos, comprobación corrida por el equipo, aprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas. Este cambio no maneja claves ni toca `llm-service`.

## Decisiones cerradas

| # | Decisión |
| --- | --- |
| H1 | Las 5 películas salen de una página aleatoria del catálogo, filtrando las que no tienen póster ni título. |
| H2 | La rotación usa estado propio (temporizador y `AnimatePresence`), sin el plugin de autoplay de Embla. |
| H3 | Comportamientos de UX incluidos: pausa con mouse o foco, respeto de `prefers-reduced-motion`, indicadores clicables, reinicio del contador al saltar a mano, pausa con la pestaña oculta y precarga del póster siguiente. |

### Supuestos de implementación (a confirmar)

| # | Supuesto |
| --- | --- |
| S1 | El total del catálogo, necesario para sortear la página aleatoria, se toma de la primera página de la grilla (`data.pages[0].total`). No agrega peticiones, pero el hero espera a que cargue la grilla y mientras tanto muestra un bloque de reserva. |
| S2 | Un póster que falla al cargar se descarta del carrusel y la rotación sigue con las películas restantes. |

## Hallazgos del código actual

- `Hero.tsx` recibe una única película. `Catalogo.tsx` toma la primera con póster de las 24 destacadas (`page=1`, `page_size=24`), así que hoy el hero es siempre el mismo.
- `GET /api/movies` limita `page_size` a 48 en `catalog-service`. Se piden 48 películas de una página aleatoria y se sortean 5.
- La query `destacadasData` de `Catalogo.tsx` solo alimenta el hero. Se elimina y la reemplaza el hook nuevo, por lo que la cantidad de peticiones no cambia.
- El `QueryClient` ya tiene `refetchOnWindowFocus: false`, así que el resultado cacheado no cambia mientras el usuario mira el hero.
- `main.tsx` ya envuelve la app en `MotionConfig reducedMotion="user"`. Eso cubre las animaciones de `motion`, pero no un temporizador, por lo que la rotación debe consultar `prefers-reduced-motion` por su cuenta.
- `Hero.tsx` usa `<img>` directos, sin `onError`. Un póster roto deja un hero sin imagen.
- El frontend no tiene framework de tests y `tsconfig.json` usa `strict` con `noUnusedLocals` y `noUnusedParameters`. No se agrega Vitest; la verificación es `tsc`, `vite build` y una checklist manual.
- `mensajes.ts` tiene 6 idiomas (es, en, pt, fr, de, it). Toda clave nueva se agrega en los seis.
- Los pósters se cargan con `referrerPolicy="no-referrer"`. La precarga debe respetarlo.

## Diseño

### `hooks/usePeliculasHero.ts` (nuevo)

- Entradas: `total` y `habilitado`.
- Elige la página aleatoria una sola vez por montaje de `Catalogo`, con un `useRef`. Si el usuario filtra y luego limpia los filtros, el hero no cambia.
- Pide `page_size = 48` con `staleTime: Infinity` y la clave `['peliculas', 'hero', pagina]`.
- El filtrado por póster y título, el mezclado (Fisher-Yates) y el `slice(0, 5)` ocurren dentro del `queryFn`, de modo que el resultado queda cacheado y no se vuelve a mezclar en cada render.
- Devuelve `{ peliculas, cargando }`. Si no hay ninguna película válida, el hero no se renderiza, igual que hoy cuando no hay película.

### `hooks/useRotacionAutomatica.ts` (nuevo)

- Entradas: `total`, `intervaloMs`, `pausado`. Salida: `{ indice, irA }`.
- Un efecto con `setTimeout` que depende de `indice` y `pausado`. Como se reprograma en cada cambio de `indice`, el salto manual reinicia el contador sin lógica adicional.
- La rotación se detiene si:
  - `total <= 1`;
  - `pausado` es verdadero;
  - `document.visibilityState` no es `visible` (listener de `visibilitychange`);
  - `matchMedia('(prefers-reduced-motion: reduce)')` coincide (con listener de cambio).
- Al reanudar tras una pausa, el contador arranca completo (5 s).
- Exporta la constante `INTERVALO_HERO_MS = 5000`, que también usa la barra de progreso.

### `componentes/CarruselHero.tsx` (nuevo)

- Props: `peliculas: PeliculaResumen[]`.
- Estado propio de `pausado` (pointer enter y leave, focus y blur sobre el contenedor) y de `rotos` (ids con póster fallido).
- Póster roto: se excluye la película de la lista activa y los indicadores se recalculan sobre la lista filtrada.
- Transición: un contenedor `grid` donde cada slide ocupa `col-start-1 row-start-1`. Dentro, `AnimatePresence` con fundido cruzado, de modo que los dos slides se superponen durante la transición y no hay salto de altura. Cada slide lleva `key` por id de película, así que el texto también anima su entrada al cambiar.
- Indicadores: una fila de botones, uno por película, bajo el botón "Ver ficha". El activo lleva `aria-current` y una barra de progreso con animación CSS (`scaleX` de 0 a 1), con `animationDuration` tomada de `INTERVALO_HERO_MS`, reinicio mediante `key={indice}` y `animation-play-state: paused` cuando `pausado` es verdadero. Con reduced-motion el indicador activo queda sólido, sin animación.
- Precarga: un efecto crea `new Image()` para el póster del slide siguiente, con `referrerPolicy = 'no-referrer'`.
- Accesibilidad:
  - `<section aria-roledescription="carrusel">` con `aria-label` traducido.
  - Cada slide es `role="group"`, `aria-roledescription="diapositiva"` y `aria-label="N de 5"`.
  - `aria-live="off"` mientras rota y `"polite"` en pausa.
  - Solo el slide activo está en el DOM, por lo que sigue habiendo un único `<h1>` por página.

### `componentes/Hero.tsx` (modificado)

- El contenedor pasa de `<header>` a un elemento sin rol de banner, para no duplicar landmarks (la cabecera real está en `App.tsx`).
- Recibe `onPosterRoto` y lo dispara desde el `onError` de ambos `<img>`.
- Sigue siendo un componente de presentación y no conoce la rotación.

### `pages/Catalogo.tsx` (modificado)

- Se eliminan la query `destacadasData` y la variable `peliculaHero`.
- Se agrega `usePeliculasHero(total, !modoFiltrado)`, con `total` tomado de la primera página de la grilla.
- Mientras el hero carga se muestra un bloque de reserva `min-h-[70svh]` con la clase `.esqueleto` de `index.css`, para evitar saltos de layout.
- La condición de visibilidad sigue siendo `!modoFiltrado`.

### Otros archivos

| Archivo | Cambio |
| --- | --- |
| `tailwind.config.js` | Keyframe `hero-progreso`. La duración va inline desde la constante. |
| `i18n/mensajes.ts` | Claves `hero_region`, `hero_diapositiva` y `hero_ir_a` en los 6 idiomas. Antes se verifica cómo interpola parámetros `t()` en `IdiomaContext.tsx`. |
| `api/cliente.ts` | Sin cambios: `obtenerPeliculas` ya admite `page` y `page_size`. |

## Commits

El orden evita commits con código sin usar y deja cada uno verificable en el navegador.

### C1. `feat(frontend): selección aleatoria de películas para el hero`

- **Archivos:** `hooks/usePeliculasHero.ts` (nuevo), `pages/Catalogo.tsx`.
- **Contenido:** el hook, la eliminación de `destacadasData`, el bloque de reserva y `Hero` mostrando la primera de las 5 películas.
- **Comprobación:**
  - Cada recarga muestra un hero distinto y siempre con póster.
  - El bloque de reserva aparece durante la carga y no hay salto de layout.
  - Al filtrar y limpiar filtros, el hero no cambia.

### C2. `feat(frontend): carrusel hero con fundido e indicadores`

- **Archivos:** `componentes/CarruselHero.tsx` (nuevo), `componentes/Hero.tsx`, `pages/Catalogo.tsx`, `i18n/mensajes.ts`.
- **Contenido:** carrusel con cambio manual mediante indicadores, fundido cruzado, descarte de pósters rotos y claves de i18n.
- **Comprobación:**
  - Los 5 indicadores cambian de slide con fundido cruzado.
  - Un póster con URL inválida se descarta y quedan 4 indicadores.
  - Los textos nuevos aparecen en los 6 idiomas.
  - Hay un único `<h1>` en la página.

### C3. `feat(frontend): rotación automática del hero cada 5 s`

- **Archivos:** `hooks/useRotacionAutomatica.ts` (nuevo), `componentes/CarruselHero.tsx`, `tailwind.config.js`.
- **Contenido:** rotación, barra de progreso, precarga, pausas y reinicio manual.
- **Comprobación:**
  - Rota cada 5 s y la barra de progreso coincide con el intervalo.
  - Pausa con el mouse encima y al navegar con Tab dentro del hero. Al salir, el contador empieza de cero.
  - Un clic en un indicador salta y reinicia los 5 s.
  - Con la pestaña en segundo plano no se acumulan saltos al volver.
  - Con reduced-motion activado en el sistema no rota ni anima.
  - El póster siguiente ya está en caché al cambiar (pestaña Network, sin parpadeo).

### Validación previa de cada commit

`npm ci`, `tsc` y `vite build` en el entorno de Claude. El resto de las comprobaciones las corre el equipo con `docker compose up --build`.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| Menos de 5 películas con póster en la página sorteada | Se piden 48 y se filtra. Si quedan menos de 5, se muestran las disponibles. |
| Hero con una sola película | Sin indicadores ni rotación (`total <= 1`). |
| La grilla tarda en responder y el hero espera | Bloque de reserva. Si hiciera falta, se desacopla con una sonda `page_size=1`, a costa de una petición más. |
| Usuarios en pantallas táctiles no pueden pausar con hover | La rotación continúa. Un botón explícito de pausa queda fuera de esta mejora por no estar en lo aprobado, pero conviene considerarlo por accesibilidad (WCAG 2.2.2). |
| `StrictMode` ejecuta efectos dos veces en desarrollo | El efecto de rotación limpia su `setTimeout` en el cleanup y el hook de selección fija la página en un `useRef`. |

## Criterio de salida

- Los tres commits en `feat/hero-carrusel`.
- `npm run build` sin errores.
- `docker compose up --build` en verde desde un clon limpio.
- Checklist manual del commit C3 completa.
- Merge a `main` con `--no-ff` o pull request.

## Cambios necesarios en otros servicios

Ninguno. Si más adelante se quisiera que el hero muestre solo películas bien valoradas, haría falta un endpoint de selección en `catalog-service`, lo que reabre la decisión H1.

## Mejoras pendientes de la serie

1. Carrusel hero de 5 películas (este plan).
2. Hover de las tarjetas tapado por la fila de abajo en los carruseles de recomendaciones y de géneros.
3. Más carruseles de géneros (terror, drama, etc.).
4. Historial de opiniones con el título de la película en lugar del código.
5. Opciones de películas y series en el riel lateral izquierdo, bajo inicio e historial.