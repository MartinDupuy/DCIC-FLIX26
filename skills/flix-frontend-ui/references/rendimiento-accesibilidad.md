# Rendimiento y accesibilidad

Contenido: animación, imágenes y datos, teclado, lectores de pantalla, movimiento reducido, contraste y táctil, verificación.

## Animación

- Animar solo `transform` y `opacity`. Un `width`, `height`, `top` o `margin` animado recalcula el layout de toda la fila.
- Las capas que flotan (tarjeta expandida, menús, banner) usan posición absoluta o portales: no empujan contenido.
- `will-change` no se agrega por defecto; solo si una animación medida lo necesita, y se retira al terminar.
- El desenfoque (`blur`) del hero se aplica a una imagen estática. No se anima ni se aplica a elementos que se desplazan.
- Un solo `MotionConfig` en la raíz con `reducedMotion="user"` hace que Motion respete la preferencia del sistema en todos los componentes.

## Imágenes y datos

- Todo póster pasa por `Poster`: dimensiones y proporción declaradas (sin saltos de layout), `loading="lazy"` y `decoding="async"`; `eager` y `fetchPriority="high"` solo para el hero y la primera fila.
- Pósters nulos o rotos se reemplazan con el título; nunca se deja un ícono de imagen rota.
- Las listas largas se paginan contra el gateway. Nada renderiza las ~20.000 películas ni las ~61.000 reseñas juntas.
- Las filas en carga muestran esqueletos con la misma altura que las tarjetas finales.
- Las consultas se cachean con TanStack Query; el polling de `/api/status` se detiene (o se espacia) cuando la fase es `ready`.

## Teclado y foco

- Todo lo interactivo se alcanza con Tab y se activa con Enter o Espacio. El orden del DOM sigue el orden visual.
- Foco visible en todos los controles: `focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg`. No se quita el `outline` sin reemplazo.
- Los menús y el selector de usuario se construyen sobre Radix, que ya resuelve foco atrapado, flechas, búsqueda por letra y Escape. No reimplementar esa lógica.
- La tarjeta se expande también con el foco, para que el teclado vea lo mismo que el mouse.

## Lectores de pantalla

- Cada fila es una `section` con `aria-label` igual a su título. Las flechas tienen `aria-label`.
- Los pósters llevan `alt` con el título de la película; las imágenes decorativas (ambiente del hero) usan `alt=""` y `aria-hidden`.
- El banner de curación es `role="status"` con `aria-live="polite"`, y la barra, `role="progressbar"` con sus valores.
- Las secciones condicionadas en espera quedan `inert` y `aria-hidden`; el mensaje que explica el estado sí es legible.
- Los íconos que son el único contenido de un control llevan `aria-label` en el control; los íconos decorativos, `aria-hidden`.

## Movimiento reducido

- Con `prefers-reduced-motion`: sin entrada del hero, sin resorte en la tarjeta (queda el cambio instantáneo), menús sin `animate-menu-in` (clase `motion-reduce:animate-none`) y esqueletos sin brillo.
- El desplazamiento de las filas por arrastre o flechas se mantiene: es una acción directa de la persona, no movimiento decorativo.

## Contraste y táctil

- Texto pequeño sobre `bg` o `surface`: `fg`, `fg-muted` o `fg-subtle` (todos superan 4,5:1). El rojo de relleno lleva texto blanco; el texto rojo pequeño usa `accent-fg`.
- Los objetivos táctiles miden al menos 40 px (`size-10`); en filas, la tarjeta completa es el objetivo.
- Sin hover como única vía: todo lo que el hover revela tiene equivalente en foco y en táctil (la ficha se abre al tocar).

## Verificación

- Revisar a 360, 768 y 1440 px, y la fila con la tarjeta siguiente asomando.
- Recorrer la pantalla solo con teclado, y con `prefers-reduced-motion` activado desde las herramientas del navegador.
- Pasar el panel de rendimiento del navegador mientras se arrastra una fila: sin tareas largas de layout.
- Revisar el bundle del frontend: no debe contener claves ni URLs de servicios internos.
