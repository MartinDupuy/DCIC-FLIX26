# Plan: expansión de las tarjetas tapada en los carruseles (DCIC-Flix26)

Mejora 2 de 5 de la serie de agregados de frontend posteriores al plan E0 a E7. Cada mejora se planifica, se aprueba y se implementa por separado.

- **Rama propuesta:** `fix/hover-tarjetas`. Los planes anteriores solo definen `feat/` y `docs/`; se propone sumar `fix/` para correcciones. Si el equipo prefiere mantener `feat/`, el resto del plan no cambia.
- **Alcance:** solo frontend, solo CSS. No se tocan backend, contratos, compose ni topología de redes.
- **Pedido original:** cuando el mouse se mantiene sobre una película y esta se expande mostrando género y año, en los carruseles de recomendaciones y de géneros la expansión queda tapada por la película de debajo. Debe quedar por encima, como sucede en el catálogo.

## Reglas de trabajo

Se heredan las de los planes anteriores.

- Cada commit deja `docker compose up --build` en verde.
- Un commit por punto del plan, sin squash, y merge a `main` con `--no-ff` o pull request.
- Ciclo por commit: decisiones abiertas, aprobación, archivos completos, comprobación corrida por el equipo, aprobación y mensaje de commit.
- Antes de escribir código se leen los archivos existentes que el commit modifica.
- Sin comentarios explicativos en el código, sin código muerto y sin dependencias nuevas innecesarias.
- Sin credenciales hardcodeadas. Este cambio no maneja claves.

## Diagnóstico

El problema es de contextos de apilamiento (stacking contexts), no del hover en sí.

- `TarjetaPelicula` se eleva con `zIndex: 30` cuando está activa. El panel de género y año es un hijo absoluto de esa tarjeta (`top-full`) y depende de ese `z-index`.
- Embla escribe un `transform` (`translate3d`) en el contenedor que mueve las diapositivas, según el código de `embla-carousel@8.6.0` (`containerStyle.transform = translate(...)`). En las filas ese contenedor es el `<ul className="flex ...">`.
- Todo elemento con `transform` crea su propio stacking context. El `z-index: 30` de la tarjeta compite solo dentro de su `<ul>`. Hacia afuera, el `<ul>` completo pesa como un elemento de nivel 0.
- El `<ul>` de la fila siguiente viene después en el DOM, así que se pinta encima y tapa el panel de la fila anterior.
- En la grilla del catálogo no hay ningún ancestro con `transform`, por lo que el `z-index: 30` compite directamente con las tarjetas vecinas y gana. Por eso allí funciona.

### Alcance real del bug

- Afecta a `Fila` (géneros), `FilaRecomendaciones` y también a `FilaSimilares` (ficha de película), que usa el mismo patrón.
- La última fila de carruseles también queda tapada por las tarjetas de la grilla de abajo, porque estas son `relative` con `zIndex: 0` y vienen después en el DOM. La solución debe cubrir ese caso.

### Verificación previa recomendada

En DevTools, inspeccionar el `<ul>` de una fila y confirmar que el estilo calculado incluye `transform: translate3d(...)`.

## Decisiones

### D1. Mecanismo de la corrección

| Opción | Pros | Contras |
| --- | --- | --- |
| **A. Elevar la sección mientras se la hovea o enfoca** (`hover:z-20 focus-within:z-20` sobre el `<section>`, que ya es `relative`) | Solo clases de Tailwind, sin JS. No toca `TarjetaPelicula`. Cubre fila sobre fila y última fila sobre la grilla. Respeta el teclado vía `focus-within`. | La clase se repite en tres archivos (ya hoy están duplicados `BotonFlecha` y la lógica de Embla). El cambio de `z-index` es instantáneo, lo que no se percibe porque el panel aparece 350 ms después. |
| **B. Extraer un componente compartido** (`CarruselHorizontal` con Embla, flechas y la corrección) | Elimina la triple duplicación, que la rúbrica de calidad de código penaliza. La corrección vive en un solo lugar. | Diff grande que mezcla refactor y corrección. Riesgo de regresión en tres vistas. No fue pedido. |
| **C. Portal al `body` con posición fija** | Inmune a cualquier stacking context. | Requiere medir con `getBoundingClientRect` y reposicionar en scroll, resize y arrastre de Embla. Mucha lógica y riesgo para un problema de capas. |

