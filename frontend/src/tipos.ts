export interface PeliculaResumen {
  id: string;
  title: string | null;
  year: number | string | null;
  genres: string[] | string | null;
  poster: string | null;
  runtime: number | string | null;
  rated?: string | null;
  num_mflix_comments?: number | null;
  imdb_rating?: number | string | null;
}

export interface PeliculaDetalle extends PeliculaResumen {
  plot: string | null;
  fullplot: string | null;
  cast: string[] | null;
  directors: string[] | null;
  writers: string[] | null;
  countries: string[] | null;
}

export interface Resena {
  id: string;
  movie_id: string;
  user_id: string;
  user_name: string | null;
  rating: number | string | null;
  comment: string | null;
  date: string | null;
  movie_title?: string | null;
  interaction_id?: string | null;
}

export interface PaginaOffset<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LlmModelDetails {
  provider?: string;
  model?: string;
  model_ready?: boolean;
  model_stage?: string;
  download_progress?: number | null;
  model_error?: string | null;
}

export interface EstadoSistema {
  phase: "cleaning" | "indexing" | "ready";
  progress: number;
  recommender_ready: boolean;
  detail?: string | null;
  llm_details?: LlmModelDetails | null;
  services: Record<string, "healthy" | "unhealthy" | "unreachable">;
  gateway: string;
  timestamp: string;
}

export interface FiltrosCatalogo {
  genre?: string | null;
  title_search?: string | null;
  media_type?: 'movie' | 'series' | null;
  page?: number;
  page_size?: number;
}

export interface UsuarioResumen {
  user_id: string;
  user_name: string | null;
  reviews_count: number;
}

export interface InteraccionPayload {
  user_id: string;
  movie_id: string;
  rating: number;
  comment: string;
  idempotency_key?: string;
}

export interface InteraccionRespuesta {
  status: string;
  interaction_id: string;
  message: string;
}

export type EstrategiaRecomendacion = 'content' | 'collaborative' | 'popular' | string;

export interface MotivoRecomendacion {
  strategy: EstrategiaRecomendacion;
  source_movie_id?: string | null;
  source_movie_title?: string | null;
  shared_genres?: string[];
  shared_directors?: string[];
  shared_cast?: string[];
}

export interface RecomendacionItem {
  movie: PeliculaResumen;
  score: number;
  strategy: EstrategiaRecomendacion;
  reason: MotivoRecomendacion;
}

// ---------------------------------------------------------------------------
// Contratos de Traducción (E6a)
// ---------------------------------------------------------------------------
export type IdiomaCodigo = 'es' | 'en' | 'pt' | 'fr' | 'de' | 'it';

export interface IdiomaInfo {
  codigo: IdiomaCodigo;
  nombre: string;
  nativo: string;
}

export interface ItemTraduccion {
  id: string;
  text: string;
}

export interface PeticionTraduccion {
  target_lang: IdiomaCodigo;
  source_lang?: IdiomaCodigo | null;
  items: ItemTraduccion[];
  protected_terms?: string[];
}

export interface ResultadoItemTraduccion {
  id: string;
  text: string;
  status: 'ok' | 'failed';
}

export interface RespuestaTraduccion {
  items: ResultadoItemTraduccion[];
}

// ---------------------------------------------------------------------------
// Contratos del Asistente Cinéfilo (E6b)
// ---------------------------------------------------------------------------
export type RolChat = 'user' | 'assistant';

export interface ChatPick {
  movie_id: string;
  title: string;
  year?: number | null;
  justification: string;
  poster?: string | null;
}

export interface MensajeChat {
  id: string;
  role: RolChat;
  content: string;
  picks?: ChatPick[];
  error?: boolean;
}

export interface PeticionChat {
  messages: Array<{ role: RolChat; content: string }>;
  user_name?: string | null;
  preferred_language?: string;
}

export interface RespuestaChat {
  reply: string;
  picks: ChatPick[];
}

