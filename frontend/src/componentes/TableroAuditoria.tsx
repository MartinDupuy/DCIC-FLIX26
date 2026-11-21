import React from 'react';
import type { AuditMetricGroup, AuditSummaryResponse } from '../api/auditoria';

interface TableroAuditoriaProps {
  resumen: AuditSummaryResponse;
}

export function TableroAuditoria({ resumen }: TableroAuditoriaProps): React.ReactElement {
  const byType: Record<string, number> = resumen.by_type || resumen.anomalies_by_type || {};
  const byEntity: Record<string, number> = resumen.by_entity || {};

  let totalPeliculas = byEntity['movie'] || 0;
  let totalResenas = byEntity['review'] || 0;
  let missingRule = 0;
  let missingLlm = 0;

  if (Array.isArray(resumen.breakdown)) {
    for (const item of (resumen.breakdown as AuditMetricGroup[])) {
      if (!byEntity['movie'] && item.entity_type === 'movie') {
        totalPeliculas += item.count;
      }
      if (!byEntity['review'] && item.entity_type === 'review') {
        totalResenas += item.count;
      }
      if (item.imputation_method === 'fallback' || item.imputation_method === 'rule' || item.imputation_method === 'rule_based') {
        missingRule += item.count;
      }
      if (item.imputation_method === 'llm' || item.imputation_method === 'imputed_llm') {
        missingLlm += item.count;
      }
    }
  } else if (resumen.breakdown && typeof resumen.breakdown === 'object') {
    const rawBreakdown = resumen.breakdown as Record<string, Record<string, Record<string, number>>>;
    for (const [anomaly, entities] of Object.entries(rawBreakdown)) {
      for (const [entity, methods] of Object.entries(entities)) {
        const count = Object.values(methods).reduce((acc, c) => acc + c, 0);
        if (entity === 'movie') totalPeliculas += count;
        else if (entity === 'review') totalResenas += count;
        else if (['missing_attributes', 'inconsistent_types', 'invalid_ranges', 'duplicate_movies', 'metadata_conflict', 'invalid_year', 'invalid_runtime', 'unformatted_genres', 'duplicate_movie'].includes(anomaly)) {
          totalPeliculas += count;
        } else {
          totalResenas += count;
        }
      }
    }
    const missingMethods = rawBreakdown['missing_attributes']?.['movie'] || {};
    missingRule = missingMethods['rule_based'] || missingMethods['rule'] || 0;
    missingLlm = missingMethods['imputed_llm'] || missingMethods['llm'] || 0;
  }

  // Fallback si por entidad no se desagregó
  if (totalPeliculas === 0 && totalResenas === 0 && resumen.total_anomalies > 0) {
    totalPeliculas = Object.entries(byType).reduce((acc, [k, v]) => {
      return ['duplicate_movie', 'duplicate_movies', 'invalid_year', 'invalid_runtime', 'unformatted_genres', 'metadata_conflict', 'missing_attributes'].includes(k) ? acc + v : acc;
    }, 0);
    totalResenas = resumen.total_anomalies - totalPeliculas;
  }

  return (
    <div className="space-y-6">
      {/* KPI Global */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="p-5 rounded-md bg-surface border border-line">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
            Total Anomalías Saneadas
          </span>
          <div className="mt-2 text-3xl font-extrabold text-accent font-mono">
            {resumen.total_anomalies.toLocaleString()}
          </div>
          <p className="mt-1 text-xs text-fg-muted">Registradas en el ledger de auditoría</p>
        </div>

        <div className="p-5 rounded-md bg-surface border border-line">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
            Saneamiento en Películas
          </span>
          <div className="mt-2 text-3xl font-extrabold text-fg font-mono">
            {totalPeliculas.toLocaleString()}
          </div>
          <p className="mt-1 text-xs text-fg-muted">Metadatos, tipos, duplicados e imputaciones</p>
        </div>

        <div className="p-5 rounded-md bg-surface border border-line">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
            Saneamiento en Reseñas
          </span>
          <div className="mt-2 text-3xl font-extrabold text-fg font-mono">
            {totalResenas.toLocaleString()}
          </div>
          <p className="mt-1 text-xs text-fg-muted">Huérfanas, basura, duplicados de voto</p>
        </div>
      </div>

      {/* Panel 1: Películas */}
      <section className="space-y-3">
        <h3 className="text-sm font-bold uppercase tracking-wider text-fg flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-accent" />
          Métricas Macro: Películas
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <TarjetaMetrica
            titulo="Atributos Faltantes"
            valor={byType['missing_attributes'] || byType['unformatted_genres'] || 0}
            descripcion="Géneros / metadatos"
          />
          <TarjetaMetrica
            titulo="Imputación Reglas"
            valor={missingRule || byType['missing_rating'] || 0}
            descripcion="Heurísticas / fallback"
          />
          <TarjetaMetrica
            titulo="Imputación LLM"
            valor={missingLlm}
            descripcion="Semántica generativa"
          />
          <TarjetaMetrica
            titulo="Año / Tipos"
            valor={byType['invalid_year'] || byType['inconsistent_types'] || 0}
            descripcion="Casteo y normalización"
          />
          <TarjetaMetrica
            titulo="Duración / Rangos"
            valor={byType['invalid_runtime'] || byType['invalid_ranges'] || 0}
            descripcion="Minutos acotados"
          />
          <TarjetaMetrica
            titulo="Películas Duplicadas"
            valor={byType['duplicate_movie'] || byType['duplicate_movies'] || 0}
            descripcion="Deduplicadas por hash/título"
          />
        </div>
      </section>

      {/* Panel 2: Reseñas */}
      <section className="space-y-3">
        <h3 className="text-sm font-bold uppercase tracking-wider text-fg flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-ok" />
          Métricas Macro: Reseñas
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
          <TarjetaMetrica
            titulo="Huérfanas"
            valor={byType['orphan_review'] || byType['orphan_reviews'] || 0}
            descripcion="Sin película asociada"
          />
          <TarjetaMetrica
            titulo="Basura / Spam"
            valor={byType['trash_review'] || byType['trash_reviews'] || 0}
            descripcion="Texto o rating inválido"
          />
          <TarjetaMetrica
            titulo="Colisión Votos"
            valor={byType['duplicate_review'] || byType['vote_collision'] || 0}
            descripcion="Mismo usuario/película"
          />
          <TarjetaMetrica
            titulo="Rating Invalorable"
            valor={byType['unresolvable_rating'] || byType['user_conflict'] || 0}
            descripcion="Puntuación ininteligible"
          />
          <TarjetaMetrica
            titulo="Rating Fuera Rango"
            valor={byType['invalid_rating'] || byType['out_of_range_rating'] || 0}
            descripcion="Ajustadas a escala"
          />
          <TarjetaMetrica
            titulo="Rating Faltante"
            valor={byType['missing_rating'] || 0}
            descripcion="Imputadas o estimadas"
          />
          <TarjetaMetrica
            titulo="Fechas Inválidas"
            valor={byType['invalid_date'] || byType['unparseable_date'] || 0}
            descripcion="Normalizadas a ISO"
          />
          <TarjetaMetrica
            titulo="Codificación"
            valor={byType['encoding_issue'] || byType['empty_comment'] || 0}
            descripcion="Caracteres o vacíos"
          />
        </div>
      </section>
    </div>
  );
}

function TarjetaMetrica({
  titulo,
  valor,
  descripcion,
}: {
  titulo: string;
  valor: number;
  descripcion: string;
}) {
  return (
    <div className="p-3.5 rounded bg-surface border border-line flex flex-col justify-between">
      <div>
        <div className="text-[11px] font-semibold text-fg-subtle truncate" title={titulo}>
          {titulo}
        </div>
        <div className="mt-1 text-xl font-bold font-mono text-fg">
          {valor.toLocaleString()}
        </div>
      </div>
      <div className="mt-2 text-[10px] text-fg-muted truncate" title={descripcion}>
        {descripcion}
      </div>
    </div>
  );
}
