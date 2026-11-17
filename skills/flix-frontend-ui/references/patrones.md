# Patrones de interfaz

Contenido:
1. Tipos de apoyo
2. Póster con reemplazo
3. Hero
4. Fila-carrusel (scroll horizontal)
5. Tarjeta con expansión al hover
6. Menú desplegable de géneros
7. Selector de usuario
8. Riel de navegación
9. Scroll infinito en la grilla
10. Estado transitorio: banner y secciones condicionadas
11. Piezas para `/audit`

Los bloques de código son plantillas: copiar, adaptar imports, rutas y tipos al frontend real, y mantener los nombres de los tokens. Los íconos van como SVG en línea hasta que el equipo apruebe una librería. Suponen React 19, Motion (`motion/react`), Embla v8, Radix y React Router 7.

## 1. Tipos de apoyo

Reflejan lo mínimo que usan los componentes. Reemplazarlos por los tipos reales del contrato del gateway.

```ts tipos.ts
export interface Pelicula {
  id: string;
  title: string;
  year: number | null;
  genres: string[];
  poster: string | null;
  plot: string | null;
  rated?: string | null;
}

export interface Usuario {
  id: string;
  nombre: string;
}

export type Fase = "cleaning" | "indexing" | "ready";
```

## 2. Póster con reemplazo

Todo póster pasa por este componente: maneja valor nulo y URL rota, y reserva el espacio con la proporción 2:3 para que la página no salte al cargar. Solo la primera fila y el hero usan `prioridad`.

```tsx Poster.tsx
import { useState } from "react";

interface PosterProps {
  src: string | null;
  titulo: string;
  prioridad?: boolean;
  className?: string;
}

export function Poster({ src, titulo, prioridad = false, className = "" }: PosterProps) {
  const [fallo, setFallo] = useState(false);

  if (!src || fallo) {
    return (
      <div
        role="img"
        aria-label={titulo}
        className={`flex aspect-[2/3] w-full items-center justify-center bg-surface-hover p-3 text-center text-sm font-semibold text-fg-muted ${className}`}
      >
        {titulo}
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={titulo}
      width={300}
      height={450}
      loading={prioridad ? "eager" : "lazy"}
      decoding="async"
      fetchPriority={prioridad ? "high" : "auto"}
      onError={() => setFallo(true)}
      className={`aspect-[2/3] w-full object-cover ${className}`}
    />
  );
}
```

## 3. Hero

El dataset trae pósters verticales, sin fondos horizontales. Por eso el hero combina una copia del póster desenfocada y ampliada como ambiente, el póster nítido a la derecha, y dos degradados hacia `bg` (izquierda y abajo) que dejan legible el texto. Es la única animación de entrada de la pantalla.

```tsx Hero.tsx
import { motion } from "motion/react";
import { Link } from "react-router-dom";
import type { Pelicula } from "./tipos";

interface HeroProps {
  pelicula: Pelicula;
}

export function Hero({ pelicula }: HeroProps) {
  return (
    <header className="relative isolate flex min-h-[70svh] items-end overflow-hidden">
      {pelicula.poster && (
        <>
          <img
            src={pelicula.poster}
            alt=""
            aria-hidden="true"
            fetchPriority="high"
            decoding="async"
            className="absolute inset-0 -z-30 h-full w-full scale-125 object-cover object-top blur-2xl"
          />
          <img
            src={pelicula.poster}
            alt=""
            aria-hidden="true"
            decoding="async"
            className="absolute right-[8%] top-[8%] -z-20 hidden aspect-[2/3] h-[78%] rounded-sm object-cover shadow-card md:block"
          />
        </>
      )}
      <div className="absolute inset-0 -z-10 bg-gradient-to-r from-bg via-bg/70 to-transparent" />
      <div className="absolute inset-0 -z-10 bg-gradient-to-t from-bg via-transparent to-transparent" />

      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: [0.4, 0, 0.2, 1] }}
        className="w-full max-w-xl px-gutter pb-16 pt-32"
      >
        <h1 className="text-[clamp(2.25rem,6vw,4.5rem)] font-extrabold leading-none tracking-tight text-fg">
          {pelicula.title}
        </h1>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-medium text-fg-muted">
          {pelicula.year && <span>{pelicula.year}</span>}
          {pelicula.genres.length > 0 && <span>{pelicula.genres.slice(0, 3).join(", ")}</span>}
          {pelicula.rated && (
            <span className="rounded-sm border border-line px-1.5 py-0.5 text-xs font-bold text-fg">
              {pelicula.rated}
            </span>
          )}
        </div>
        {pelicula.plot && <p className="mt-4 line-clamp-3 text-base text-fg">{pelicula.plot}</p>}
        <Link
          to={`/pelicula/${pelicula.id}`}
          className="mt-6 inline-flex rounded-sm bg-fg px-6 py-2.5 text-base font-semibold text-bg transition-colors duration-150 hover:bg-fg/80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
        >
          Ver ficha
        </Link>
      </motion.div>
    </header>
  );
}
```

