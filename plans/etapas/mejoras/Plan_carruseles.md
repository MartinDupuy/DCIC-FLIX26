# Plan: más carruseles de géneros (DCIC-Flix26)

Mejora 3 de 5 de la serie de agregados de frontend posteriores al plan E0 a E7. Cada mejora se planifica, se aprueba y se implementa por separado.

- **Rama propuesta:** `feat/carruseles-genero`.
- **Alcance:** solo frontend. No se tocan backend, contratos, compose ni topología de redes.
- **Pedido original:** más carruseles de géneros en el menú principal (terror, drama, etc.).
- **Orden de trabajo:** el plan 1 (hero) también modifica `Catalogo.tsx`. Se recomienda implementar este plan con los planes 1 y 2 ya mergeados y la rama creada desde el `main` actualizado, para evitar conflictos.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, archivos completos, comprobación corrida por el equipo, aprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas. Este cambio no maneja claves.

## Estado actual

- `Catalogo.tsx` tiene tres bloques `useQuery` copiados a mano (Action, Comedy, Sci-Fi), cada uno con 18 películas, y tres `<Fila>` hardcodeadas en el JSX. Agregar 7 géneros más con ese patrón triplicaría el código repetido.
- Las tres consultas se disparan juntas al cargar la home, aunque la mayoría de las filas queden fuera de pantalla.
- `GENEROS_DESTACADOS` (Action, Comedy, Drama, Sci-Fi) existe, pero solo se usa como lista de respaldo del menú desplegable. Drama figura ahí y nunca tuvo fila.
- `useCentinela` (IntersectionObserver con `rootMargin: 600px`) ya existe y se usa para el scroll infinito de la grilla. Puede reutilizarse para carga diferida.
- `/api/movies` solo expone `genre`, `page` y `page_size` en el gateway. El orden dentro de cada fila lo define `data-reader` por defecto: año descendente, es decir, las 18 películas más recientes de cada género.
- El filtro `genre` de `data-reader` combina igualdad exacta con un regex insensible a mayúsculas por subcadena. Por eso, por ejemplo, "Music" también traería "Musical".

### Géneros disponibles en el dataset

Todas las películas con género tienen póster. Conteos aproximados del dataset crudo:

| Género | Películas | Género | Películas |
| --- | ---: | --- | ---: |
| Drama | 11.354 | Biography | 1.241 |
| Comedy | 5.769 | Family | 1.131 |
| Romance | 3.125 | Mystery | 1.106 |
| Crime | 2.346 | Fantasy | 989 |
| Thriller | 2.345 | Sci-Fi | 915 |
| Action | 2.272 | Animation | 780 |
| Adventure | 1.866 | War | 684 |
| Documentary | 1.702 | Western | 247 |
| Horror | 1.560 | | |

`mensajes.ts` no traduce Biography, Musical, Sport, Short, Film-Noir ni News. Si se usara alguno, habría que agregar su traducción en los 6 idiomas. Con los géneros propuestos en D1 no hace falta ninguna clave nueva.

## Decisiones

### D1. Qué géneros agregar

| Opción | Géneros | Pros | Contras |
| --- | --- | --- | --- |
| **A. 10 filas (recomendada)** | Action, Comedy, Drama, Horror, Sci-Fi, Thriller, Romance, Adventure, Animation, Crime | Cubre los pedidos (terror, drama) y géneros populares y variados. Todos tienen traducción y más de 780 películas. | Home más larga. |
| B. 6 filas | Action, Comedy, Drama, Horror, Sci-Fi, Thriller | Más liviana. | Poca variedad para un catálogo de 20.000 títulos. |
| C. 17 filas | Todos los que ya tienen traducción | Máxima exploración. | Scroll muy largo. La grilla y el menú de géneros ya cubren esa exploración. |

Orden propuesto, intercalando géneros distintos para que dos filas parecidas no queden pegadas: Action, Comedy, Drama, Horror, Sci-Fi, Thriller, Romance, Adventure, Animation, Crime.

### D2. Estructura de código

| Opción | Pros | Contras |
| --- | --- | --- |
| A. Copiar el patrón actual 7 veces más | Cero diseño nuevo. | 10 bloques `useQuery` y 10 `<Fila>` repetidos. Penaliza la rúbrica de calidad de código. Todas las filas piden datos a la vez. |
| B. Constante con la lista, `useQueries` y `.map` en `Catalogo.tsx` | Sin duplicación y sin componente nuevo. | `Catalogo.tsx` sigue creciendo. Las 10 peticiones salen juntas al cargar. |
| **C. Componente `FilaGenero` con su propia consulta y carga diferida (recomendada)** | Sin duplicación y `Catalogo.tsx` se achica. La home inicial hace pocas peticiones: cada fila pide sus datos cuando está a menos de 600 px de la pantalla. Escala si se suman géneros. | Un archivo nuevo. Mientras no cargan, las filas muestran un esqueleto. |

### D3. Orden de películas dentro de cada fila

Hoy es por año descendente (valor por defecto de `data-reader`). Ordenar por valoración IMDb exigiría exponer `sort_by` en `/api/movies` del gateway, del `catalog-service` y del contrato con `data-reader`, lo que es backend y excede este pedido. Se recomienda mantener el orden actual. Si más adelante se quieren filas "mejor valoradas", se trata como una mejora aparte.

### D4. Cantidad por fila

