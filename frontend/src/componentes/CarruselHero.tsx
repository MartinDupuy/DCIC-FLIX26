import { AnimatePresence, motion } from 'motion/react';
import { useEffect, useState } from 'react';
import { useIdioma } from '../contextos/IdiomaContext';
import { INTERVALO_HERO_MS, useRotacionAutomatica } from '../hooks/useRotacionAutomatica';
import type { PeliculaResumen } from '../tipos';
import { Hero } from './Hero';

interface CarruselHeroProps {
  peliculas: PeliculaResumen[];
}

export function CarruselHero({ peliculas }: CarruselHeroProps) {
  const { t } = useIdioma();
  const [rotos, setRotos] = useState<Set<string>>(() => new Set());
  const [pausado, setPausado] = useState(false);

  const manejarPosterRoto = (id: string) => {
    setRotos((prev) => {
      if (prev.has(id)) return prev;
      const nuevo = new Set(prev);
      nuevo.add(id);
      return nuevo;
    });
  };

  const peliculasValidas = peliculas.filter((p) => !rotos.has(p.id));

  const { indice, irA } = useRotacionAutomatica({
    total: peliculasValidas.length,
    intervaloMs: INTERVALO_HERO_MS,
    pausado,
  });

  useEffect(() => {
    if (peliculasValidas.length <= 1) return;
    const siguienteIndice = (indice + 1) % peliculasValidas.length;
    const siguientePoster = peliculasValidas[siguienteIndice]?.poster;
    if (siguientePoster) {
      const img = new Image();
      img.referrerPolicy = 'no-referrer';
      img.src = siguientePoster;
    }
  }, [indice, peliculasValidas]);

  if (peliculasValidas.length === 0) {
    return null;
  }

  const peliculaActiva = peliculasValidas[indice];

  return (
    <section
      aria-roledescription="carrusel"
      aria-label={t('hero_region')}
      aria-live={pausado ? 'polite' : 'off'}
      onPointerEnter={() => setPausado(true)}
      onPointerLeave={() => setPausado(false)}
      onFocusCapture={() => setPausado(true)}
      onBlurCapture={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) {
          setPausado(false);
        }
      }}
      className="relative overflow-hidden"
    >
      <div className="grid grid-cols-1 grid-rows-1">
        <AnimatePresence initial={false}>
          <motion.div
            key={peliculaActiva.id}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.6, ease: [0.4, 0, 0.2, 1] }}
            className="col-start-1 row-start-1 w-full"
            role="group"
            aria-roledescription="diapositiva"
            aria-label={t('hero_diapositiva', {
              actual: indice + 1,
              total: peliculasValidas.length,
            })}
          >
            <Hero pelicula={peliculaActiva} onPosterRoto={manejarPosterRoto} />
          </motion.div>
        </AnimatePresence>
      </div>

      {peliculasValidas.length > 1 && (
        <div className="absolute bottom-6 left-gutter z-10 flex items-center gap-2">
          {peliculasValidas.map((p, i) => {
            const activo = i === indice;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => irA(i)}
                aria-current={activo ? 'true' : undefined}
                aria-label={t('hero_ir_a', {
                  numero: i + 1,
                  titulo: p.title || '',
                })}
                className="group relative h-1.5 w-8 overflow-hidden rounded-full bg-fg/20 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
              >
                {activo ? (
                  <span
                    key={indice}
                    style={{
                      animationDuration: `${INTERVALO_HERO_MS}ms`,
                      animationPlayState: pausado ? 'paused' : 'running',
                    }}
                    className="block h-full w-full origin-left bg-fg animate-hero-progreso motion-reduce:animate-none"
                  />
                ) : (
                  <span className="block h-full w-full bg-transparent group-hover:bg-fg/40 transition-colors" />
                )}
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
