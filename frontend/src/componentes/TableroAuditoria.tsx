import React from 'react';
import type { AuditSummaryResponse } from '../api/auditoria';

interface TableroAuditoriaProps {
  resumen: AuditSummaryResponse;
}

export function TableroAuditoria({ resumen }: TableroAuditoriaProps): React.ReactElement {
  const byType = resumen.anomalies_by_type || {};
  const breakdown = resumen.breakdown || {};

  // Imputación desagregada de missing_attributes
  const missingMethods = breakdown['missing_attributes']?.['movie'] || {};
  const missingRule = missingMethods['rule_based'] || missingMethods['rule'] || 0;
  const missingLlm = missingMethods['imputed_llm'] || missingMethods['llm'] || 0;

  // Totales por entidad calculados a partir de breakdown
  let totalPeliculas = 0;
  let totalResenas = 0;

  for (const [anomaly, entities] of Object.entries(breakdown)) {
    for (const [entity, methods] of Object.entries(entities)) {
      const count = Object.values(methods).reduce((acc, c) => acc + c, 0);
      if (entity === 'movie') totalPeliculas += count;
      else if (entity === 'review') totalResenas += count;
      else {
        // Fallback por tipo si no tiene entity asignado
        if (['missing_attributes', 'inconsistent_types', 'invalid_ranges', 'duplicate_movies', 'metadata_conflict'].includes(anomaly)) {
          totalPeliculas += count;
        } else {
          totalResenas += count;
        }
      }
    }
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
            valor={byType['missing_attributes'] || 0}
            descripcion="Total imputaciones"
          />
          <TarjetaMetrica
            titulo="Imputación Reglas"
            valor={missingRule}
            descripcion="Heurísticas exactas"
          />
          <TarjetaMetrica
            titulo="Imputación LLM"
            valor={missingLlm}
            descripcion="Semántica generativa"
          />
          <TarjetaMetrica
            titulo="Tipos Inconsistentes"
            valor={byType['inconsistent_types'] || 0}
            descripcion="Casteo y normalización"
          />
          <TarjetaMetrica
            titulo="Rangos Inválidos"
            valor={byType['invalid_ranges'] || 0}
            descripcion="Año y duración acotados"
          />
          <TarjetaMetrica
            titulo="Películas Duplicadas"
            valor={byType['duplicate_movies'] || 0}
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
            valor={byType['orphan_reviews'] || 0}
            descripcion="Sin película asociada"
          />
          <TarjetaMetrica
            titulo="Basura / Spam"
            valor={byType['trash_reviews'] || 0}
            descripcion="Texto o rating inválido"
          />
          <TarjetaMetrica
            titulo="Colisión Votos"
            valor={byType['vote_collision'] || 0}
            descripcion="Mismo usuario/película"
          />
          <TarjetaMetrica
            titulo="Conflicto Usuario"
            valor={byType['user_conflict'] || 0}
            descripcion="Inconsistencia de identidad"
          />
          <TarjetaMetrica
            titulo="Fechas Inválidas"
            valor={byType['unparseable_date'] || 0}
            descripcion="Normalizadas a ISO"
          />
          <TarjetaMetrica
            titulo="Rating Fuera Rango"
            valor={byType['out_of_range_rating'] || 0}
            descripcion="Ajustadas a escala"
          />
          <TarjetaMetrica
            titulo="Comentario Vacío"
            valor={byType['empty_comment'] || 0}
            descripcion="Texto ausente o blanco"
          />
          <TarjetaMetrica
            titulo="Codificación"
            valor={byType['encoding_issue'] || 0}
            descripcion="Caracteres corregidos"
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
