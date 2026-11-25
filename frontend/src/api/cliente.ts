import type {
  EstadoSistema,
  FiltrosCatalogo,
  InteraccionPayload,
  InteraccionRespuesta,
  PaginaOffset,
  PeliculaDetalle,
  PeliculaResumen,
  PeticionChat,
  PeticionTraduccion,
  RecomendacionItem,
  Resena,
  RespuestaChat,
  RespuestaTraduccion,
  UsuarioResumen,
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

export async function fetchPostJson<T>(url: string, body: unknown): Promise<T> {
  const resp = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify(body),
  });

  const contentType = resp.headers.get('content-type') || '';
  if (!contentType.includes('application/json')) {
    throw new Error(
      'El backend no devolvió una respuesta JSON válida al enviar la solicitud.'
    );
  }

  if (!resp.ok && resp.status !== 202) {
    let mensaje = `Error HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      if (err.detail) {
        mensaje = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
      }
    } catch {
      // Ignorar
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
  if (filtros.media_type) params.set('media_type', filtros.media_type);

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

export async function obtenerUsuarios(
  q?: string,
  page = 1,
  pageSize = 50
): Promise<PaginaOffset<UsuarioResumen>> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (q && q.trim()) {
    params.set('q', q.trim());
  }
  return fetchJson<PaginaOffset<UsuarioResumen>>(`/api/users?${params}`);
}

export async function obtenerUsuario(userId: string): Promise<UsuarioResumen> {
  return fetchJson<UsuarioResumen>(`/api/users/${encodeURIComponent(userId)}`);
}

export async function obtenerHistorialUsuario(
  userId: string,
  page = 1,
  pageSize = 50
): Promise<PaginaOffset<Resena>> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return fetchJson<PaginaOffset<Resena>>(
    `/api/users/${encodeURIComponent(userId)}/reviews?${params}`
  );
}

export async function enviarInteraccion(
  payload: InteraccionPayload
): Promise<InteraccionRespuesta> {
  return fetchPostJson<InteraccionRespuesta>('/api/interactions', payload);
}

export async function obtenerRecomendacionesUsuario(
  userId: string,
  limit = 10
): Promise<RecomendacionItem[]> {
  return fetchJson<RecomendacionItem[]>(
    `/api/users/${encodeURIComponent(userId)}/recommendations?limit=${limit}`
  );
}

export async function obtenerPeliculasSimilares(
  movieId: string,
  limit = 10
): Promise<RecomendacionItem[]> {
  return fetchJson<RecomendacionItem[]>(
    `/api/movies/${encodeURIComponent(movieId)}/similar?limit=${limit}`
  );
}

export async function traducirTextos(
  peticion: PeticionTraduccion
): Promise<RespuestaTraduccion> {
  return fetchPostJson<RespuestaTraduccion>('/api/translate', peticion);
}

export async function enviarMensajeChat(
  peticion: PeticionChat
): Promise<RespuestaChat> {
  return fetchPostJson<RespuestaChat>('/api/chat', peticion);
}