## 4. Fila-carrusel (scroll horizontal)

Cómo logra la sensación de Netflix:
- La fila arrastra con el dedo o el mouse (`dragFree`) y las flechas avanzan una pantalla (`slidesToScroll: "auto"`).
- Cada tarjeta ocupa `100 / (N + 0.5)` por ciento del ancho, de modo que siempre asoma media tarjeta y se entiende que hay más.
- El visor no recorta (sin `overflow-hidden`): las tarjetas sangran hasta el borde de la pantalla y el recorte lo hace `overflow-x-clip` en la sección, que no fuerza `overflow-y` y deja salir a la tarjeta expandida.
- Las flechas viven en el gutter y aparecen al pasar por la fila; en táctil no se muestran.

```tsx Fila.tsx
import useEmblaCarousel from "embla-carousel-react";
import { useCallback, useEffect, useState } from "react";
import { TarjetaPelicula } from "./TarjetaPelicula";
import type { Pelicula } from "./tipos";

interface FilaProps {
  titulo: string;
  peliculas: Pelicula[];
  prioridad?: boolean;
}

interface BotonFlechaProps {
  direccion: "anterior" | "siguiente";
  onClick: () => void;
}

function BotonFlecha({ direccion, onClick }: BotonFlechaProps) {
  const lado = direccion === "anterior" ? "left-0 bg-gradient-to-r" : "right-0 bg-gradient-to-l";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={direccion === "anterior" ? "Anteriores" : "Siguientes"}
      className={`absolute inset-y-0 z-20 hidden w-gutter min-w-10 items-center justify-center from-bg/80 to-transparent text-fg opacity-0 transition-opacity duration-150 focus-visible:opacity-100 group-hover/fila:opacity-100 md:flex ${lado}`}
    >
      <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
        <path d={direccion === "anterior" ? "M15 5l-7 7 7 7" : "M9 5l7 7-7 7"} />
      </svg>
    </button>
  );
}

export function Fila({ titulo, peliculas, prioridad = false }: FilaProps) {
  const [visorRef, api] = useEmblaCarousel({
    align: "start",
    dragFree: true,
    containScroll: "trimSnaps",
    slidesToScroll: "auto",
  });
  const [puedeRetroceder, setPuedeRetroceder] = useState(false);
  const [puedeAvanzar, setPuedeAvanzar] = useState(true);

  const sincronizar = useCallback(() => {
    if (!api) return;
    setPuedeRetroceder(api.canScrollPrev());
    setPuedeAvanzar(api.canScrollNext());
  }, [api]);

  useEffect(() => {
    if (!api) return;
    sincronizar();
    api.on("scroll", sincronizar).on("reInit", sincronizar);
    return () => {
      api.off("scroll", sincronizar).off("reInit", sincronizar);
    };
  }, [api, sincronizar]);

  return (
    <section aria-label={titulo} className="group/fila relative overflow-x-clip py-3">
      <h2 className="mb-2 flex items-center gap-2 px-gutter text-xl font-semibold text-fg">
        <span aria-hidden="true" className="h-5 w-1 bg-accent" />
        {titulo}
      </h2>
      <div className="relative px-gutter">
        {puedeRetroceder && <BotonFlecha direccion="anterior" onClick={() => api?.scrollPrev()} />}
        <div ref={visorRef}>
          <ul className="flex touch-pan-y gap-2">
            {peliculas.map((pelicula, indice) => (
              <li
                key={pelicula.id}
                className="group/slide min-w-0 shrink-0 basis-[40%] sm:basis-[28.6%] md:basis-[22.2%] lg:basis-[15.4%] xl:basis-[13.3%]"
              >
                <TarjetaPelicula pelicula={pelicula} prioridad={prioridad && indice < 6} />
              </li>
            ))}
          </ul>
        </div>
        {puedeAvanzar && <BotonFlecha direccion="siguiente" onClick={() => api?.scrollNext()} />}
      </div>
    </section>
  );
}
```

