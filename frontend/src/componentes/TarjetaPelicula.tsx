import { AnimatePresence, motion } from 'motion/react';
import { useRef, useState, type FocusEvent, type PointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { Poster } from './Poster';
import type { PeliculaResumen } from '../tipos';

interface TarjetaPeliculaProps {
  pelicula: PeliculaResumen;
  prioridad?: boolean;
}

export function TarjetaPelicula({ pelicula, prioridad = false }: TarjetaPeliculaProps) {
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
