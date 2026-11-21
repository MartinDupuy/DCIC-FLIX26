import { fetchJson } from './cliente';
import type { EstadoSistema } from '../tipos';

/**
 * Consulta el estado global del sistema (/api/status).
 */
export async function obtenerEstadoSistema(): Promise<EstadoSistema> {
  return fetchJson<EstadoSistema>('/api/status');
}