## 5. Tarjeta con expansión al hover

- Con mouse: tras 350 ms de permanencia la tarjeta crece (resorte de Motion) y muestra debajo un panel con metadatos y la acción. El panel va en posición absoluta, así que no empuja nada.
- Con teclado: el foco expande de inmediato.
- En táctil: no hay hover; tocar el póster abre la ficha.
- La primera tarjeta de la fila crece hacia la derecha (`origin-left`) para no salirse de pantalla.

```tsx TarjetaPelicula.tsx
import { AnimatePresence, motion } from "motion/react";
import { useRef, useState, type FocusEvent, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import { Poster } from "./Poster";
import type { Pelicula } from "./tipos";

interface TarjetaPeliculaProps {
  pelicula: Pelicula;
  prioridad?: boolean;
}

export function TarjetaPelicula({ pelicula, prioridad = false }: TarjetaPeliculaProps) {
  const [activa, setActiva] = useState(false);
  const temporizador = useRef<number | undefined>(undefined);

  const entrar = (evento: PointerEvent) => {
    if (evento.pointerType !== "mouse") return;
    temporizador.current = window.setTimeout(() => setActiva(true), 350);
  };

  const salir = () => {
    window.clearTimeout(temporizador.current);
    setActiva(false);
  };

  const perderFoco = (evento: FocusEvent<HTMLElement>) => {
    if (!evento.currentTarget.contains(evento.relatedTarget)) salir();
  };

  return (
    <motion.article
      onPointerEnter={entrar}
      onPointerLeave={salir}
      onFocus={() => setActiva(true)}
      onBlur={perderFoco}
      animate={{ scale: activa ? 1.28 : 1 }}
      transition={{ type: "spring", stiffness: 320, damping: 30 }}
      style={{ zIndex: activa ? 30 : 0 }}
      className="relative origin-center group-first/slide:origin-left"
    >
      <Link
        to={`/pelicula/${pelicula.id}`}
        className="block overflow-hidden rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
      >
        <Poster src={pelicula.poster} titulo={pelicula.title} prioridad={prioridad} />
      </Link>
      <AnimatePresence>
        {activa && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="absolute inset-x-0 top-full rounded-b-sm bg-surface-hover p-3 shadow-card"
          >
            <p className="truncate text-sm font-semibold text-fg">{pelicula.title}</p>
            <p className="mt-1 truncate text-xs text-fg-muted">
              {[pelicula.year, pelicula.genres.slice(0, 2).join(", ")].filter(Boolean).join(" | ")}
            </p>
            <Link
              to={`/pelicula/${pelicula.id}`}
              className="mt-3 inline-flex rounded-sm bg-fg px-3 py-1.5 text-xs font-semibold text-bg transition-colors duration-150 hover:bg-fg/80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
            >
              Ver ficha
            </Link>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.article>
  );
}
```

## 6. Menú desplegable de géneros

Radix aporta foco, navegación con flechas, búsqueda por letra, Escape y ARIA. Lo propio es el aspecto y la entrada (`animate-menu-in`, que se apaga con `motion-reduce`). El menú es un grupo de opciones excluyentes con "Todos los géneros" como valor vacío.