Se mantienen las 18 películas por fila actuales.

## Diseño

### `componentes/FilaGenero.tsx` (nuevo)

- Props: `genero` y `prioridad` (opcional).
- Estado `visible`, que se activa desde `useCentinela` cuando el contenedor entra en el margen de 600 px. Se usa un callback estable con `useCallback`, porque el hook reinstala el observador cuando el callback cambia.
- `useQuery` con la misma clave actual `['peliculas', 'fila', genero]`, `enabled: visible`, `staleTime: 60_000` y `page_size: 18`. Al mantener la clave no cambia la caché existente.
- Envuelve `<Fila>` en un `div` con la referencia del centinela. `<Fila>` recibe `cargando={!data}`, de modo que el esqueleto aparece tanto antes de pedir como mientras carga, y el layout no salta.
- El título usa `traducirGenero(genero)`, como hoy.

### `componentes/Fila.tsx` (modificado, cambio chico)

- Nueva prop opcional `cargando`. Si es verdadera, renderiza el título y una fila de `EsqueletoTarjeta` con los mismos `basis-*` que las tarjetas reales, sin duplicar esas clases en otro componente.
- Si no está cargando y no hay películas, sigue devolviendo `null`.

### `pages/Catalogo.tsx` (modificado)

- Se agrega la constante `GENEROS_FILAS` con la lista de D1 y se eliminan los tres `useQuery` de Action, Comedy y Sci-Fi junto con sus tres `<Fila>`.
- El contenedor `space-y-4` pasa a hacer `GENEROS_FILAS.map`, con `prioridad` solo en la primera.
- Se quita el `enabled: !generoSeleccionado && !busquedaDebounced` de esas consultas: como el contenedor ya se renderiza solo con `!modoFiltrado`, los componentes se desmontan al filtrar.
- `GENEROS_DESTACADOS` no se modifica: sigue siendo la lista de respaldo del menú.

No se modifican `api/cliente.ts`, `mensajes.ts` ni `tailwind.config.js`.

## Commits

La separación hace que el primer commit sea una refactorización sin cambio visible y el segundo agregue los géneros.

### C1. `refactor(frontend): fila de género con carga diferida`

- **Archivos:** `componentes/FilaGenero.tsx` (nuevo), `componentes/Fila.tsx`, `pages/Catalogo.tsx`.
- **Contenido:** `FilaGenero`, prop `cargando` en `Fila`, y `Catalogo.tsx` mapeando sobre una constante con las 3 filas actuales.
- **Comprobación:**
  1. La home muestra las mismas 3 filas de antes.
  2. En la pestaña Network, las filas fuera de pantalla no piden datos hasta que se acercan.
  3. Mientras cargan se ve el esqueleto, sin saltos de layout.
  4. Al filtrar por género o buscar, las filas desaparecen. Al limpiar filtros vuelven desde la caché.

### C2. `feat(frontend): carruseles de terror, drama y otros géneros`

- **Archivos:** `pages/Catalogo.tsx`.
- **Contenido:** la constante `GENEROS_FILAS` pasa a las 10 filas de D1.
- **Comprobación:**
  1. Aparecen las 10 filas en el orden acordado, con sus títulos traducidos al cambiar el idioma en los 6 idiomas.
  2. Al hacer scroll, cada fila pide sus datos justo antes de entrar en pantalla.
  3. Funciona en arranque en frío, con la curación en curso.
  4. El hover de las tarjetas se ve correctamente en las filas nuevas (depende del plan 2).

### Validación previa de Claude

`npm ci`, `tsc` y `vite build` en el entorno de Claude. El frontend no tiene framework de tests y no corresponde agregarlo para este cambio.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| Una fila devuelve cero películas y desaparece, moviendo el layout | Con los géneros de D1 no ocurre (todos tienen cientos de películas). Si se agrega uno nuevo, se verifica antes. |
| Regex por subcadena en el filtro de género | Ningún género de D1 es subcadena de otro. Si se agrega "Music", traería también "Musical": conviene evitarlo o resolverlo en `data-reader`. |
| Datos crudos con espacios (`" Drama "`) durante el arranque en frío | El filtro ya incluye el regex insensible a mayúsculas, así que las filas funcionan antes de la curación. |
| Más instancias de Embla en memoria | Son 10 carruseles livianos de 18 elementos, sin impacto apreciable. |
| Conflicto de merge con el plan 1 en `Catalogo.tsx` | Implementar después de mergear los planes 1 y 2. |

## Criterio de salida

- Dos commits en `feat/carruseles-genero`.
- `npm run build` sin errores.
- `docker compose up --build` en verde desde un clon limpio.
- Checklist manual completa.
- Merge a `main` con `--no-ff` o pull request.

## Cambios necesarios en otros servicios

Ninguno. Si más adelante se quisiera ordenar las filas por valoración (D3), harían falta cambios en el gateway, en `catalog-service` y en su contrato con `data-reader`.

## Mejoras de la serie

1. Carrusel hero de 5 películas (plan aprobado).
2. Expansión de las tarjetas tapada en los carruseles (plan elaborado).
3. Más carruseles de géneros (este plan).
4. Historial de opiniones con el título de la película en lugar del código.
5. Opciones de películas y series en el riel lateral izquierdo, bajo inicio e historial.
6. Candidata: componente compartido para los tres carruseles horizontales.
7. Candidata: orden por valoración en las filas de género (requiere backend).