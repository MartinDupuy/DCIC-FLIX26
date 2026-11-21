import React, { useEffect } from 'react';
import type { AuditRecordPublic } from '../api/auditoria';

interface ComparativaAntesDespuesProps {
  registro: AuditRecordPublic | null;
  onCerrar: () => void;
}

// Saneamiento de seguridad en cliente: previene renderizar cualquier correo
function sanearObjeto(obj: Record<string, unknown> | null | undefined): Record<string, unknown> {
  if (!obj || typeof obj !== 'object') return {};
  const copia: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (k.toLowerCase().includes('email')) {
      continue;
    }
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      copia[k] = sanearObjeto(v as Record<string, unknown>);
    } else {
      copia[k] = v;
    }
  }
  return copia;
}

export function ComparativaAntesDespues({
  registro,
  onCerrar,
}: ComparativaAntesDespuesProps): React.ReactElement | null {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCerrar();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onCerrar]);

  if (!registro) return null;

  const antesSaneado = sanearObjeto(registro.before);
  const despuesSaneado = sanearObjeto(registro.after);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-titulo"
    >
      <div className="bg-surface border border-line rounded-lg w-full max-w-4xl max-h-[90vh] flex flex-col shadow-card">
        {/* Encabezado */}
        <div className="flex items-center justify-between p-4 border-b border-line">
          <div>
            <h2 id="modal-titulo" className="text-base font-bold text-fg flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-accent" />
              Comparativa Antes vs Después
            </h2>
            <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-fg-muted font-mono">
              <span className="bg-bg px-2 py-0.5 rounded border border-line text-accent font-semibold">
                {registro.anomaly_type}
              </span>
              <span>•</span>
              <span className="capitalize">{registro.entity_type}</span>: {registro.entity_id}
              {registro.imputation_method && (
                <>
                  <span>•</span>
                  <span className="text-ok font-semibold">Método: {registro.imputation_method}</span>
                </>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onCerrar}
            className="p-1.5 rounded hover:bg-surface-hover text-fg-muted hover:text-fg text-sm transition-colors"
            aria-label="Cerrar modal"
          >
            ✕
          </button>
        </div>

        {/* Cuerpo: Comparativa lado a lado */}
        <div className="p-4 overflow-y-auto flex-1 grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Panel Antes */}
          <div className="flex flex-col rounded border border-accent/30 bg-bg p-3">
            <div className="flex items-center justify-between pb-2 mb-2 border-b border-line text-xs font-semibold text-accent uppercase tracking-wider">
              <span>Estado Original (Antes)</span>
              <span className="text-[10px] font-mono text-fg-subtle">ANOMALÍA</span>
            </div>
            <pre className="text-xs font-mono text-fg-muted overflow-x-auto whitespace-pre-wrap leading-relaxed flex-1">
              {JSON.stringify(antesSaneado, null, 2)}
            </pre>
          </div>

          {/* Panel Después */}
          <div className="flex flex-col rounded border border-ok/30 bg-bg p-3">
            <div className="flex items-center justify-between pb-2 mb-2 border-b border-line text-xs font-semibold text-ok uppercase tracking-wider">
              <span>Estado Saneado (Después)</span>
              <span className="text-[10px] font-mono text-ok">CURADO</span>
            </div>
            <pre className="text-xs font-mono text-fg overflow-x-auto whitespace-pre-wrap leading-relaxed flex-1">
              {JSON.stringify(despuesSaneado, null, 2)}
            </pre>
          </div>
        </div>

        {/* Pie de modal */}
        <div className="p-3 border-t border-line flex items-center justify-between text-xs text-fg-subtle bg-surface">
          <span>ID de Auditoría: <span className="font-mono text-fg-muted">{registro.id}</span></span>
          <button
            type="button"
            onClick={onCerrar}
            className="px-4 py-1.5 rounded bg-surface-hover hover:bg-line text-fg font-medium transition-colors"
          >
            Cerrar
          </button>
        </div>
      </div>
    </div>
  );
}
