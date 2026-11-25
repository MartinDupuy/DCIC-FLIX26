import useEmblaCarousel from 'embla-carousel-react';
import { useCallback, useEffect, useState } from 'react';
import { EsqueletoTarjeta } from './EsqueletoTarjeta';
import { TarjetaPelicula } from './TarjetaPelicula';
import type { PeliculaResumen } from '../tipos';

interface FilaProps {
  titulo: string;
  peliculas?: PeliculaResumen[];
  prioridad?: boolean;
  cargando?: boolean;
}

interface BotonFlechaProps {
  direccion: 'anterior' | 'siguiente';
  onClick: () => void;
}

function BotonFlecha({ direccion, onClick }: BotonFlechaProps) {
  const lado = direccion === 'anterior' ? 'left-0 bg-gradient-to-r' : 'right-0 bg-gradient-to-l';
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={direccion === 'anterior' ? 'Anteriores' : 'Siguientes'}
      className={`absolute inset-y-0 z-20 hidden w-gutter min-w-10 items-center justify-center from-bg/80 to-transparent text-fg opacity-0 transition-opacity duration-150 focus-visible:opacity-100 group-hover/fila:opacity-100 md:flex ${lado}`}
    >
      <svg
        viewBox="0 0 24 24"
        className="size-6"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.5"
        aria-hidden="true"
      >
        <path d={direccion === 'anterior' ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} />
      </svg>
    </button>
  );
}

export function Fila({ titulo, peliculas, prioridad = false, cargando = false }: FilaProps) {
  const [visorRef, api] = useEmblaCarousel({
    align: 'start',
    dragFree: true,
    containScroll: 'trimSnaps',
    slidesToScroll: 'auto',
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
    api.on('scroll', sincronizar).on('reInit', sincronizar);
    return () => {
      api.off('scroll', sincronizar).off('reInit', sincronizar);
    };
  }, [api, sincronizar]);

  if (cargando) {
    return (
      <section aria-label={titulo} className="group/fila relative overflow-x-clip py-3 hover:z-20 focus-within:z-20">
        <h2 className="mb-2 flex items-center gap-2 px-gutter text-xl font-semibold text-fg">
          <span aria-hidden="true" className="h-5 w-1 bg-accent" />
          {titulo}
        </h2>
        <div className="relative px-gutter">
          <div className="flex gap-2 overflow-hidden">
            {Array.from({ length: 6 }).map((_, i) => (
              <div
                key={i}
                className="min-w-0 shrink-0 basis-[40%] sm:basis-[28.6%] md:basis-[22.2%] lg:basis-[15.4%] xl:basis-[13.3%]"
              >
                <EsqueletoTarjeta />
              </div>
            ))}
          </div>
        </div>
      </section>
    );
  }

  if (!peliculas || peliculas.length === 0) return null;

  return (
    <section aria-label={titulo} className="group/fila relative overflow-x-clip py-3 hover:z-20 focus-within:z-20">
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
