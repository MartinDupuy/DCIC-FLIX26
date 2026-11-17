---
name: flix-frontend-ui
description: Lenguaje visual y patrones de interacción del frontend de DCIC-Flix26 (React, Vite, TypeScript, Tailwind, Motion, Embla, Radix), con el menú de Netflix como meta de paleta, funcionalidad y fluidez. Leer antes de crear o modificar cualquier parte visual de la SPA: hero, filas y carruseles de pósters, tarjetas, menús desplegables, selector de usuario, riel de navegación, scroll infinito, banner o bloqueo por curación, esqueletos, animaciones, paleta, responsividad o la vista /audit.
---

# Frontend de DCIC-Flix26: diseño e interacción

Esta skill fija cómo se ve y cómo se siente la SPA de DCIC-Flix26. La meta es la fluidez y la sobriedad de la interfaz de Netflix: fondo casi negro, un único acento rojo, pósters protagonistas, filas que se recorren con el dedo o el mouse, y movimiento que responde siempre a una acción de la persona.

La dirección visual ya está decidida y es la de este documento. Además se exige una calidad mínima: una sola cosa memorable por pantalla, diseño responsivo, foco visible, `prefers-reduced-motion` respetado y copy claro.

## Uso obligatorio

El plan de desarrollo exige leer este archivo, y los archivos de `references/` que correspondan, antes de escribir o modificar cualquier componente visual. Quien implemente informa qué archivos leyó, y el commit solo se da por bueno si cumple el checklist del final.

## Antes de escribir código

1. Leer los archivos reales de `frontend/`: `package.json`, la hoja de estilos con Tailwind (`index.css` o la config), el router y los componentes existentes. Los snippets de `references/` son punto de partida: adaptar imports, rutas y tipos a lo que haya.
2. Confirmar las versiones instaladas de Tailwind (v3 o v4 cambian dónde viven los tokens), React (los snippets usan `inert` y `fetchPriority` de React 19) y React Router.
3. Contrastar con el contrato del gateway: los tipos de película, reseña y estado salen de las respuestas reales de `/api`, no de suposiciones.

## Qué leer según la tarea

| Tarea | Archivo |
| --- | --- |
| Colores, tipografía, espaciado, sombras, tiempos y easing, tokens de Tailwind | `references/tokens.md` |
| Hero, fila-carrusel, tarjeta con hover, menús, selector de usuario, riel de navegación, scroll infinito, banner y bloqueo por curación, esqueletos, piezas de `/audit` | `references/patrones.md` |
| Rendimiento de animación, imágenes, teclado, lectores de pantalla, contraste, `reduced-motion` | `references/rendimiento-accesibilidad.md` |

Para una pantalla nueva, leer `tokens.md` primero y luego los patrones que use. Para un ajuste puntual, basta el patrón involucrado.

## Reglas del proyecto

- **Sin marca ajena.** El look es el de Netflix; los activos no. Nada de su logo, su tipografía propietaria ni sus imágenes. El acento rojo es propio (`accent`) y el nombre en pantalla es DCIC-Flix26.
- **Tokens, no hex sueltos.** Todo color, sombra, tiempo y espaciado de página sale de los tokens (`bg-bg`, `text-fg-muted`, `bg-accent`, `px-gutter`). Así un ajuste de paleta se hace en un solo lugar.
- **Solo `transform` y `opacity` se animan.** Animar tamaño, margen o posición provoca reflow y rompe la fluidez en filas con decenas de tarjetas. Los desplegables y las expansiones se montan con posición absoluta sobre el contenido.
- **El movimiento responde a acciones.** Una única animación de entrada por pantalla (el hero). El resto: abrir, expandir, confirmar, desplazar.
- **El frontend solo habla con el gateway** (`/api`). Nunca debe aparecer en el código del navegador una URL de Mongo, de RabbitMQ ni de un proveedor de LLM, ni ninguna clave. Las llamadas de traducción y chat son a `/api` y el backend las resuelve.
- **`/audit` no se enlaza.** Ni en el riel, ni en el menú, ni en el footer, ni en un `Link` de prueba. Se llega por URL directa y se carga con `React.lazy`.
- **El estado transitorio es parte del diseño.** Mientras `/api/status` no diga `ready`, el catálogo, las carátulas, las sinopsis y las reseñas previas siguen explorables; las recomendaciones y el envío de valoraciones quedan en espera, con un mensaje que explica por qué. Al llegar `ready` se habilitan solas, sin recargar.
- **Dependencias con criterio.** Aprobadas: `motion`, `embla-carousel-react`, `@radix-ui/react-dropdown-menu` y `@radix-ui/react-popover`. Cualquier otra (íconos, tipografías autoalojadas, un `dialog`, virtualización) se propone al equipo con su justificación antes de agregarla; la rúbrica de código penaliza lo superfluo.
- **Código sin comentarios explicativos**, nombres claros en español para dominio (`Fila`, `Tarjeta`, `Hero`) y estilo homogéneo con el resto del frontend.
- **Copy en español rioplatense**, en minúsculas de oración, con verbos claros ("Ver ficha", "Enviar reseña"). Un mismo nombre para una misma acción en todo el flujo. Los errores explican qué pasó y qué hacer.

## Flujo de trabajo

1. Identificar la vista y el trabajo que cumple (explorar, decidir qué ver, valorar, auditar).
2. Elegir los patrones de `patrones.md` que la componen, en vez de inventar componentes nuevos.
3. Armar la vista con los tokens y revisar el estado transitorio: cómo se ve en `cleaning`, en `indexing` y en `ready`.
4. Pasar el checklist.

## Checklist antes de cerrar

- Se ve bien y se recorre en 360 px, 768 px y 1440 px; las filas muestran la tarjeta siguiente asomando.
- Con teclado: todo es alcanzable, el foco es visible y los menús cierran con Escape.
- Con `prefers-reduced-motion` activo no hay movimiento decorativo.
- Pósters nulos o rotos muestran el reemplazo con el título.
- Durante la curación las secciones condicionadas explican su estado y se desbloquean solas.
- Ningún color de texto pequeño usa `accent` sobre fondo oscuro (ver contrastes en `tokens.md`).
- Sin código muerto, sin comentarios genéricos, sin dependencias nuevas sin consenso.
