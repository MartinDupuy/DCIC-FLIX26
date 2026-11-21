import React from 'react';

export const TIPOS_ANOMALIA: { valor: string; etiqueta: string; grupo: 'Películas' | 'Reseñas' }[] = [
  // Películas
  { valor: 'invalid_year', etiqueta: 'Año inválido / no parseable', grupo: 'Películas' },
  { valor: 'invalid_runtime', etiqueta: 'Duración inválida', grupo: 'Películas' },
  { valor: 'unformatted_genres', etiqueta: 'Géneros no formateados', grupo: 'Películas' },
  { valor: 'duplicate_movie', etiqueta: 'Películas duplicadas', grupo: 'Películas' },
  { valor: 'missing_attributes', etiqueta: 'Atributos faltantes', grupo: 'Películas' },
  { valor: 'inconsistent_types', etiqueta: 'Tipos inconsistentes', grupo: 'Películas' },
  { valor: 'metadata_conflict', etiqueta: 'Conflicto de metadatos', grupo: 'Películas' },
  // Reseñas
  { valor: 'orphan_review', etiqueta: 'Reseñas huérfanas', grupo: 'Reseñas' },
  { valor: 'trash_review', etiqueta: 'Reseñas basura / spam', grupo: 'Reseñas' },
  { valor: 'duplicate_review', etiqueta: 'Reseñas duplicadas (mismo usuario/película)', grupo: 'Reseñas' },
  { valor: 'missing_rating', etiqueta: 'Calificación faltante', grupo: 'Reseñas' },
  { valor: 'invalid_rating', etiqueta: 'Calificación inválida', grupo: 'Reseñas' },
  { valor: 'unresolvable_rating', etiqueta: 'Calificación no resoluble', grupo: 'Reseñas' },
  { valor: 'invalid_date', etiqueta: 'Fecha inválida', grupo: 'Reseñas' },
  { valor: 'vote_collision', etiqueta: 'Colisión de votos', grupo: 'Reseñas' },
];

interface FiltrosAuditoriaProps {
  anomalyType: string;
  entityType: string;
  onAnomalyTypeChange: (val: string) => void;
  onEntityTypeChange: (val: string) => void;
  onReset: () => void;
}

export function FiltrosAuditoria({
  anomalyType,
  entityType,
  onAnomalyTypeChange,
  onEntityTypeChange,
  onReset,
}: FiltrosAuditoriaProps): React.ReactElement {
  return (
    <div className="flex flex-wrap items-center gap-3 p-4 bg-surface rounded-md border border-line">
      {/* Filtro por entidad */}
      <div className="flex flex-col gap-1 min-w-[140px]">
        <label htmlFor="filtro-entidad" className="text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
          Entidad
        </label>
        <select
          id="filtro-entidad"
          value={entityType}
          onChange={(e) => onEntityTypeChange(e.target.value)}
          className="bg-bg text-fg text-xs rounded border border-line px-2.5 py-1.5 focus:outline-none focus:border-accent"
        >
          <option value="">Todas las entidades</option>
          <option value="movie">Películas (movie)</option>
          <option value="review">Reseñas (review)</option>
        </select>
      </div>

      {/* Filtro por tipo de anomalía */}
      <div className="flex flex-col gap-1 min-w-[240px]">
        <label htmlFor="filtro-anomalia" className="text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
          Tipo de Anomalía
        </label>
        <select
          id="filtro-anomalia"
          value={anomalyType}
          onChange={(e) => onAnomalyTypeChange(e.target.value)}
          className="bg-bg text-fg text-xs rounded border border-line px-2.5 py-1.5 focus:outline-none focus:border-accent"
        >
          <option value="">Todos los tipos</option>
          <optgroup label="Películas">
            {TIPOS_ANOMALIA.filter((t) => t.grupo === 'Películas').map((t) => (
              <option key={t.valor} value={t.valor}>
                {t.etiqueta}
              </option>
            ))}
          </optgroup>
          <optgroup label="Reseñas">
            {TIPOS_ANOMALIA.filter((t) => t.grupo === 'Reseñas').map((t) => (
              <option key={t.valor} value={t.valor}>
                {t.etiqueta}
              </option>
            ))}
          </optgroup>
        </select>
      </div>

      {/* Botón de limpiar filtros */}
      {(anomalyType || entityType) && (
        <div className="flex items-end self-end mt-auto">
          <button
            type="button"
            onClick={onReset}
            className="text-xs text-accent hover:text-accent-hover font-medium underline underline-offset-4 py-1.5"
          >
            Limpiar filtros
          </button>
        </div>
      )}
    </div>
  );
}