```tsx MenuGeneros.tsx
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";

interface MenuGenerosProps {
  generos: string[];
  seleccionado: string | null;
  onSeleccionar: (genero: string | null) => void;
}

const itemClase =
  "flex cursor-pointer items-center justify-between gap-6 rounded-sm px-3 py-2 text-sm text-fg-muted outline-none data-[highlighted]:bg-surface-hover data-[highlighted]:text-fg data-[state=checked]:font-semibold data-[state=checked]:text-fg";

export function MenuGeneros({ generos, seleccionado, onSeleccionar }: MenuGenerosProps) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger className="inline-flex items-center gap-2 rounded-sm border border-line bg-surface px-3 py-2 text-sm font-medium text-fg transition-colors duration-150 hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg data-[state=open]:bg-surface-hover">
        {seleccionado ?? "Todos los géneros"}
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
          <path d="M6 9l6 6 6-6" />
        </svg>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={8}
          className="z-50 max-h-80 min-w-52 animate-menu-in overflow-y-auto rounded-md border border-line bg-surface p-1 shadow-card motion-reduce:animate-none"
        >
          <DropdownMenu.RadioGroup
            value={seleccionado ?? ""}
            onValueChange={(valor) => onSeleccionar(valor === "" ? null : valor)}
          >
            <DropdownMenu.RadioItem value="" className={itemClase}>
              Todos los géneros
              <DropdownMenu.ItemIndicator>
                <span aria-hidden="true" className="size-1.5 rounded-full bg-accent" />
              </DropdownMenu.ItemIndicator>
            </DropdownMenu.RadioItem>
            {generos.map((genero) => (
              <DropdownMenu.RadioItem key={genero} value={genero} className={itemClase}>
                {genero}
                <DropdownMenu.ItemIndicator>
                  <span aria-hidden="true" className="size-1.5 rounded-full bg-accent" />
                </DropdownMenu.ItemIndicator>
              </DropdownMenu.RadioItem>
            ))}
          </DropdownMenu.RadioGroup>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
```

## 7. Selector de usuario

Con 2.000 usuarios (`usr_0001` a `usr_2000`) un menú plano es inmanejable: es un combobox con búsqueda. El componente no filtra: avisa el texto con `onBuscar` y muestra lo que el padre le pasa (el padre consulta al gateway y limita a unas decenas de resultados, por ejemplo con TanStack Query). Flechas y Enter eligen; Radix Popover resuelve apertura, foco y Escape.

```tsx SelectorUsuario.tsx
import * as Popover from "@radix-ui/react-popover";
import { useEffect, useId, useState, type KeyboardEvent } from "react";
import type { Usuario } from "./tipos";

interface SelectorUsuarioProps {
  usuarios: Usuario[];
  activo: Usuario | null;
  onBuscar: (texto: string) => void;
  onElegir: (usuario: Usuario) => void;
}

export function SelectorUsuario({ usuarios, activo, onBuscar, onElegir }: SelectorUsuarioProps) {
  const [abierto, setAbierto] = useState(false);
  const [indice, setIndice] = useState(0);
  const base = useId();

  useEffect(() => {
    document.getElementById(`${base}-${indice}`)?.scrollIntoView({ block: "nearest" });
  }, [base, indice]);

  const elegir = (usuario: Usuario) => {
    onElegir(usuario);
    setAbierto(false);
  };

  const manejarTeclas = (evento: KeyboardEvent<HTMLInputElement>) => {
    if (evento.key === "ArrowDown") {
      evento.preventDefault();
      setIndice((actual) => Math.min(actual + 1, usuarios.length - 1));
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault();
      setIndice((actual) => Math.max(actual - 1, 0));
    } else if (evento.key === "Enter" && usuarios[indice]) {
      evento.preventDefault();
      elegir(usuarios[indice]);
    }
  };

  return (
    <Popover.Root open={abierto} onOpenChange={setAbierto}>
      <Popover.Trigger className="inline-flex items-center gap-2 rounded-sm border border-line bg-surface px-3 py-2 text-sm font-medium text-fg transition-colors duration-150 hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg data-[state=open]:bg-surface-hover">
        {activo ? `${activo.nombre} (${activo.id})` : "Elegir usuario"}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={8}
          className="z-50 w-72 animate-menu-in rounded-md border border-line bg-surface p-2 shadow-card motion-reduce:animate-none"
        >
          <input
            type="search"
            role="combobox"
            aria-expanded="true"
            aria-controls={base}
            aria-activedescendant={usuarios[indice] ? `${base}-${indice}` : undefined}
            aria-label="Buscar usuario por nombre o código"
            placeholder="Buscar usuario"
            onChange={(evento) => {
              setIndice(0);
              onBuscar(evento.target.value);
            }}
            onKeyDown={manejarTeclas}
            className="w-full rounded-sm bg-surface-hover px-3 py-2 text-sm text-fg placeholder:text-fg-subtle focus-visible:outline-2 focus-visible:outline-fg"
          />
          <ul id={base} role="listbox" aria-label="Usuarios" className="mt-2 max-h-64 overflow-y-auto">
            {usuarios.length === 0 && <li className="px-3 py-2 text-sm text-fg-subtle">Sin resultados</li>}
            {usuarios.map((usuario, posicion) => (
              <li
                key={usuario.id}
                id={`${base}-${posicion}`}
                role="option"
                aria-selected={usuario.id === activo?.id}
                onPointerMove={() => setIndice(posicion)}
                onClick={() => elegir(usuario)}
                className={`flex cursor-pointer justify-between gap-4 rounded-sm px-3 py-2 text-sm ${
                  posicion === indice ? "bg-surface-hover text-fg" : "text-fg-muted"
                } ${usuario.id === activo?.id ? "font-semibold" : ""}`}
              >
                <span className="truncate">{usuario.nombre}</span>
                <span className="text-fg-subtle">{usuario.id}</span>
              </li>
            ))}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
```

