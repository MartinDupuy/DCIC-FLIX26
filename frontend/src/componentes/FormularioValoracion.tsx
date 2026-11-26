import React, { useState } from 'react';
import { enviarInteraccion } from '../api/cliente';
import { useIdioma } from '../contextos/IdiomaContext';
import { useUsuario } from '../contextos/UsuarioContext';
import { useEstadoSistema } from '../hooks/useEstadoSistema';
import type { Resena } from '../tipos';

interface FormularioValoracionProps {
  movieId: string;
  onReviewEnviada: (review: Resena) => void;
}

const TRASH_PATTERNS = new Set([
  'n/a',
  'na',
  '-',
  '--',
  '---',
  'asdf',
  'prueba',
  'no comment',
  'sin comentario',
  'no hay comentario',
  'ok',
  'nice',
  'good',
  'idk',
  'movie',
  '1234',
]);

function generarUUID(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function FormularioValoracion({
  movieId,
  onReviewEnviada,
}: FormularioValoracionProps): React.ReactElement {
  const { usuarioActivo } = useUsuario();
  const { data: estadoSistema } = useEstadoSistema();
  const { t } = useIdioma();

  const [calificacion, setCalificacion] = useState<number>(5);
  const [comentario, setComentario] = useState('');
  const [hoverRating, setHoverRating] = useState<number | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [errorValidacion, setErrorValidacion] = useState<string | null>(null);

  // E4-P4: Bloqueo del formulario mientras el sistema no esté en ready
  const estaListo = estadoSistema?.phase === 'ready';

  const validarFormulario = (): string | null => {
    const texto = comentario.trim();
    if (calificacion < 1 || calificacion > 5) {
      return 'Debes seleccionar una calificación de 1 a 5 estrellas';
    }
    if (texto.length < 10) {
      return 'El comentario debe tener al menos 10 caracteres no vacíos';
    }
    if (texto.length > 1000) {
      return 'El comentario no puede exceder los 1000 caracteres';
    }
    if (TRASH_PATTERNS.has(texto.toLowerCase()) || /^[^\w\s]+$/.test(texto)) {
      return 'El comentario debe contener opiniones o análisis cinematográfico con sentido';
    }
    return null;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorValidacion(null);

    if (!estaListo) {
      setErrorValidacion('Las valoraciones están pausadas hasta que el sistema esté listo');
      return;
    }

    if (!usuarioActivo) {
      setErrorValidacion('Debes seleccionar un usuario activo para votar');
      return;
    }

    const error = validarFormulario();
    if (error) {
      setErrorValidacion(error);
      return;
    }

    setEnviando(true);
    const idempotencyKey = generarUUID();

    try {
      const resp = await enviarInteraccion({
        user_id: usuarioActivo.user_id,
        movie_id: movieId,
        rating: calificacion,
        comment: comentario.trim(),
        idempotency_key: idempotencyKey,
      });

      const interactionId = resp.interaction_id || idempotencyKey;

      // Crear reseña optimista en cola para reconciliar por interaction_id (RO-1)
      const reviewOptimista: Resena = {
        id: interactionId,
        interaction_id: interactionId,
        movie_id: movieId,
        user_id: usuarioActivo.user_id,
        user_name: usuarioActivo.user_name || usuarioActivo.user_id,
        rating: calificacion,
        comment: comentario.trim(),
        date: new Date().toISOString(),
      };

      onReviewEnviada(reviewOptimista);
      setComentario('');
    } catch (err) {
      setErrorValidacion(err instanceof Error ? err.message : 'Error al enviar valoración');
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="rounded-md border border-line bg-surface p-6 shadow-card mb-8">
      <div className="flex items-center justify-between border-b border-line pb-4 mb-4">
        <div>
          <h3 className="text-lg font-bold text-fg">{t('valora_titulo')}</h3>
          <p className="text-xs text-fg-muted mt-0.5">
            {t('participando_como')}{' '}
            <span className="font-semibold text-accent">
              {usuarioActivo?.user_name || usuarioActivo?.user_id || 'usr_0001'}
            </span>
          </p>
        </div>

        {/* Indicador de estado del sistema (§4.A.3) */}
        {!estaListo && (
          <span className="rounded bg-accent/20 px-2.5 py-1 text-xs font-semibold text-accent-fg border border-accent/40 animate-pulse">
            {t('inicializando')} ({estadoSistema?.phase || 'esperando'})
          </span>
        )}
      </div>

      {/* Alerta de bloqueo explicativo (§7.6) */}
      {!estaListo && (
        <div className="rounded border border-line/60 bg-bg/80 p-3.5 mb-5 text-xs text-fg-muted flex items-start gap-3">
          <span className="text-base leading-none">⏳</span>
          <div>
            <p className="font-semibold text-fg">{t('valoracion_en_pausa_titulo')}</p>
            <p className="mt-0.5">
              {t('valoracion_en_pausa_desc')}{' '}
              <strong className="text-accent">{estadoSistema?.phase}</strong> ({estadoSistema?.progress || 0}%).{' '}
              {t('valoracion_en_pausa_fin')}
            </p>
          </div>
        </div>
      )}

      {errorValidacion && (
        <div className="rounded border border-accent/60 bg-accent/10 p-3 mb-4 text-xs font-medium text-accent-fg">
          {errorValidacion}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Selector interactivo de estrellas (1..5) */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-fg-subtle mb-1.5">
            {t('calificacion_estrellas')}
          </label>
          <div
            className="flex items-center gap-1.5"
            role="radiogroup"
            aria-label={t('calificacion_estrellas')}
          >
            {[1, 2, 3, 4, 5].map((estrella) => {
              const activa = (hoverRating ?? calificacion) >= estrella;
              return (
                <button
                  key={estrella}
                  type="button"
                  disabled={!estaListo || enviando}
                  onClick={() => setCalificacion(estrella)}
                  onMouseEnter={() => setHoverRating(estrella)}
                  onMouseLeave={() => setHoverRating(null)}
                  className={`text-2xl transition-transform duration-100 hover:scale-110 disabled:opacity-40 disabled:pointer-events-none ${
                    activa ? 'text-accent' : 'text-line'
                  }`}
                  aria-label={`${estrella} ${t('estrellas_aria')}`}
                >
                  ★
                </button>
              );
            })}
            <span className="ml-2 text-sm font-bold text-fg">
              {hoverRating ?? calificacion} / 5
            </span>
          </div>
        </div>

        {/* Campo de comentario con contador de caracteres */}
        <div>
          <div className="flex justify-between items-center mb-1.5">
            <label htmlFor="comentario-input" className="text-xs font-semibold uppercase tracking-wider text-fg-subtle">
              {t('critica_opinion')}
            </label>
            <span
              className={`text-[11px] ${
                comentario.trim().length < 10
                  ? 'text-accent'
                  : comentario.trim().length > 1000
                  ? 'text-accent'
                  : 'text-fg-subtle'
              }`}
            >
              {comentario.trim().length} / 1000
            </span>
          </div>
          <textarea
            id="comentario-input"
            rows={3}
            disabled={!estaListo || enviando}
            value={comentario}
            onChange={(e) => setComentario(e.target.value)}
            placeholder={
              estaListo
                ? t('placeholder_resena')
                : t('placeholder_resena_pausa')
            }
            className="w-full rounded border border-line bg-bg p-3 text-sm text-fg placeholder:text-fg-subtle focus:border-accent focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed"
          />
        </div>

        {/* Botón de envío */}
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={!estaListo || enviando || comentario.trim().length < 10}
            className="rounded-sm bg-accent px-6 py-2.5 text-xs font-bold uppercase tracking-wider text-white transition-colors duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-40 disabled:pointer-events-none"
          >
            {enviando ? t('enviando_interaccion') : t('btn_publicar_resena')}
          </button>
        </div>
      </form>
    </div>
  );
}
