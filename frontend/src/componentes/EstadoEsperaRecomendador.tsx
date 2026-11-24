import React from 'react';
import { useIdioma } from '../contextos/IdiomaContext';

interface EstadoEsperaRecomendadorProps {
  tituloSeccion?: string;
}

export function EstadoEsperaRecomendador({
  tituloSeccion,
}: EstadoEsperaRecomendadorProps): React.ReactElement {
  const { t } = useIdioma();
  const titulo = tituloSeccion || t('rec_para_ti_generico');

  return (
    <div className="rounded-md border border-line bg-surface/60 p-6 text-center text-fg-muted transition-all">
      <div className="flex flex-col items-center justify-center gap-3">
        <div className="flex size-10 items-center justify-center rounded-full bg-accent/10 text-accent">
          <svg
            className="size-5 animate-spin"
            xmlns="http://www.w3.org/2000/svg"
            fill="none"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <circle
              className="opacity-25"
              cx="12"
              cy="12"
              r="10"
              stroke="currentColor"
              strokeWidth="3"
            />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"
            />
          </svg>
        </div>
        <div>
          <p className="text-sm font-semibold text-fg">
            {titulo} {t('rec_en_preparacion')}
          </p>
          <p className="mt-1 text-xs text-fg-subtle max-w-md mx-auto">
            {t('rec_en_preparacion_desc')}
          </p>
        </div>
      </div>
    </div>
  );
}
