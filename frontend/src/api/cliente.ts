import type {
  EstadoSistema,
  FiltrosCatalogo,
  PaginaOffset,
  PeliculaDetalle,
  PeliculaResumen,
  Resena,
} from '../tipos';

export async function fetchJson<T>(url: string): Promise<T> {
  const resp = await fetch(url);
  const contentType = resp.headers.get('content-type') || '';

  if (!contentType.includes('application/json')) {
    throw new Error(
      'El backend no está respondiendo en /api (se recibió HTML en lugar de JSON). Inicia Docker Compose.'
    );
  }

  if (!resp.ok) {
    let mensaje = `Error HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      if (err.detail) {
        mensaje = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
      }
    } catch {
      // Ignorar error al parsear cuerpo no JSON
    }
    throw new Error(mensaje);
  }
  return resp.json();
}

export async function obtenerPeliculas(
  filtros: FiltrosCatalogo = {}
): Promise<PaginaOffset<PeliculaResumen>> {
  const params = new URLSearchParams();
  if (filtros.page) params.set('page', String(filtros.page));
  if (filtros.page_size) params.set('page_size', String(filtros.page_size));
  if (filtros.genre) params.set('genre', filtros.genre);
  if (filtros.title_search) params.set('title_search', filtros.title_search);

  const query = params.toString();
  return fetchJson<PaginaOffset<PeliculaResumen>>(`/api/movies${query ? `?${query}` : ''}`);
}

export async function obtenerDetallePelicula(movieId: string): Promise<PeliculaDetalle> {
  return fetchJson<PeliculaDetalle>(`/api/movies/${encodeURIComponent(movieId)}`);
}

export async function obtenerResenasPelicula(
  movieId: string,
  page = 1,
  pageSize = 10,
  sortBy: 'date' | 'rating' = 'date',
  sortDir: 'asc' | 'desc' = 'desc'
): Promise<PaginaOffset<Resena>> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    sort_by: sortBy,
    sort_dir: sortDir,
  });
  return fetchJson<PaginaOffset<Resena>>(
    `/api/movies/${encodeURIComponent(movieId)}/reviews?${params}`
  );
}

export async function obtenerGeneros(): Promise<string[]> {
  return fetchJson<string[]>('/api/genres');
}

export async function obtenerEstadoSistema(): Promise<EstadoSistema> {
  return fetchJson<EstadoSistema>('/api/status');
}
