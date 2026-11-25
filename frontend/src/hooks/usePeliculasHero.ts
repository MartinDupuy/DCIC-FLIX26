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

  if (paginaRef.current === null) {
    const totalPaginas = total > 0 ? Math.max(1, Math.ceil(total / 48)) : 100;
    paginaRef.current = Math.floor(Math.random() * totalPaginas) + 1;
  }

  const pagina = paginaRef.current;

  const { data, isLoading } = useQuery<PeliculaResumen[]>({
    queryKey: ['peliculas', 'hero', pagina],
    queryFn: async () => {
      const destacadas = await obtenerPeliculas({ page: 1, page_size: 24 });
      const original = destacadas.items.find((p) => p.poster && p.title) ?? destacadas.items[0];

      const res = await obtenerPeliculas({ page: pagina ?? 2, page_size: 48 });
      const filtradas = res.items.filter(
        (p) => Boolean(p.poster && p.title) && p.id !== original?.id
      );
      const cuatroAleatorias = mezclar(filtradas).slice(0, 4);

      if (original) {
        return [original, ...cuatroAleatorias];
      }
      return mezclar(filtradas).slice(0, 5);
    },
    enabled: habilitado,
    staleTime: Infinity,
  });

  const cargando = habilitado && isLoading;

  return {
    peliculas: data ?? [],
    cargando,
  };
}
