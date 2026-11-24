import useEmblaCarousel from 'embla-carousel-react';
import React, { useCallback, useEffect, useState } from 'react';
import { EsqueletoTarjeta } from './EsqueletoTarjeta';
import { EstadoEsperaRecomendador } from './EstadoEsperaRecomendador';
import { TarjetaPelicula } from './TarjetaPelicula';
import { useIdioma } from '../contextos/IdiomaContext';
import type { RecomendacionItem, UsuarioResumen } from '../tipos';

interface FilaRecomendacionesProps {
  recomendaciones: RecomendacionItem[];
  cargando: boolean;
  esperandoRecomendador: boolean;
  error: Error | null;
  usuarioActivo: UsuarioResumen | null;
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

export function FilaRecomendaciones({
  recomendaciones,
  cargando,
  esperandoRecomendador,
  error,
  usuarioActivo,
  onReintentar,
}: FilaRecomendacionesProps): React.ReactElement {
  const [visorRef, api] = useEmblaCarousel({
    align: 'start',
    dragFree: true,
    containScroll: 'trimSnaps',
    slidesToScroll: 'auto',
  });
  const [puedeRetroceder, setPuedeRetroceder] = useState(false);
  const [puedeAvanzar, setPuedeAvanzar] = useState(true);

  const { t } = useIdioma();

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

  // Determinar estrategia predominante (si todas son populares -> cold start)
  const esPersonalizada = recomendaciones.some(
    (r) => r.strategy === 'content' || r.strategy === 'collaborative'
  );
  const nombreUsuario = usuarioActivo?.user_name || usuarioActivo?.user_id || 'ti';

  const tituloSeccion = esPersonalizada
    ? t('rec_para_vos', { nombre: nombreUsuario })
    : t('rec_populares');

  const badgeTexto = esPersonalizada
    ? t('rec_badge_personalizado')
    : t('rec_badge_sin_historial');

  return (
    <section
      aria-label="Recomendaciones para el usuario"
      className="group/fila relative overflow-x-clip py-4 hover:z-20 focus-within:z-20"
    >
      <div className="mb-2.5 flex items-center justify-between px-gutter">
        <h2 className="flex items-center gap-2 text-xl font-semibold text-fg">
          <span aria-hidden="true" className="h-5 w-1 bg-accent" />
          {tituloSeccion}
        </h2>
        {!esperandoRecomendador && !cargando && !error && recomendaciones.length > 0 && (
          <span
            className={`text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded border ${
              esPersonalizada
                ? 'border-accent/40 bg-accent/10 text-accent'
                : 'border-line bg-surface text-fg-subtle'
            }`}
          >
            {badgeTexto}
          </span>
        )}
      </div>

      <div className="px-gutter">
        {/* 1. Estado de espera: recomendador aún no listo durante curación */}
        {esperandoRecomendador ? (
          <EstadoEsperaRecomendador tituloSeccion={t('rec_para_ti_generico')} />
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
              {t('rec_error_titulo')}
            </p>
            <p className="mt-1 text-xs text-fg-subtle">
              {error.message || 'Error de conexión con el servicio.'}
            </p>
            {onReintentar && (
              <button
                type="button"
                onClick={onReintentar}
                className="mt-3 inline-flex rounded-sm bg-surface-hover px-3 py-1.5 text-xs font-semibold text-fg hover:bg-line transition-colors"
              >
                {t('rec_reintentar')}
              </button>
            )}
          </div>
        ) : recomendaciones.length === 0 ? (
          /* 4. Estado vacío */
          <div className="rounded-md border border-line bg-surface p-6 text-center text-fg-muted">
            <p className="text-sm font-semibold text-fg">
              No hay recomendaciones disponibles por el momento
            </p>
          </div>
        ) : (
          /* 5. Carrusel de recomendaciones exitoso */
          <div className="relative">
            {puedeRetroceder && (
              <BotonFlecha
                direccion="anterior"
                onClick={() => api?.scrollPrev()}
              />
            )}
            <div ref={visorRef}>
              <ul className="flex touch-pan-y gap-2">
                {recomendaciones.map((item, indice) => (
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
