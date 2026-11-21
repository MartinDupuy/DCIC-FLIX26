import { useQuery } from '@tanstack/react-query';
import { obtenerEstadoSistema } from '../api/estado';
import type { EstadoSistema } from '../tipos';

/**
 * Hook para la sincronización reactiva del ciclo de vida del sistema.
 * Aplica polling cada 2s en fases 'cleaning' e 'indexing', y desacelera a 30s en 'ready'.
 */
export function useEstadoSistema() {
  return useQuery<EstadoSistema>({
    queryKey: ['estado-sistema'],
    queryFn: obtenerEstadoSistema,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data) return 2000;
      return data.phase === 'ready' ? 30000 : 2000;
    },
    staleTime: 1000,
  });
}