## 8. Riel de navegación

Barra vertical fija de solo íconos, como la de la referencia, con indicador rojo en la sección activa. En pantallas menores a `md` se convierte en barra inferior (misma lista de ítems, `fixed inset-x-0 bottom-0`, `flex-row`), y el contenido reserva su espacio con `md:pl-16` y `pb-16 md:pb-0`. Los ítems son solo secciones públicas: la lista nunca incluye `/audit`.

```tsx RielNavegacion.tsx
import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";

export interface ItemRiel {
  a: string;
  etiqueta: string;
  icono: ReactNode;
}

interface RielNavegacionProps {
  items: ItemRiel[];
}

export function RielNavegacion({ items }: RielNavegacionProps) {
  return (
    <nav
      aria-label="Principal"
      className="fixed inset-y-0 left-0 z-40 hidden w-16 flex-col items-center justify-center gap-3 bg-gradient-to-r from-bg to-transparent md:flex"
    >
      {items.map((item) => (
        <NavLink
          key={item.a}
          to={item.a}
          end={item.a === "/"}
          aria-label={item.etiqueta}
          title={item.etiqueta}
          className={({ isActive }) =>
            `relative grid size-10 place-items-center rounded-md transition-colors duration-150 hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg ${
              isActive
                ? "text-fg after:absolute after:inset-x-2 after:-bottom-1 after:h-0.5 after:bg-accent"
                : "text-fg-muted"
            }`
          }
        >
          {item.icono}
        </NavLink>
      ))}
    </nav>
  );
}
```

## 9. Scroll infinito en la grilla

El catálogo ronda las 20.000 películas: nunca se renderiza completo. La grilla pagina contra el gateway (`useInfiniteQuery`) y un centinela al final pide la página siguiente 600 px antes de llegar. Si la lista visible crece mucho, la virtualización se propone al equipo como dependencia nueva.

```tsx useCentinela.ts
import { useEffect, useRef } from "react";

export function useCentinela(alVer: () => void, habilitado: boolean) {
  const referencia = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const nodo = referencia.current;
    if (!nodo || !habilitado) return;
    const observador = new IntersectionObserver(
      ([entrada]) => {
        if (entrada?.isIntersecting) alVer();
      },
      { rootMargin: "600px" },
    );
    observador.observe(nodo);
    return () => observador.disconnect();
  }, [alVer, habilitado]);

  return referencia;
}
```

Uso: `const centinela = useCentinela(fetchNextPage, hasNextPage && !isFetchingNextPage)` y `<div ref={centinela} aria-hidden="true" />` después de la grilla, con esqueletos mientras `isFetchingNextPage`.

## 10. Estado transitorio: banner y secciones condicionadas

