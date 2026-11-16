import React from 'react';

export default function Audit(): React.ReactElement {
  return (
    <div className="space-y-6">
      <div className="border-b border-slate-700 pb-4">
        <h1 className="text-3xl font-bold tracking-tight text-white">Auditoría del Sistema</h1>
        <p className="mt-1 text-sm text-slate-400">
          Supervisión de métricas de curación y enriquecimiento de catálogo.
        </p>
      </div>

      <div className="rounded-xl border border-slate-700 bg-slate-800/80 p-8 text-center shadow-lg backdrop-blur">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-amber-500/10 text-2xl text-amber-400 border border-amber-500/30">
          ⏳
        </div>
        <h2 className="text-xl font-semibold text-white">Auditoría de curación: pendiente</h2>
        <p className="mx-auto mt-2 max-w-lg text-sm text-slate-400">
          El módulo de auditoría de curación se habilitará una vez que el pipeline del Cleaning-Agent reporte métricas consolidadas (macro y comparativas antes/después).
        </p>

        <div className="mt-6 inline-flex flex-wrap items-center justify-center gap-4 rounded-lg bg-slate-900/60 px-5 py-3 text-xs font-mono text-slate-400 border border-slate-800">
          <div>
            <span className="text-slate-500">Versión build:</span>{' '}
            <span className="font-semibold text-slate-200">{__APP_VERSION__}</span>
          </div>
          <span className="text-slate-600">•</span>
          <div>
            <span className="text-slate-500">Timestamp:</span>{' '}
            <span className="font-semibold text-slate-200">{__BUILD_TIME__}</span>
          </div>
        </div>
      </div>
    </div>
  );
}
