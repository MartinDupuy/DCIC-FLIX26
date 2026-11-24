import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { traducirTextos } from '../api/cliente';
import type { IdiomaCodigo, ItemTraduccion, ResultadoItemTraduccion } from '../tipos';

interface UseTraduccionOptions {
  movieId: string;
  tipoBloque?: string;
  idioma: IdiomaCodigo;
  items: ItemTraduccion[];
  protectedTerms?: string[];
  habilitado?: boolean;
}

export function useTraduccionPelicula({
  movieId,
  tipoBloque = 'general',
  idioma,
  items,
  protectedTerms = [],
  habilitado = true,
}: UseTraduccionOptions) {
  // E6a-P1: si el idioma es 'en', equivale al original y no se invoca al LLM
  const esOriginal = idioma === 'en';
  const tieneItems = items.length > 0;
  const shouldFetch = habilitado && !esOriginal && tieneItems;

  // Clave representativa basada en IDs y longitud para TanStack Query (E6a-P2)
  const itemsSignature = useMemo(
    () => items.map((it) => `${it.id}:${it.text.length}`).join('|'),
    [items]
  );

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['traduccion', movieId, tipoBloque, idioma, itemsSignature],
    queryFn: async () => {
      return traducirTextos({
        target_lang: idioma,
        items,
        protected_terms: protectedTerms,
      });
    },
    enabled: shouldFetch,
    staleTime: Infinity, // E6a-P3: staleTime: Infinity
    gcTime: 1000 * 60 * 60 * 2,
    retry: false, // Evita martillar la API ante límites transitorios del proveedor
  });

  const mapaTraducciones = useMemo(() => {
    const map = new Map<string, ResultadoItemTraduccion>();
    if (data?.items) {
      for (const res of data.items) {
        map.set(res.id, res);
      }
    }
    return map;
  }, [data]);

  return {
    mapaTraducciones,
    cargandoTraduccion: isLoading && shouldFetch,
    errorTraduccion: isError ? error : null,
    esOriginal,
  };
}
