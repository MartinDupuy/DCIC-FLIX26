import { motion } from 'motion/react';
import { Link } from 'react-router-dom';
import { useIdioma } from '../contextos/IdiomaContext';
import type { PeliculaResumen } from '../tipos';

interface HeroProps {
  pelicula: PeliculaResumen;
  onPosterRoto?: (id: string) => void;
}

export function Hero({ pelicula, onPosterRoto }: HeroProps) {
  const { t, traducirListaGeneros } = useIdioma();
  const generosTexto = traducirListaGeneros(
    Array.isArray(pelicula.genres) ? pelicula.genres.slice(0, 3) : pelicula.genres
  );

  return (
    <div className="relative isolate flex min-h-[70svh] items-end overflow-hidden">
      {pelicula.poster && (
        <>
          <img
            src={pelicula.poster}
            alt=""
            aria-hidden="true"
            fetchPriority="high"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => onPosterRoto?.(pelicula.id)}
            className="absolute inset-0 -z-30 h-full w-full scale-125 object-cover object-top blur-2xl"
          />
          <img
            src={pelicula.poster}
            alt=""
            aria-hidden="true"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => onPosterRoto?.(pelicula.id)}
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
          {pelicula.title || 'Sin título'}
        </h1>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-medium text-fg-muted">
          {pelicula.year && <span>{pelicula.year}</span>}
          {generosTexto && <span>{generosTexto}</span>}
          {pelicula.rated && (
            <span className="rounded-sm border border-line px-1.5 py-0.5 text-xs font-bold text-fg">
              {pelicula.rated}
            </span>
          )}
        </div>
        <Link
          to={`/pelicula/${pelicula.id}`}
          className="mt-6 inline-flex rounded-sm bg-fg px-6 py-2.5 text-base font-semibold text-bg transition-colors duration-150 hover:bg-fg/80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
        >
          {t('btn_ver_ficha')}
        </Link>
      </motion.div>
    </div>
  );
}
