import React from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { useEstadoSistema } from '../hooks/useEstadoSistema';

export function BannerCuracion(): React.ReactElement | null {
  const { data: estado, isError } = useEstadoSistema();

  // El banner permanece visible solo durante las fases no preparadas
  const mostrar = Boolean(estado && estado.phase !== 'ready' && !isError);

  const llmInfo = estado?.llm_details;
  const preparandoModelo = Boolean(
    estado &&
      estado.phase === 'cleaning' &&
      llmInfo &&
      llmInfo.model_ready === false &&
      llmInfo.model_stage !== 'failed'
  );

  const descripcionFase = () => {
    if (!estado) return '';
    if (preparandoModelo && llmInfo) {
      const pct =
        typeof llmInfo.download_progress === 'number'
          ? ` (${Math.round(llmInfo.download_progress)}%)`
          : '';
      return `Preparando modelo local ${llmInfo.model || ''}${pct}...`;
    }
    if (estado.phase === 'cleaning') {
      return estado.detail || 'Curando catálogo y saneando datos...';
    }
    if (estado.phase === 'indexing') {
      return estado.detail || 'Indexando catálogo para recomendaciones...';
    }
    return 'Sistema listo';
  };

  return (
    <AnimatePresence>
      {mostrar && estado && (
        <motion.aside
          key="banner-curacion"
          initial={{ opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: 'auto' }}
          exit={{ opacity: 0, height: 0 }}
          transition={{ duration: 0.35, ease: 'easeInOut' }}
          className="border-b border-accent/20 bg-surface/95 backdrop-blur overflow-hidden z-20"
          role="status"
          aria-live="polite"
        >
          <div className="max-w-7xl mx-auto px-gutter py-2.5 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2.5 text-fg">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75" />
                <span className="relative inline-flex rounded-full h-2 w-2 bg-accent" />
              </span>
              <span className="font-semibold text-accent uppercase tracking-wider text-[10px]">
                {preparandoModelo
                  ? 'Preparando modelo'
                  : estado.phase === 'cleaning'
                    ? 'Curación en curso'
                    : 'Indexación'}
              </span>
              <span className="text-line">|</span>
              <span className="text-fg-muted truncate max-w-md">
                {descripcionFase()}
              </span>
            </div>

            <div className="flex items-center gap-3 w-full sm:w-auto sm:min-w-[200px]">
              <div className="flex-1 sm:w-36 h-1.5 bg-surface-hover rounded-full overflow-hidden border border-line">
                <div
                  className="h-full bg-accent transition-all duration-500 ease-out rounded-full"
                  style={{ width: `${Math.min(100, Math.max(0, estado.progress))}%` }}
                />
              </div>
              <span className="font-mono text-fg font-medium tabular-nums min-w-[2.5rem] text-right">
                {estado.progress}%
              </span>
            </div>
          </div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
