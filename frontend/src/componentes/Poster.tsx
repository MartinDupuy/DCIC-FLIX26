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
        className={`flex aspect-[2/3] w-full flex-col items-center justify-center gap-3 border border-line bg-gradient-to-b from-surface-hover via-surface to-bg p-4 text-center ${className}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-8 shrink-0 text-fg-subtle opacity-50"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <rect width="18" height="18" x="3" y="3" rx="2" />
          <path d="M7 3v18" />
          <path d="M3 7.5h4" />
          <path d="M3 12h18" />
          <path d="M3 16.5h4" />
          <path d="M17 3v18" />
          <path d="M17 7.5h4" />
          <path d="M17 16.5h4" />
        </svg>
        <span className="line-clamp-4 break-words text-sm font-semibold leading-snug text-fg-muted">
          {textoTitulo}
        </span>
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
