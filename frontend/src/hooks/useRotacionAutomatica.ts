import { useEffect, useState } from 'react';

export const INTERVALO_HERO_MS = 5000;

interface UseRotacionAutomaticaParams {
  total: number;
  intervaloMs?: number;
  pausado?: boolean;
}

export function useRotacionAutomatica({
  total,
  intervaloMs = INTERVALO_HERO_MS,
  pausado = false,
}: UseRotacionAutomaticaParams) {
  const [indice, setIndice] = useState(0);
  const [visible, setVisible] = useState(() =>
    typeof document !== 'undefined' ? document.visibilityState === 'visible' : true
  );
  const [reducedMotion, setReducedMotion] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  useEffect(() => {
    const onVisibilityChange = () => {
      setVisible(document.visibilityState === 'visible');
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = (e: MediaQueryListEvent) => {
      setReducedMotion(e.matches);
    };
    mediaQuery.addEventListener('change', onChange);
    return () => {
      mediaQuery.removeEventListener('change', onChange);
    };
  }, []);

  const rotacionActiva = total > 1 && !pausado && visible && !reducedMotion;

  useEffect(() => {
    if (!rotacionActiva) return;

    const timer = setTimeout(() => {
      setIndice((prev) => (prev + 1) % total);
    }, intervaloMs);

    return () => {
      clearTimeout(timer);
    };
  }, [indice, rotacionActiva, total, intervaloMs]);

  const irA = (nuevoIndice: number) => {
    setIndice(nuevoIndice);
  };

  const indiceSeguro = total > 0 ? indice % total : 0;

  return {
    indice: indiceSeguro,
    irA,
  };
}
