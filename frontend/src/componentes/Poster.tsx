import { useState } from 'react';

interface PosterProps {
  src: string | null | undefined;
  titulo: string | null | undefined;
  prioridad?: boolean;
  className?: string;
}

export function Poster({ src, titulo, prioridad = false, className = '' }: PosterProps) {
  const [fallo, setFallo] = useState(false);
  const textoTitulo = titulo || 'Sin título';

  if (!src || fallo) {
    return (
      <div
        role="img"
        aria-label={textoTitulo}
        className={`flex aspect-[2/3] w-full items-center justify-center bg-surface-hover p-3 text-center text-sm font-semibold text-fg-muted ${className}`}
      >
        {textoTitulo}
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={textoTitulo}
      width={300}
      height={450}
      loading={prioridad ? 'eager' : 'lazy'}
      decoding="async"
      fetchPriority={prioridad ? 'high' : 'auto'}
      onError={() => setFallo(true)}
      referrerPolicy="no-referrer"
      className={`aspect-[2/3] w-full object-cover ${className}`}
    />
  );
}
