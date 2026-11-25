import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { obtenerHistorialUsuario } from '../api/cliente';
import { useIdioma } from '../contextos/IdiomaContext';
import { useUsuario } from '../contextos/UsuarioContext';
import type { Resena } from '../tipos';

export default function HistorialUsuario(): React.ReactElement {
  const { usuarioActivo, cargandoUsuario } = useUsuario();
  const { t } = useIdioma();
  const [pagina, setPagina] = useState(1);
  const pageSize = 15;

  const userId = usuarioActivo?.user_id;

  const { data, isLoading, isError } = useQuery({
    queryKey: ['historial-usuario', userId, pagina],
    queryFn: () => obtenerHistorialUsuario(userId!, pagina, pageSize),
    enabled: Boolean(userId),
  });

  return (
    <div className="min-h-screen px-gutter py-8 max-w-5xl mx-auto">
      {/* Cabecera del Perfil */}
      <div className="rounded-md border border-line bg-surface p-6 shadow-card mb-8">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <span className="flex size-14 items-center justify-center rounded-full bg-accent text-2xl font-black text-white uppercase shadow-md">
              {usuarioActivo?.user_name?.slice(0, 1) || usuarioActivo?.user_id?.slice(4, 6) || 'U'}
            </span>
            <div>
              <h1 className="text-2xl font-black text-fg">
                {cargandoUsuario ? t('historial_cargando') : usuarioActivo?.user_name || usuarioActivo?.user_id || 'usr_0001'}
              </h1>
              <p className="text-xs text-fg-subtle mt-0.5">
                {t('historial_id_canonico')} <span className="font-mono text-fg-muted">{usuarioActivo?.user_id || 'usr_0001'}</span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto rounded bg-bg px-3 py-1.5 border border-line text-xs font-semibold text-fg-muted">
            <span>{t('historial_total')}</span>
            <strong className="text-fg text-sm">{data?.total ?? usuarioActivo?.reviews_count ?? 0}</strong>
          </div>
        </div>
      </div>

      {/* Historial de Reseñas */}
      <section aria-label="Historial de valoraciones emitidas">
        <h2 className="flex items-center gap-2 text-xl font-bold text-fg mb-4">
          <span aria-hidden="true" className="h-5 w-1 bg-accent" />
          {t('historial_titulo')}
        </h2>

        {isLoading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-24 w-full rounded bg-surface animate-pulse" />
            ))}
          </div>
        ) : isError ? (
          <div className="rounded-md border border-line bg-surface p-8 text-center text-sm text-fg-muted">
            {t('historial_error')}
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="rounded-md border border-line bg-surface p-12 text-center text-fg-muted">
            <span className="text-4xl block mb-2" role="img" aria-label="Sin opiniones">
              ✍️
            </span>
            <p className="font-semibold text-fg">{t('historial_vacio_titulo')}</p>
            <p className="text-xs text-fg-subtle mt-1 max-w-sm mx-auto">
              {t('historial_vacio_desc')}
            </p>
            <Link
              to="/"
              className="mt-5 inline-flex rounded-sm bg-accent px-4 py-2 text-xs font-bold uppercase tracking-wider text-white hover:bg-accent-hover transition-colors"
            >
              {t('historial_explorar_btn')}
            </Link>
          </div>
        ) : (
          <div className="space-y-3">
            {data.items.map((r: Resena) => (
              <article
                key={r.id}
                className="rounded-sm border border-line bg-surface p-4 transition-colors hover:bg-surface-hover"
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {r.movie_title ? (
                        <Link
                          to={`/pelicula/${r.movie_id}`}
                          className="font-bold text-sm text-fg hover:text-accent transition-colors underline-offset-2 hover:underline break-words min-w-0"
                        >
                          {t('historial_pelicula')}: {r.movie_title}
                        </Link>
                      ) : (
                        <span className="font-bold text-sm text-fg-muted break-words min-w-0">
                          {t('historial_pelicula_no_disponible')}
                        </span>
                      )}
                      {r.rating !== null && r.rating !== undefined && (
                        <span className="shrink-0 rounded-sm bg-accent/20 px-2 py-0.5 text-xs font-bold text-accent-fg">
                          ★ {r.rating} / 5
                        </span>
                      )}
                    </div>
                    {r.date && (
                      <time className="text-[11px] text-fg-subtle block mt-0.5">
                        {typeof r.date === 'string' ? r.date.slice(0, 10) : ''}
                      </time>
                    )}
                  </div>
                </div>

                {r.comment && (
                  <p className="mt-2.5 text-sm leading-relaxed text-fg-muted">
                    {r.comment}
                  </p>
                )}
              </article>
            ))}
          </div>
        )}

        {/* Paginador */}
        {data && data.total_pages > 1 && (
          <div className="mt-6 flex items-center justify-between border-t border-line pt-4 text-xs">
            <span className="text-fg-muted">
              Página {data.page} de {data.total_pages}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={data.page <= 1}
                onClick={() => setPagina((p) => Math.max(1, p - 1))}
                className="rounded border border-line bg-surface px-3 py-1.5 font-semibold text-fg hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none transition-colors"
              >
                Anterior
              </button>
              <button
                type="button"
                disabled={data.page >= data.total_pages}
                onClick={() => setPagina((p) => p + 1)}
                className="rounded border border-line bg-surface px-3 py-1.5 font-semibold text-fg hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none transition-colors"
              >
                Siguiente
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
