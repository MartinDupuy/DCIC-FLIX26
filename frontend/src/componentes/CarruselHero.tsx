import { AnimatePresence, motion } from 'motion/react';
import { useState } from 'react';
import { useIdioma } from '../contextos/IdiomaContext';
import type { PeliculaResumen } from '../tipos';
import { Hero } from './Hero';

interface CarruselHeroProps {
  peliculas: PeliculaResumen[];
}

export function CarruselHero({ peliculas }: CarruselHeroProps) {
  const { t } = useIdioma();
  const [indice, setIndice] = useState(0);
  const [rotos, setRotos] = useState<Set<string>>(() => new Set());

  const manejarPosterRoto = (id: string) => {
    setRotos((prev) => {
      if (prev.has(id)) return prev;
      const nuevo = new Set(prev);
      nuevo.add(id);
      return nuevo;
    });
  };

  const peliculasValidas = peliculas.filter((p) => !rotos.has(p.id));

  if (peliculasValidas.length === 0) {
    return null;
  }

  const indiceValido = Math.min(indice, peliculasValidas.length - 1);
  const peliculaActiva = peliculasValidas[indiceValido];

  return (
    <section
      aria-roledescription="carrusel"
      aria-label={t('hero_region')}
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
              actual: indiceValido + 1,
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
            const activo = i === indiceValido;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => setIndice(i)}
                aria-current={activo ? 'true' : undefined}
                aria-label={t('hero_ir_a', {
                  numero: i + 1,
                  titulo: p.title || '',
                })}
                className={`h-1.5 rounded-full transition-all duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg ${
                  activo ? 'w-8 bg-fg' : 'w-2 bg-fg/30 hover:bg-fg/60'
                }`}
              />
            );
          })}
        </div>
      )}
    </section>
  );
}
