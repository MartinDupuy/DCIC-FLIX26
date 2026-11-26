import type { AuditMetricGroup, AuditSummaryResponse } from '../api/auditoria';

export interface ConteoImputaciones {
  llm: number;
  fallback: number;
  noResolubles: number;
}

const METODOS_LLM = new Set(['llm', 'imputed_llm']);
const METODOS_FALLBACK = new Set(['fallback', 'rule', 'rule_based']);
const ANOMALIAS_IMPUTACION = new Set(['imputed_rating', 'missing_rating', 'missing_attributes']);

export function contarImputaciones(
  breakdown: AuditSummaryResponse['breakdown']
): ConteoImputaciones {
  let llm = 0;
  let fallback = 0;
  let noResolubles = 0;

  if (Array.isArray(breakdown)) {
    for (const item of breakdown as AuditMetricGroup[]) {
      if (item.anomaly_type === 'unresolvable_rating') {
        noResolubles += item.count;
        continue;
      }
      if (!ANOMALIAS_IMPUTACION.has(item.anomaly_type)) {
        continue;
      }
      const metodo = item.imputation_method || '';
      if (METODOS_LLM.has(metodo)) {
        llm += item.count;
      } else if (METODOS_FALLBACK.has(metodo)) {
        fallback += item.count;
      }
    }
  } else if (breakdown && typeof breakdown === 'object') {
    const raw = breakdown as Record<string, Record<string, Record<string, number>>>;
    for (const [anomaly, entities] of Object.entries(raw)) {
      for (const methods of Object.values(entities)) {
        if (anomaly === 'unresolvable_rating') {
          noResolubles += Object.values(methods).reduce((acc, c) => acc + c, 0);
          continue;
        }
        if (!ANOMALIAS_IMPUTACION.has(anomaly)) {
          continue;
        }
        for (const [metodo, count] of Object.entries(methods)) {
          if (METODOS_LLM.has(metodo)) {
            llm += count;
          } else if (METODOS_FALLBACK.has(metodo)) {
            fallback += count;
          }
        }
      }
    }
  }

  return { llm, fallback, noResolubles };
}
