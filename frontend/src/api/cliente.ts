import type {
  EstadoSistema,
  FiltrosCatalogo,
  PaginaOffset,
  PeliculaDetalle,
  PeliculaResumen,
  Resena,
} from '../tipos';

// Catálogo de muestra para previsualización en desarrollo cuando el backend aún no está levantado
const MOCK_PELICULAS: PeliculaResumen[] = [
  {
    id: 'tt0133093',
    title: 'The Matrix',
    year: 1999,
    genres: ['Action', 'Sci-Fi'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BNzQzOTk3OTAtNDQ0Zi00ZTVkLWI0MTEtMDllZjNkYzNjNTc4L2ltYWdlXkEyXkFqcGdeQXVyNjU0OTQ0OTY@._V1_SX300.jpg',
    runtime: 136,
    rated: 'R',
    imdb_rating: 8.7,
  },
  {
    id: 'tt0111161',
    title: 'The Shawshank Redemption',
    year: 1994,
    genres: ['Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BMDFkYTc0MGEtZmNhMC00ZDIzLWFmNTEtODM1ZmRlYWMwMWFmXkEyXkFqcGdeQXVyMTMxODk2OTU@._V1_SX300.jpg',
    runtime: 142,
    rated: 'R',
    imdb_rating: 9.3,
  },
  {
    id: 'tt0068646',
    title: 'The Godfather',
    year: 1972,
    genres: ['Crime', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BM2MyNjYxNmUtYTAwNi00MTYxLWJmNWYtYzZlODY3ZTk3OTFlXkEyXkFqcGdeQXVyNzkwMjQ5NzM@._V1_SX300.jpg',
    runtime: 175,
    rated: 'R',
    imdb_rating: 9.2,
  },
  {
    id: 'tt0468569',
    title: 'The Dark Knight',
    year: 2008,
    genres: ['Action', 'Crime', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BMTMxNTMwODM0NF5BMl5BanBnXkFtZTcwODAyMTk2Mw@@._V1_SX300.jpg',
    runtime: 152,
    rated: 'PG-13',
    imdb_rating: 9.0,
  },
  {
    id: 'tt0110912',
    title: 'Pulp Fiction',
    year: 1994,
    genres: ['Crime', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BNGNhMDIzZTUtNTBlZi00MTRlLWFjM2ItYzViMjE3YzI5MjljXkEyXkFqcGdeQXVyNzkwMjQ5NzM@._V1_SX300.jpg',
    runtime: 154,
    rated: 'R',
    imdb_rating: 8.9,
  },
  {
    id: 'tt0109830',
    title: 'Forrest Gump',
    year: 1994,
    genres: ['Drama', 'Romance'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BNWIwODRlZTUtY2U3ZS00YmL1LThkYjgtMTE2ZWVjMGY3YTcxXkEyXkFqcGdeQXVyMTQxNzMzNDI@._V1_SX300.jpg',
    runtime: 142,
    rated: 'PG-13',
    imdb_rating: 8.8,
  },
  {
    id: 'tt1375666',
    title: 'Inception',
    year: 2010,
    genres: ['Action', 'Sci-Fi'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BMjAxMzY3NjcxNF5BMl5BanBnXkFtZTcwNTI5OTM0Mw@@._V1_SX300.jpg',
    runtime: 148,
    rated: 'PG-13',
    imdb_rating: 8.8,
  },
  {
    id: 'tt0137523',
    title: 'Fight Club',
    year: 1999,
    genres: ['Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BMmEzNTkxYjQtZTc0MC00YTVjLTg5ZTEtZWMwOWVlYzY0NWIwXkEyXkFqcGdeQXVyNzkwMjQ5NzM@._V1_SX300.jpg',
    runtime: 139,
    rated: 'R',
    imdb_rating: 8.8,
  },
  {
    id: 'tt0120737',
    title: 'The Lord of the Rings',
    year: 2001,
    genres: ['Action', 'Adventure', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BN2EyZjM3NzUtNWUzMi00MTgxLWI0NTctMzY4M2VlOTdjZWRiXkEyXkFqcGdeQXVyNDUzOTQ5MjY@._V1_SX300.jpg',
    runtime: 178,
    rated: 'PG-13',
    imdb_rating: 8.8,
  },
  {
    id: 'tt0080684',
    title: 'Star Wars: Episode V',
    year: 1980,
    genres: ['Action', 'Adventure', 'Sci-Fi'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BYmU1NDRjNDgtMzhiMi00NjZmLTg5NGItZDNiZjU5NTU4OTE0XkEyXkFqcGdeQXVyNzkwMjQ5NzM@._V1_SX300.jpg',
    runtime: 124,
    rated: 'PG',
    imdb_rating: 8.7,
  },
  {
    id: 'tt0099685',
    title: 'Goodfellas',
    year: 1990,
    genres: ['Crime', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BY2NkZjEzMDgtN2RjYy00YzM1LWI4ZmUtMjIwYmM0NmQ4NWQ0XkEyXkFqcGdeQXVyNzkwMjQ5NzM@._V1_SX300.jpg',
    runtime: 145,
    rated: 'R',
    imdb_rating: 8.7,
  },
  {
    id: 'tt0032553',
    title: 'The Great Dictator',
    year: 1940,
    genres: ['Comedy', 'Drama'],
    poster:
      'https://m.media-amazon.com/images/M/MV5BMmExYWJjNTktNGUyZS00ODhmLTkxYzAtNWIzOGEyMVjN2Q4XkEyXkFqcGdeQXVyNjc1NTYyMjg@._V1_SX300.jpg',
    runtime: 125,
    rated: 'G',
    imdb_rating: 8.4,
  },
];

const MOCK_GENEROS = [
  'Action',
  'Adventure',
  'Animation',
  'Biography',
  'Comedy',
  'Crime',
  'Drama',
  'Fantasy',
  'Horror',
  'Mystery',
  'Romance',
  'Sci-Fi',
  'Thriller',
  'War',
];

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
  try {
    return await fetchJson<PaginaOffset<PeliculaResumen>>(`/api/movies${query ? `?${query}` : ''}`);
  } catch (err) {
    // Si estamos en entorno de desarrollo local sin backend levantado, devolver datos de muestra
    if (import.meta.env.DEV) {
      let items = [...MOCK_PELICULAS];
      if (filtros.genre) {
        items = items.filter((p) =>
          Array.isArray(p.genres)
            ? p.genres.includes(filtros.genre!)
            : p.genres === filtros.genre
        );
      }
      if (filtros.title_search) {
        const queryNorm = filtros.title_search.toLowerCase();
        items = items.filter((p) => p.title?.toLowerCase().includes(queryNorm));
      }
      const page = filtros.page || 1;
      const pageSize = filtros.page_size || 24;
      const start = (page - 1) * pageSize;
      const paginated = items.slice(start, start + pageSize);

      return {
        items: paginated,
        total: items.length,
        page,
        page_size: pageSize,
        total_pages: Math.max(1, Math.ceil(items.length / pageSize)),
      };
    }
    throw err;
  }
}

export async function obtenerDetallePelicula(movieId: string): Promise<PeliculaDetalle> {
  try {
    return await fetchJson<PeliculaDetalle>(`/api/movies/${encodeURIComponent(movieId)}`);
  } catch (err) {
    if (import.meta.env.DEV) {
      const match = MOCK_PELICULAS.find((p) => p.id === movieId);
      if (match) {
        return {
          ...match,
          plot: 'Una sinopsis completa para visualizar la ficha en modo de desarrollo.',
          fullplot:
            'Esta es la descripción detallada de la película de prueba para verificar reparto, dirección y críticas.',
          directors: ['Director Destacado'],
          cast: ['Actor Principal', 'Actriz de Reparto'],
          writers: ['Guionista de Prueba'],
          countries: ['USA'],
        };
      }
    }
    throw err;
  }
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
  try {
    return await fetchJson<PaginaOffset<Resena>>(
      `/api/movies/${encodeURIComponent(movieId)}/reviews?${params}`
    );
  } catch (err) {
    if (import.meta.env.DEV) {
      return {
        items: [
          {
            id: 'rev-demo-1',
            movie_id: movieId,
            user_id: 'usr_001',
            user_name: 'Martín',
            rating: 9,
            comment: 'Excelente dirección y fotografía.',
            date: '2023-10-15',
          },
          {
            id: 'rev-demo-2',
            movie_id: movieId,
            user_id: 'usr_002',
            user_name: 'Lucía',
            rating: 8.5,
            comment: 'Una obra de referencia indispensable.',
            date: '2023-11-20',
          },
        ],
        total: 2,
        page,
        page_size: pageSize,
        total_pages: 1,
      };
    }
    throw err;
  }
}

export async function obtenerGeneros(): Promise<string[]> {
  try {
    return await fetchJson<string[]>('/api/genres');
  } catch (err) {
    if (import.meta.env.DEV) {
      return MOCK_GENEROS;
    }
    throw err;
  }
}

export async function obtenerEstadoSistema(): Promise<EstadoSistema> {
  return fetchJson<EstadoSistema>('/api/status');
}
