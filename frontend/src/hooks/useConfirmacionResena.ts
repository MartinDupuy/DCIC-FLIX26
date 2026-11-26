import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';
import { obtenerHistorialUsuario } from '../api/cliente';
import type { Resena } from '../tipos';

export type EstadoConfirmacionResena =
  | 'inactiva'
  | 'en_cola'
  | 'confirmada'
  | 'no_confirmada';

const INTERVALO_SONDEO_MS = 1500;
const TIMEOUT_CONFIRMACION_MS = 30_000;
const DURACION_CONFIRMACION_VISIBLE_MS = 2500;

export function useConfirmacionResena(movieId: string | undefined) {
  const queryClient = useQueryClient();
  const [resenaEnCola, setResenaEnCola] = useState<Resena | null>(null);
  const [estado, setEstado] = useState<EstadoConfirmacionResena>('inactiva');
  const startedAtRef = useRef<number>(0);

  const iniciarSeguimiento = useCallback((nuevaResena: Resena) => {
    startedAtRef.current = Date.now();
    setResenaEnCola(nuevaResena);
    setEstado('en_cola');
  }, []);

  const verificarDeNuevo = useCallback(() => {
    if (!resenaEnCola) return;
    startedAtRef.current = Date.now();
    setEstado('en_cola');
  }, [resenaEnCola]);

  const descartar = useCallback(() => {
    setResenaEnCola(null);
    setEstado('inactiva');
  }, []);

  useEffect(() => {
    if (estado !== 'en_cola' || !resenaEnCola) {
      return;
    }

    const interactionId = resenaEnCola.interaction_id || resenaEnCola.id;
    let cancelado = false;

    const comprobarPersistencia = async () => {
      try {
        const res = await obtenerHistorialUsuario(resenaEnCola.user_id, 1, 20);
        if (cancelado) return;

        const confirmada = res.items.some(
          (item) => item.interaction_id && item.interaction_id === interactionId
        );
        if (confirmada) {
          setEstado('confirmada');
          if (movieId) {
            await queryClient.invalidateQueries({ queryKey: ['resenas', movieId] });
          }
          return;
        }
      } catch {
        // Error transitorio de red: continuar hasta vencer el timeout
      }

      if (!cancelado && Date.now() - startedAtRef.current >= TIMEOUT_CONFIRMACION_MS) {
        setEstado('no_confirmada');
      }
    };

    const intervalo = window.setInterval(comprobarPersistencia, INTERVALO_SONDEO_MS);
    const inicial = window.setTimeout(comprobarPersistencia, 400);

    return () => {
      cancelado = true;
      window.clearInterval(intervalo);
      window.clearTimeout(inicial);
    };
  }, [estado, resenaEnCola, movieId, queryClient]);

  useEffect(() => {
    if (estado !== 'confirmada') {
      return;
    }
    const timer = window.setTimeout(() => {
      setResenaEnCola(null);
      setEstado('inactiva');
    }, DURACION_CONFIRMACION_VISIBLE_MS);
    return () => window.clearTimeout(timer);
  }, [estado]);

  return {
    resenaEnCola,
    estado,
    iniciarSeguimiento,
    verificarDeNuevo,
    descartar,
  };
}