**Recomendación: A.** Resuelve la causa con el menor cambio posible. B es una buena mejora pero se trata aparte, como posible mejora 6 de la serie, para no mezclar una corrección con un refactor.

### D2. Incluir `FilaSimilares`

Misma causa y mismo arreglo, una clase más. Se recomienda incluirla para no entregar la corrección a medias.

### D3. Valor del `z-index`

Los `z-index` existentes son: cabecera sticky `z-30`, riel lateral `z-40`, botón del chat `z-40` y panel del chat `z-50`. Se propone `z-20` para la sección elevada: queda por encima de las tarjetas vecinas y de la grilla, y por debajo de la cabecera, el riel y el chat. Las flechas (`z-20`) siguen funcionando porque quedan dentro del contexto de la sección.

## Diseño

| Archivo | Cambio |
| --- | --- |
| `componentes/Fila.tsx` | Agregar `hover:z-20 focus-within:z-20` al `className` del `<section>`. |
| `componentes/FilaRecomendaciones.tsx` | Igual. |
| `componentes/FilaSimilares.tsx` | Igual. |

No se modifican `TarjetaPelicula.tsx`, `Catalogo.tsx`, `index.css` ni `tailwind.config.js`.

Al aplicar un `z-index` a un elemento posicionado, la sección se convierte en un stacking context mientras está elevada. Toda la sección, con su `<ul>` transformado y el panel dentro, se pinta por encima de las secciones que siguen.

## Commit

Un solo commit, porque el cambio es indivisible.

### C1. `fix(frontend): expansión de tarjetas por encima de las filas siguientes`

- **Archivos:** `componentes/Fila.tsx`, `componentes/FilaRecomendaciones.tsx`, `componentes/FilaSimilares.tsx`.
- **Comprobación (la corre el equipo con `docker compose up --build`):**
  1. Hover sobre una tarjeta de "Recomendadas para vos": el panel con género y año queda visible por encima de la fila de Acción.
  2. Hover sobre una tarjeta de la última fila de géneros: el panel queda por encima de la grilla de "Explorar catálogo".
  3. Lo mismo entre filas de géneros consecutivas.
  4. Primera tarjeta de cada fila (`origin-left`) y tarjetas intermedias: sin diferencias respecto del comportamiento actual.
  5. Navegación con Tab: al enfocar una tarjeta, el panel también queda por encima.
  6. Ficha de película: el panel de "Películas similares" queda por encima de lo que haya debajo.
  7. Sin regresiones: las flechas siguen apareciendo y funcionando, la cabecera sticky sigue por encima al hacer scroll, y el riel lateral y el chat siguen por encima de todo.
  8. La grilla del catálogo se comporta igual que antes.

### Validación previa de Claude

`npm ci`, `tsc` y `vite build` en el entorno de Claude. Por tratarse de CSS no hay tests posibles, y no se agrega un framework de tests solo para este cambio.

## Riesgos

| Riesgo | Mitigación |
| --- | --- |
| En pantallas táctiles `hover:` se activa al tocar y queda pegado | Inofensivo: el panel solo se abre con mouse o foco, y elevar la sección sin panel no tiene efecto visible. |
| El panel de tarjetas en el borde derecho puede recortarse por el `overflow-x-clip` de la sección | Comportamiento previo e independiente de esta corrección, que no se modifica. Si se observa, se anota como mejora aparte. |
| Futuras capas con `z-index` pueden interferir | `z-20` queda documentado en este plan como el nivel de contenido elevado. |

## Criterio de salida

- Un commit en `fix/hover-tarjetas`.
- `npm run build` sin errores.
- Checklist manual completa.
- Merge a `main` con `--no-ff` o pull request.

## Cambios necesarios en otros servicios

Ninguno.

## Mejoras de la serie

1. Carrusel hero de 5 películas (plan aprobado).
2. Expansión de las tarjetas tapada en los carruseles (este plan).
3. Más carruseles de géneros (terror, drama, etc.).
4. Historial de opiniones con el título de la película en lugar del código.
5. Opciones de películas y series en el riel lateral izquierdo, bajo inicio e historial.
6. Candidata: componente compartido para los tres carruseles horizontales (opción B de D1).