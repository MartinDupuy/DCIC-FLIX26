import { useQuery } from '@tanstack/react-query';
import { useCallback, useState } from 'react';
import { obtenerPeliculas } from '../api/cliente';
import { useIdioma } from '../contextos/IdiomaContext';
import { useCentinela } from '../hooks/useCentinela';
import { Fila } from './Fila';

interface FilaGeneroProps {
  genero: string;
  prioridad?: boolean;
}

export function FilaGenero({ genero, prioridad = false }: FilaGeneroProps) {
  const { traducirGenero } = useIdioma();
  const [visible, setVisible] = useState(false);

  const alEntrar = useCallback(() => {
    setVisible(true);
  }, []);

  const centinelaRef = useCentinela(alEntrar, !visible);

  const { data } = useQuery({
    queryKey: ['peliculas', 'fila', genero],
    queryFn: () => obtenerPeliculas({ genre: genero, page: 1, page_size: 18 }),
    staleTime: 60_000,
    enabled: visible,
  });

  const items = data?.items;
  const peliculas = items
    ? (() => {
        const conPoster = items.filter((p) => Boolean(p.poster));
        return conPoster.length > 0 ? conPoster : items;
      })()
    : undefined;

  return (
    <div ref={centinelaRef}>
      <Fila
        titulo={traducirGenero(genero)}
        peliculas={peliculas}
        cargando={!data}
        prioridad={prioridad}
      />
    </div>
  );
}
