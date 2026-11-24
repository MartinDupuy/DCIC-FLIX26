import { useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { obtenerPeliculas } from '../api/cliente';
import type { PeliculaResumen } from '../tipos';

function mezclar<T>(items: T[]): T[] {
  const resultado = [...items];
  for (let i = resultado.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [resultado[i], resultado[j]] = [resultado[j], resultado[i]];
  }
  return resultado;
}

export function usePeliculasHero(total: number, habilitado: boolean) {
  const paginaRef = useRef<number | null>(null);

  if (paginaRef.current === null && total > 0) {
    const totalPaginas = Math.max(1, Math.ceil(total / 48));
    paginaRef.current = Math.floor(Math.random() * totalPaginas) + 1;
  }

  const pagina = paginaRef.current;

  const { data, isLoading } = useQuery<PeliculaResumen[]>({
    queryKey: ['peliculas', 'hero', pagina],
    queryFn: async () => {
      if (pagina === null) return [];
      const res = await obtenerPeliculas({ page: pagina, page_size: 48 });
      const filtradas = res.items.filter((p) => Boolean(p.poster && p.title));
      return mezclar(filtradas).slice(0, 5);
    },
    enabled: Boolean(habilitado && pagina !== null),
    staleTime: Infinity,
  });

  const cargando = habilitado && (pagina === null || isLoading);

  return {
    peliculas: data ?? [],
    cargando,
  };
}
