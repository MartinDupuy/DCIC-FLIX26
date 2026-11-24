import { AnimatePresence, motion } from 'motion/react';
import { useRef, useState, type FocusEvent, type PointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { Poster } from './Poster';
import type { MotivoRecomendacion, PeliculaResumen } from '../tipos';

interface TarjetaPeliculaProps {
  pelicula: PeliculaResumen;
  prioridad?: boolean;
  motivo?: MotivoRecomendacion;
}

export function TarjetaPelicula({
  pelicula,
  prioridad = false,
  motivo,
}: TarjetaPeliculaProps) {
  const [activa, setActiva] = useState(false);
  const temporizador = useRef<number | undefined>(undefined);

  const entrar = (evento: PointerEvent) => {
    if (evento.pointerType !== 'mouse') return;
    temporizador.current = window.setTimeout(() => setActiva(true), 350);
  };

  const salir = () => {
    window.clearTimeout(temporizador.current);
    setActiva(false);
  };

  const perderFoco = (evento: FocusEvent<HTMLElement>) => {
    if (!evento.currentTarget.contains(evento.relatedTarget)) salir();
  };

  const generosTexto = Array.isArray(pelicula.genres)
    ? pelicula.genres.slice(0, 2).join(', ')
    : typeof pelicula.genres === 'string'
    ? pelicula.genres
    : '';

  const metaTexto = [pelicula.year, generosTexto].filter(Boolean).join(' | ');

  return (
    <motion.article
      onPointerEnter={entrar}
      onPointerLeave={salir}
      onFocus={() => setActiva(true)}
      onBlur={perderFoco}
      animate={{ scale: activa ? 1.28 : 1 }}
      transition={{ type: 'spring', stiffness: 320, damping: 30 }}
      style={{ zIndex: activa ? 30 : 0 }}
      className="relative origin-center group-first/slide:origin-left"
    >
      <Link
        to={`/pelicula/${pelicula.id}`}
        className="block overflow-hidden rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
      >
        <Poster src={pelicula.poster} titulo={pelicula.title} prioridad={prioridad} />
      </Link>

      {/* Motivo visible persistente bajo la tarjeta */}
      {motivo && (
        <div className="mt-1.5 flex flex-col gap-0.5">
          {motivo.strategy === 'content' ? (
            <div className="flex items-center gap-1 text-[11px] font-medium text-accent">
              <span className="size-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
              <span className="truncate">
                {motivo.source_movie_title
                  ? `Por ver "${motivo.source_movie_title}"`
                  : motivo.shared_genres && motivo.shared_genres.length > 0
                  ? `Afinidad: ${motivo.shared_genres.slice(0, 2).join(', ')}`
                  : 'Recomendada por contenido'}
              </span>
            </div>
          ) : motivo.strategy === 'collaborative' ? (
            <div className="flex items-center gap-1 text-[11px] font-medium text-emerald-400">
              <span className="size-1.5 shrink-0 rounded-full bg-emerald-400" aria-hidden="true" />
              <span className="truncate">Gusto similar a otros usuarios</span>
            </div>
          ) : motivo.strategy === 'popular' ? (
            <div className="flex items-center gap-1 text-[11px] font-medium text-fg-subtle">
              <span className="size-1.5 shrink-0 rounded-full bg-fg-subtle" aria-hidden="true" />
              <span className="truncate">Popular del catálogo</span>
            </div>
          ) : (
            <div className="flex items-center gap-1 text-[11px] font-medium text-fg-subtle">
              <span className="size-1.5 shrink-0 rounded-full bg-fg-subtle" aria-hidden="true" />
              <span className="truncate">Sugerencia recomendada</span>
            </div>
          )}
        </div>
      )}

      <AnimatePresence>
        {activa && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="absolute inset-x-0 top-full rounded-b-sm bg-surface-hover p-3 shadow-card"
          >
            <p className="truncate text-sm font-semibold text-fg">
              {pelicula.title || 'Sin título'}
            </p>
            {metaTexto && <p className="mt-1 truncate text-xs text-fg-muted">{metaTexto}</p>}

            {/* Detalle ampliado del motivo en hover */}
            {motivo && (
              <div className="mt-2 border-t border-line pt-2 text-[11px]">
                {motivo.strategy === 'content' ? (
                  <div className="space-y-0.5 text-fg-muted">
                    {motivo.source_movie_title && (
                      <p className="truncate">
                        <span className="font-semibold text-accent">Origen:</span> {motivo.source_movie_title}
                      </p>
                    )}
                    {motivo.shared_genres && motivo.shared_genres.length > 0 && (
                      <p className="truncate">
                        <span className="font-semibold text-fg-subtle">Géneros:</span> {motivo.shared_genres.join(', ')}
                      </p>
                    )}
                    {motivo.shared_directors && motivo.shared_directors.length > 0 && (
                      <p className="truncate">
                        <span className="font-semibold text-fg-subtle">Dirección:</span> {motivo.shared_directors.join(', ')}
                      </p>
                    )}
                  </div>
                ) : motivo.strategy === 'collaborative' ? (
                  <p className="text-[11px] text-fg-muted">
                    Recomendada porque usuarios con gustos afines a los tuyos disfrutaron esta película.
                  </p>
                ) : motivo.strategy === 'popular' ? (
                  <p className="text-[11px] italic text-fg-subtle">
                    Película popular seleccionada por calificación ponderada global.
                  </p>
                ) : (
                  <p className="text-[11px] italic text-fg-subtle">
                    Recomendación sugerida para explorar el catálogo.
                  </p>
                )}
              </div>
            )}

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
