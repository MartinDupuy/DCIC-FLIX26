import useEmblaCarousel from 'embla-carousel-react';
import React, { useCallback, useEffect, useState } from 'react';
import { useIdioma } from '../contextos/IdiomaContext';
import { EsqueletoTarjeta } from './EsqueletoTarjeta';
import { EstadoEsperaRecomendador } from './EstadoEsperaRecomendador';
import { TarjetaPelicula } from './TarjetaPelicula';
import type { RecomendacionItem } from '../tipos';

interface FilaSimilaresProps {
  similares: RecomendacionItem[];
  cargando: boolean;
  esperandoRecomendador: boolean;
  error: Error | null;
  onReintentar?: () => void;
}

interface BotonFlechaProps {
  direccion: 'anterior' | 'siguiente';
  onClick: () => void;
}

function BotonFlecha({ direccion, onClick }: BotonFlechaProps) {
  const lado =
    direccion === 'anterior'
      ? 'left-0 bg-gradient-to-r'
      : 'right-0 bg-gradient-to-l';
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

export function FilaSimilares({
  similares,
  cargando,
  esperandoRecomendador,
  error,
  onReintentar,
}: FilaSimilaresProps): React.ReactElement {
  const { t } = useIdioma();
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

  return (
    <section
      aria-label="Películas similares"
      className="group/fila relative overflow-x-clip py-6 border-t border-line/60"
    >
      <div className="mb-3 flex items-center justify-between px-gutter">
        <h2 className="flex items-center gap-2 text-xl font-semibold text-fg">
          <span aria-hidden="true" className="h-5 w-1 bg-accent" />
          {t('similares_titulo')}
        </h2>
        {!esperandoRecomendador && !cargando && !error && similares.length > 0 && (
          <span className="text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded border border-accent/40 bg-accent/10 text-accent">
            {t('similares_afinidad')}
          </span>
        )}
      </div>

      <div className="px-gutter">
        {/* 1. Estado en espera durante la curación/indexado (§7.5, Commit 11) */}
        {esperandoRecomendador ? (
          <EstadoEsperaRecomendador tituloSeccion="Películas similares" />
        ) : cargando ? (
          /* 2. Estado de carga: esqueletos */
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
            {Array.from({ length: 6 }).map((_, i) => (
              <EsqueletoTarjeta key={i} />
            ))}
          </div>
        ) : error ? (
          /* 3. Estado de error */
          <div className="rounded-md border border-line bg-surface p-5 text-center text-fg-muted">
            <p className="text-sm font-semibold text-fg">
              No se pudieron cargar las películas similares
            </p>
            <p className="mt-1 text-xs text-fg-subtle">
              {error.message || 'Error de comunicación con el recomendador.'}
            </p>
            {onReintentar && (
              <button
                type="button"
                onClick={onReintentar}
                className="mt-3 inline-flex rounded-sm bg-surface-hover px-3 py-1.5 text-xs font-semibold text-fg hover:bg-line transition-colors"
              >
                Reintentar
              </button>
            )}
          </div>
        ) : similares.length === 0 ? (
          /* 4. Estado vacío: película sin vecinas calculadas (cold start / aislada) */
          <div className="rounded-md border border-line bg-surface/50 p-6 text-center text-fg-muted">
            <p className="text-sm font-medium text-fg">
              No se encontraron películas con suficiente afinidad temática en el catálogo.
            </p>
          </div>
        ) : (
          /* 5. Carrusel de películas similares */
          <div className="relative">
            {puedeRetroceder && (
              <BotonFlecha
                direccion="anterior"
                onClick={() => api?.scrollPrev()}
              />
            )}
            <div ref={visorRef}>
              <ul className="flex touch-pan-y gap-2">
                {similares.map((item, indice) => (
                  <li
                    key={item.movie.id}
                    className="group/slide min-w-0 shrink-0 basis-[40%] sm:basis-[28.6%] md:basis-[22.2%] lg:basis-[15.4%] xl:basis-[13.3%]"
                  >
                    <TarjetaPelicula
                      pelicula={item.movie}
                      prioridad={indice < 6}
                      motivo={item.reason}
                    />
                  </li>
                ))}
              </ul>
            </div>
            {puedeAvanzar && (
              <BotonFlecha
                direccion="siguiente"
                onClick={() => api?.scrollNext()}
              />
            )}
          </div>
        )}
      </div>
    </section>
  );
}
