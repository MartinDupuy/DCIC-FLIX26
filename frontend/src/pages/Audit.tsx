import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  obtenerDetallesAuditoria,
  obtenerResumenAuditoria,
  type AuditRecordPublic,
} from '../api/auditoria';
import { ComparativaAntesDespues } from '../componentes/ComparativaAntesDespues';
import { FiltrosAuditoria } from '../componentes/FiltrosAuditoria';
import { TableroAuditoria } from '../componentes/TableroAuditoria';

export default function Audit(): React.ReactElement {
  const [anomalyType, setAnomalyType] = useState<string>('');
  const [entityType, setEntityType] = useState<string>('');
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [cursorHistory, setCursorHistory] = useState<(string | undefined)[]>([]);
  const [registroSeleccionado, setRegistroSeleccionado] = useState<AuditRecordPublic | null>(null);

  // Consulta de resumen macro
  const {
    data: resumen,
    isLoading: cargandoResumen,
    isError: errorResumen,
    refetch: recargarResumen,
  } = useQuery({
    queryKey: ['auditoria-resumen'],
    queryFn: obtenerResumenAuditoria,
    staleTime: 10_000,
  });

  // Consulta de detalle de anomalías
  const {
    data: detalles,
    isLoading: cargandoDetalles,
    isError: errorDetalles,
  } = useQuery({
    queryKey: ['auditoria-detalles', anomalyType, entityType, cursor],
    queryFn: () =>
      obtenerDetallesAuditoria({
        anomaly_type: anomalyType || undefined,
        entity_type: entityType || undefined,
        after: cursor,
        limit: 25,
      }),
    staleTime: 10_000,
  });

  const cambiarAnomalyType = (nuevo: string) => {
    setAnomalyType(nuevo);
    setCursor(undefined);
    setCursorHistory([]);
  };

  const cambiarEntityType = (nuevo: string) => {
    setEntityType(nuevo);
    setCursor(undefined);
    setCursorHistory([]);
  };

  const limpiarFiltros = () => {
    setAnomalyType('');
    setEntityType('');
    setCursor(undefined);
    setCursorHistory([]);
  };

  const avanzarPagina = () => {
    if (detalles?.next_cursor) {
      setCursorHistory((prev) => [...prev, cursor]);
      setCursor(detalles.next_cursor);
    }
  };

  const retrocederPagina = () => {
    if (cursorHistory.length > 0) {
      const prevCursor = cursorHistory[cursorHistory.length - 1];
      setCursorHistory((prev) => prev.slice(0, -1));
      setCursor(prevCursor);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-gutter py-8 space-y-8">
      {/* Cabecera */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-line pb-6">
        <div>
          <div className="flex items-center gap-2">
            <span className="h-3 w-1 bg-accent" />
            <h1 className="text-2xl font-black tracking-tight text-fg">Auditoría del Sistema</h1>
            <span className="text-[10px] uppercase font-mono tracking-wider px-2 py-0.5 rounded bg-surface border border-line text-accent font-semibold ml-2">
              Ledger Saneado
            </span>
          </div>
          <p className="mt-1 text-xs text-fg-muted">
            Supervisión macro y registro trazable de anomalías resueltas en el catálogo y reseñas.
          </p>
        </div>

        <button
          type="button"
          onClick={() => recargarResumen()}
          className="text-xs px-3 py-1.5 rounded bg-surface hover:bg-surface-hover border border-line text-fg transition-colors flex items-center gap-1.5"
        >
          <span>↻</span> Actualizar datos
        </button>
      </div>

      {/* Tablero Macro de Métricas */}
      {cargandoResumen ? (
        <div className="p-8 text-center text-xs text-fg-muted bg-surface rounded-md border border-line">
          Cargando métricas consolidadas de auditoría...
        </div>
      ) : errorResumen || !resumen ? (
        <div className="p-6 text-center text-xs text-accent bg-accent/10 rounded-md border border-accent/20">
          No se pudieron cargar las métricas macro de auditoría. Asegúrate de que el pipeline de curación haya iniciado.
        </div>
      ) : (
        <TableroAuditoria resumen={resumen} />
      )}

      {/* Explorador de anomalías */}
      <section className="space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-fg flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-accent" />
              Explorador de Anomalías Curadas
            </h2>
            <p className="text-xs text-fg-muted">
              Inspección granular de registros individuales con comparativa antes y después.
            </p>
          </div>
        </div>

        {/* Filtros */}
        <FiltrosAuditoria
          anomalyType={anomalyType}
          entityType={entityType}
          onAnomalyTypeChange={cambiarAnomalyType}
          onEntityTypeChange={cambiarEntityType}
          onReset={limpiarFiltros}
        />

        {/* Tabla de registros */}
        <div className="overflow-x-auto rounded-md border border-line bg-surface">
          <table className="w-full text-left text-xs">
            <thead className="bg-bg/50 border-b border-line text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
              <tr>
                <th scope="col" className="px-4 py-3">ID Registro</th>
                <th scope="col" className="px-4 py-3">Tipo Anomalía</th>
                <th scope="col" className="px-4 py-3">Entidad</th>
                <th scope="col" className="px-4 py-3">ID Entidad</th>
                <th scope="col" className="px-4 py-3">Método</th>
                <th scope="col" className="px-4 py-3">Fecha</th>
                <th scope="col" className="px-4 py-3 text-right">Detalle</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-fg">
              {cargandoDetalles ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-fg-muted">
                    Consultando registros de auditoría...
                  </td>
                </tr>
              ) : errorDetalles ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-accent">
                    Error al recuperar los registros de auditoría.
                  </td>
                </tr>
              ) : !detalles || detalles.items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-fg-muted">
                    No se encontraron registros de auditoría con los filtros seleccionados.
                  </td>
                </tr>
              ) : (
                detalles.items.map((reg) => (
                  <tr key={reg.id} className="hover:bg-surface-hover/50 transition-colors">
                    <td className="px-4 py-3 font-mono text-[11px] text-fg-subtle truncate max-w-[120px]" title={reg.id}>
                      {reg.id}
                    </td>
                    <td className="px-4 py-3 font-medium text-accent">
                      {reg.anomaly_type}
                    </td>
                    <td className="px-4 py-3 capitalize text-fg-muted">
                      {reg.entity_type}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-fg truncate max-w-[150px]" title={reg.entity_id}>
                      {reg.entity_id}
                    </td>
                    <td className="px-4 py-3">
                      {reg.imputation_method ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-ok/10 text-ok border border-ok/20">
                            {reg.imputation_method}
                          </span>
                          {(reg.llm_provider || reg.llm_model) && (
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-surface text-fg-muted border border-line">
                              {[reg.llm_provider, reg.llm_model].filter(Boolean).join('/')}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-fg-subtle text-[11px]">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-fg-muted text-[11px] whitespace-nowrap">
                      {new Date(reg.timestamp).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => setRegistroSeleccionado(reg)}
                        className="px-2.5 py-1 rounded bg-bg hover:bg-surface border border-line text-fg text-xs font-medium transition-colors"
                      >
                        Comparar
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          {/* Barra de paginación por cursor */}
          <div className="flex items-center justify-between px-4 py-3 border-t border-line bg-surface text-xs text-fg-muted">
            <div>
              {cursorHistory.length > 0 ? (
                <span>Página {cursorHistory.length + 1}</span>
              ) : (
                <span>Página 1</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={retrocederPagina}
                disabled={cursorHistory.length === 0}
                className="px-3 py-1.5 rounded bg-bg border border-line text-fg disabled:opacity-40 disabled:cursor-not-allowed hover:bg-surface-hover transition-colors"
              >
                ← Anterior
              </button>
              <button
                type="button"
                onClick={avanzarPagina}
                disabled={!detalles?.has_more || !detalles?.next_cursor}
                className="px-3 py-1.5 rounded bg-bg border border-line text-fg disabled:opacity-40 disabled:cursor-not-allowed hover:bg-surface-hover transition-colors"
              >
                Siguiente →
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Modal de comparativa antes y después */}
      <ComparativaAntesDespues
        registro={registroSeleccionado}
        onCerrar={() => setRegistroSeleccionado(null)}
      />
    </div>
  );
}