`fase` y `progreso` salen de `/api/status` (polling existente). El banner informa y desaparece solo al llegar `ready`; las secciones condicionadas (recomendaciones, formulario de valoración) se muestran atenuadas, inertes e inaccesibles para lectores mientras tanto, con un mensaje que dice qué falta. El catálogo, las sinopsis y las reseñas previas no se envuelven nunca en este componente.

```tsx BannerCuracion.tsx
import { AnimatePresence, motion } from "motion/react";
import type { Fase } from "./tipos";

interface BannerCuracionProps {
  fase: Fase;
  progreso: number;
}

const MENSAJES: Record<Exclude<Fase, "ready">, string> = {
  cleaning: "Estamos curando el catálogo. Podés explorarlo, pero las recomendaciones y las valoraciones se habilitan al terminar.",
  indexing: "Catálogo curado. Estamos preparando las recomendaciones.",
};

export function BannerCuracion({ fase, progreso }: BannerCuracionProps) {
  return (
    <AnimatePresence>
      {fase !== "ready" && (
        <motion.div
          role="status"
          aria-live="polite"
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25 }}
          className="bg-surface px-gutter py-3"
        >
          <p className="text-sm text-fg">{MENSAJES[fase]}</p>
          <div
            role="progressbar"
            aria-label="Progreso de la curación"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progreso}
            className="mt-2 h-1 overflow-hidden rounded-full bg-line"
          >
            <motion.div
              className="h-full origin-left bg-accent"
              initial={false}
              animate={{ scaleX: progreso / 100 }}
              transition={{ duration: 0.4 }}
            />
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
```

```tsx SeccionCondicionada.tsx
import type { ReactNode } from "react";

interface SeccionCondicionadaProps {
  habilitada: boolean;
  mensaje: string;
  children: ReactNode;
}

export function SeccionCondicionada({ habilitada, mensaje, children }: SeccionCondicionadaProps) {
  return (
    <div className="relative">
      <div
        inert={!habilitada}
        aria-hidden={!habilitada}
        className={habilitada ? "" : "pointer-events-none select-none opacity-40 transition-opacity duration-300"}
      >
        {children}
      </div>
      {!habilitada && (
        <p className="absolute inset-0 flex items-center justify-center px-gutter text-center text-sm font-medium text-fg">
          {mensaje}
        </p>
      )}
    </div>
  );
}
```

Mensajes sugeridos: recomendaciones, "Las recomendaciones se activan cuando termina la curación."; valoraciones, "Podés enviar tu reseña cuando termine la curación del catálogo."

## 11. Piezas para `/audit`

El diseño completo de la vista es una decisión del equipo (etapa de estado y auditoría). Las piezas de apoyo, para mantener el mismo lenguaje:
- **Tablero macro:** una cuadrícula de contadores (`text-3xl font-bold text-fg` con la etiqueta en `text-fg-muted`), uno por tipo de anomalía, que filtran el detalle al hacer clic.
- **Detalle paginado:** filas expandibles con `<details>`/`<summary>` nativos, que ya resuelven teclado y lectores sin dependencias.
- **Comparativa antes/después:** dos columnas con el registro original y el saneado; el "antes" con fondo `accent/10` y el "después" con `ok/10`. Para imputaciones del LLM, la justificación va debajo, y el método (`llm` o `fallback`) como insignia.

```tsx ComparativaAntesDespues.tsx
interface ComparativaAntesDespuesProps {
  antes: unknown;
  despues: unknown;
}

export function ComparativaAntesDespues({ antes, despues }: ComparativaAntesDespuesProps) {
  return (
    <div className="grid gap-2 md:grid-cols-2">
      <section aria-label="Antes">
        <h4 className="mb-1 text-sm font-semibold text-fg">Antes</h4>
        <pre className="overflow-x-auto rounded-sm bg-accent/10 p-3 text-xs text-fg">
          {JSON.stringify(antes, null, 2)}
        </pre>
      </section>
      <section aria-label="Después">
        <h4 className="mb-1 text-sm font-semibold text-fg">Después</h4>
        <pre className="overflow-x-auto rounded-sm bg-ok/10 p-3 text-xs text-fg">
          {JSON.stringify(despues, null, 2)}
        </pre>
      </section>
    </div>
  );
}
```
