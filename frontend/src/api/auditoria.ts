import { fetchJson } from './cliente';

export interface AuditMetricGroup {
  anomaly_type: string;
  entity_type: string;
  imputation_method?: string | null;
  count: number;
}

export interface AuditSummaryResponse {
  total_anomalies: number;
  by_type?: Record<string, number>;
  anomalies_by_type?: Record<string, number>;
  by_entity?: Record<string, number>;
  breakdown: AuditMetricGroup[] | Record<string, unknown>;
}

export interface AuditRecordPublic {
  id: string;
  anomaly_type: string;
  entity_type: string;
  entity_id: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  imputation_method?: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
  timestamp: string;
}

export interface AuditDetailsResponse {
  items: AuditRecordPublic[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface FiltrosAuditoriaParams {
  anomaly_type?: string;
  entity_type?: string;
  after?: string;
  limit?: number;
}

export async function obtenerResumenAuditoria(): Promise<AuditSummaryResponse> {
  return fetchJson<AuditSummaryResponse>('/api/audit/summary');
}

export async function obtenerDetallesAuditoria(
  filtros: FiltrosAuditoriaParams = {}
): Promise<AuditDetailsResponse> {
  const params = new URLSearchParams();
  if (filtros.anomaly_type) params.set('anomaly_type', filtros.anomaly_type);
  if (filtros.entity_type) params.set('entity_type', filtros.entity_type);
  if (filtros.after) params.set('after', filtros.after);
  if (filtros.limit) params.set('limit', String(filtros.limit));

  const query = params.toString();
  return fetchJson<AuditDetailsResponse>(`/api/audit/details${query ? `?${query}` : ''}`);
}
