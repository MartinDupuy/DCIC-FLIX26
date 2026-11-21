interface EsqueletoTarjetaProps {
  className?: string;
}

export function EsqueletoTarjeta({ className = '' }: EsqueletoTarjetaProps) {
  return (
    <div
      aria-hidden="true"
      className={`esqueleto aspect-[2/3] w-full rounded-sm ${className}`}
    />
  );
}
