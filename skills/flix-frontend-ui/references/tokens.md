# Tokens de diseño

Contenido: paleta, contrastes, tipografía, espaciado y forma, sombras, movimiento, utilidades globales.

Los valores salen de la captura de referencia y de las proporciones habituales de la interfaz oscura de Netflix; son una propuesta y se ajustan contra la hoja de estilos real del frontend antes de fijarlos. Los nombres son los que importan: el código de los componentes usa siempre los nombres semánticos.

## Paleta

| Token | Valor | Uso |
| --- | --- | --- |
| `bg` | `#141414` | fondo de página y punto final de los degradados |
| `surface` | `#1f1f1f` | menús, paneles, tarjetas en reposo |
| `surface-hover` | `#2f2f2f` | elemento enfocado, tarjeta expandida, ítem resaltado |
| `line` | `rgb(255 255 255 / 0.12)` | bordes y separadores |
| `fg` | `#ffffff` | texto principal |
| `fg-muted` | `#b3b3b3` | metadatos, sinopsis secundaria |
| `fg-subtle` | `#8c8c8c` | texto auxiliar, placeholders |
| `accent` | `#e11d2a` | relleno de insignias, botón primario destacado, marcador de fila, barra de progreso |
| `accent-hover` | `#f2343f` | estado hover del relleno de acento |
| `accent-fg` | `#ff4d58` | texto o ícono pequeño en rojo sobre fondo oscuro |
| `ok` | `#46d369` | confirmaciones y el "después" en comparativas |

Contrastes medidos sobre `bg` (`#141414`):

| Combinación | Ratio | Conclusión |
| --- | :-: | --- |
| `fg` | 18.4 | cualquier tamaño |
| `fg-muted` | 8.8 | cualquier tamaño |
| `fg-subtle` | 5.5 (4.9 sobre `surface`) | cualquier tamaño |
| `accent` como texto | 3.9 | solo texto grande; para texto pequeño usar `accent-fg` (5.7) |
| `fg` sobre relleno `accent` | 4.8 | correcto para insignias y botones con texto blanco |

Regla de uso: el rojo es un relleno con texto blanco o un marcador gráfico, y aparece pocas veces por pantalla (marcador de fila, insignia, progreso). El botón primario de acción sobre el hero es blanco con texto oscuro, no rojo.

## Tipografía

- Familia única sans-serif geométrica. Propuesta: Inter variable, autoalojada con `@fontsource-variable/inter` (requiere consenso por ser una dependencia nueva); sin ella, la pila del sistema ya cumple.
- Pila: `"Inter Variable", ui-sans-serif, system-ui, sans-serif`.

| Rol | Tamaño | Peso | Notas |
| --- | --- | --- | --- |
| Título del hero | `clamp(2.25rem, 6vw, 4.5rem)` | 800 | `leading-none`, `tracking-tight` |
| Título de fila | `1.25rem` | 600 | |
| Título de ficha | `clamp(1.75rem, 4vw, 3rem)` | 700 | |
| Cuerpo | `1rem` | 400 | líneas de menos de 70 caracteres (`max-w-prose` o `max-w-xl`) |
| Metadatos | `0.875rem` | 500 | `text-fg-muted` |
| Insignias | `0.75rem` | 700 | sin mayúsculas forzadas |

## Espaciado y forma

- **Gutter de página:** `clamp(1rem, 4vw, 3.5rem)`, token `gutter`. Los títulos y el inicio de las filas se alinean a él; los carruseles dejan que las tarjetas sangren hasta el borde de la pantalla.
- **Separación entre tarjetas:** `gap-2` (0,5 rem). Entre filas: `py-3`.
- **Radios:** pósters y tarjetas `rounded-sm` (2 px); menús y paneles `rounded-md` (6 px); botones `rounded-sm`. Un radio pequeño y parejo es parte del carácter.
- **Proporciones:** póster 2:3 en filas, grilla y reemplazo; el hero ocupa `min-h-[70svh]`.

## Sombras y elevación

Una sola sombra, la de lo que flota sobre el contenido (tarjeta expandida, menús): `0 14px 28px rgb(0 0 0 / 0.6)`. Las tarjetas en reposo no llevan sombra; la jerarquía la da el color de superficie.

## Movimiento

| Token | Valor | Uso |
| --- | --- | --- |
| duración corta | 150 ms | menús, opacidades, hover de botones |
| duración media | 250 ms | transiciones de superficie, banner |
| duración larga | 500 ms | entrada del hero |
| easing | `cubic-bezier(0.4, 0, 0.2, 1)` | transiciones CSS |
| resorte | `stiffness 320, damping 30` | expansión de tarjeta (Motion) |
| retardo de expansión | 350 ms | evita expandir al pasar el mouse de largo |

## Hoja de estilos (Tailwind v4)

Si el proyecto usa v4, los tokens viven en `@theme` y generan las clases (`bg-bg`, `text-fg-muted`, `px-gutter`, `shadow-card`, `animate-menu-in`). Si usa v3, se declaran los mismos nombres en `theme.extend` de la config.

```css
@import "tailwindcss";

@theme {
  --color-bg: #141414;
  --color-surface: #1f1f1f;
  --color-surface-hover: #2f2f2f;
  --color-line: rgb(255 255 255 / 0.12);
  --color-fg: #ffffff;
  --color-fg-muted: #b3b3b3;
  --color-fg-subtle: #8c8c8c;
  --color-accent: #e11d2a;
  --color-accent-hover: #f2343f;
  --color-accent-fg: #ff4d58;
  --color-ok: #46d369;

  --font-sans: "Inter Variable", ui-sans-serif, system-ui, sans-serif;

  --spacing-gutter: clamp(1rem, 4vw, 3.5rem);

  --shadow-card: 0 14px 28px rgb(0 0 0 / 0.6);

  --ease-suave: cubic-bezier(0.4, 0, 0.2, 1);

  --animate-menu-in: menu-in 150ms var(--ease-suave);

  @keyframes menu-in {
    from {
      opacity: 0;
      transform: translateY(-4px) scale(0.98);
    }
    to {
      opacity: 1;
      transform: none;
    }
  }
}

@layer base {
  html {
    background-color: var(--color-bg);
    color: var(--color-fg);
    color-scheme: dark;
  }

  body {
    font-family: var(--font-sans);
    overflow-x: clip;
  }
}

.esqueleto {
  position: relative;
  overflow: hidden;
  background: var(--color-surface);
}

.esqueleto::after {
  content: "";
  position: absolute;
  inset: 0;
  transform: translateX(-100%);
  background: linear-gradient(90deg, transparent, rgb(255 255 255 / 0.06), transparent);
  animation: esqueleto 1.4s infinite;
}

@keyframes esqueleto {
  to {
    transform: translateX(100%);
  }
}

@media (prefers-reduced-motion: reduce) {
  .esqueleto::after {
    animation: none;
  }
}
```

El esqueleto anima solo `transform`, igual que el resto. Las filas en carga muestran entre 6 y 8 tarjetas `esqueleto` con `aspect-[2/3]`, para que la altura de la fila no cambie cuando llegan los datos.
