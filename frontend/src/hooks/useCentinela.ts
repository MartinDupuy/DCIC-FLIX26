import { useEffect, useRef } from 'react';

export function useCentinela(alVer: () => void, habilitado: boolean) {
  const referencia = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const nodo = referencia.current;
    if (!nodo || !habilitado) return;
    const observador = new IntersectionObserver(
      ([entrada]) => {
        if (entrada?.isIntersecting) alVer();
      },
      { rootMargin: '600px' }
    );
    observador.observe(nodo);
    return () => observador.disconnect();
  }, [alVer, habilitado]);

  return referencia;
}
