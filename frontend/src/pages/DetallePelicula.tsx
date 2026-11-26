import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  obtenerDetallePelicula,
  obtenerPeliculasSimilares,
  obtenerResenasPelicula,
} from '../api/cliente';
import { EsqueletoTarjeta } from '../componentes/EsqueletoTarjeta';
import { FilaSimilares } from '../componentes/FilaSimilares';
import { FormularioValoracion } from '../componentes/FormularioValoracion';
import { Poster } from '../componentes/Poster';
import { useIdioma } from '../contextos/IdiomaContext';
import { useConfirmacionResena } from '../hooks/useConfirmacionResena';
import { useEstadoSistema } from '../hooks/useEstadoSistema';
import { useTraduccionPelicula } from '../hooks/useTraduccionPelicula';
import type { ItemTraduccion, ResultadoItemTraduccion } from '../tipos';

export default function DetallePelicula() {
  const { id } = useParams<{ id: string }>();
  const [paginaResenas, setPaginaResenas] = useState(1);
  const [criterioOrden, setCriterioOrden] = useState<
    'date_desc' | 'date_asc' | 'rating_desc' | 'rating_asc'
  >('date_desc');
  const {
    resenaEnCola,
    estado: estadoConfirmacion,
    iniciarSeguimiento,
    verificarDeNuevo,
    descartar,
  } = useConfirmacionResena(id);
  const [mostrarOriginal, setMostrarOriginal] = useState<Record<string, boolean>>({});

  const { idioma, esOriginal, idiomaActualInfo, t, traducirListaGeneros } = useIdioma();

  const toggleOriginal = (itemId: string) => {
    setMostrarOriginal((prev) => ({ ...prev, [itemId]: !prev[itemId] }));
  };

  const [sortBy, sortDir] = criterioOrden.split('_') as [
    'date' | 'rating',
    'asc' | 'desc',
  ];

  // Estado del recomendador según polling del sistema (§7.5, Commit 11)
  const { data: estadoSistema } = useEstadoSistema();
  const recommenderReady = Boolean(estadoSistema?.recommender_ready);

  // Consulta de detalle de película
  const {
    data: pelicula,
    isLoading: cargandoPelicula,
    isError: errorPelicula,
  } = useQuery({
    queryKey: ['pelicula', id],
    queryFn: () => obtenerDetallePelicula(id!),
    enabled: Boolean(id),
  });

  // Consulta de películas similares por contenido (§7.5, Commit 11)
  const {
    data: similares = [],
    isLoading: cargandoSimilares,
    isError: errorSimilares,
    error: errSimilares,
    refetch: reintentarSimilares,
  } = useQuery({
    queryKey: ['similares', id],
    queryFn: () => (id ? obtenerPeliculasSimilares(id, 12) : Promise.resolve([])),
    enabled: Boolean(id && pelicula && recommenderReady),
    staleTime: 60_000,
  });

  // Consulta de críticas paginadas
  const {
    data: resenasData,
    isLoading: cargandoResenas,
    isError: errorResenas,
  } = useQuery({
    queryKey: ['resenas', id, paginaResenas, sortBy, sortDir],
    queryFn: () => obtenerResenasPelicula(id!, paginaResenas, 10, sortBy, sortDir),
    enabled: Boolean(id && pelicula),
  });

  const sinopsis =
    pelicula?.fullplot || pelicula?.plot || 'No hay sinopsis disponible para esta película.';

  // Bloque 1: Sinopsis y trama (E6a-P2)
  const itemsSinopsis = useMemo<ItemTraduccion[]>(() => {
    if (!pelicula || !sinopsis || sinopsis === 'No hay sinopsis disponible para esta película.') {
      return [];
    }
    return [{ id: 'synopsis', text: sinopsis }];
  }, [pelicula, sinopsis]);

  // Bloque 2: Reseñas por página (E6a-P2)
  const itemsResenas = useMemo<ItemTraduccion[]>(() => {
    if (!resenasData?.items) return [];
    const items: ItemTraduccion[] = [];
    for (const r of resenasData.items) {
      if (r.comment && r.comment.trim()) {
        items.push({ id: `rev_${r.id}`, text: r.comment.trim() });
      }
    }
    return items;
  }, [resenasData?.items]);

  const protectedTerms = useMemo(() => {
    if (!pelicula) return [];
    const terms: string[] = [];
    if (pelicula.title) terms.push(pelicula.title);
    if (pelicula.directors) terms.push(...pelicula.directors);
    if (pelicula.cast) terms.push(...pelicula.cast.slice(0, 10));
    return terms.filter(Boolean);
  }, [pelicula]);

  // Invocación incondicional de hooks de traducción por bloque (E6a-P2, E6a-P3)
  const {
    mapaTraducciones: mapaSinopsis,
    cargandoTraduccion: cargandoSinopsis,
    errorTraduccion: errorSinopsis,
  } = useTraduccionPelicula({
    movieId: id || '',
    tipoBloque: 'sinopsis',
    idioma,
    items: itemsSinopsis,
    protectedTerms,
    habilitado: Boolean(pelicula && estadoSistema?.services?.llm === 'healthy'),
  });

  const { mapaTraducciones: mapaResenas } = useTraduccionPelicula({
    movieId: id || '',
    tipoBloque: `resenas_p${paginaResenas}`,
    idioma,
    items: itemsResenas,
    protectedTerms,
    habilitado: Boolean(pelicula && resenasData && estadoSistema?.services?.llm === 'healthy'),
  });

  // Mapa unificado de traducciones
  const mapaTraducciones = useMemo(() => {
    const map = new Map<string, ResultadoItemTraduccion>();
    mapaSinopsis.forEach((v, k) => map.set(k, v));
    mapaResenas.forEach((v, k) => map.set(k, v));
    return map;
  }, [mapaSinopsis, mapaResenas]);

  const cargandoTraduccion = cargandoSinopsis;
  const errorTraduccion = errorSinopsis;

  if (cargandoPelicula) {
    return (
      <div className="px-gutter py-12">
        <div className="flex flex-col gap-8 md:flex-row">
          <div className="w-full sm:w-64 md:w-80 shrink-0">
            <EsqueletoTarjeta />
          </div>
          <div className="flex-1 space-y-4">
            <div className="h-10 w-2/3 rounded-sm bg-surface animate-pulse" />
            <div className="h-6 w-1/3 rounded-sm bg-surface animate-pulse" />
            <div className="h-24 w-full rounded-sm bg-surface animate-pulse" />
          </div>
        </div>
      </div>
    );
  }

  if (errorPelicula || !pelicula) {
    return (
      <div className="px-gutter py-20 text-center">
        <div className="mx-auto max-w-md rounded-md border border-line bg-surface p-8 shadow-card">
          <span className="text-4xl" role="img" aria-label="Película no disponible">
            🎬
          </span>
          <h1 className="mt-4 text-2xl font-bold text-fg">{t('pelicula_no_disponible')}</h1>
          <p className="mt-2 text-sm text-fg-muted">
            {t('pelicula_no_disponible_desc')}
          </p>
          <Link
            to="/"
            className="mt-6 inline-flex rounded-sm bg-accent px-5 py-2.5 text-sm font-semibold text-fg transition-colors duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            {t('btn_volver_catalogo')}
          </Link>
        </div>
      </div>
    );
  }

  const generosTexto = traducirListaGeneros(pelicula.genres);

  const duracionTexto = pelicula.runtime ? `${pelicula.runtime} min` : null;

  const traduccionSinopsis = mapaTraducciones.get('synopsis');
  const estaTraducidaSinopsis = !esOriginal && traduccionSinopsis?.status === 'ok';
  const fallidaSinopsis =
    !esOriginal &&
    (traduccionSinopsis?.status === 'failed' || Boolean(errorTraduccion));
  const textoSinopsisMostrar =
    mostrarOriginal['synopsis'] ||
    esOriginal ||
    !traduccionSinopsis ||
    traduccionSinopsis.status !== 'ok'
      ? sinopsis
      : traduccionSinopsis.text;

  return (
    <div className="min-h-screen pb-20">
      {/* Botón de retroceso */}
      <div className="px-gutter pt-6">
        <Link
          to="/"
          className="inline-flex items-center gap-2 text-sm font-semibold text-fg-muted hover:text-fg transition-colors"
        >
          <svg
            viewBox="0 0 24 24"
            className="size-4"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            aria-hidden="true"
          >
            <path d="M19 12H5M12 19l-7-7 7-7" />
          </svg>
          <span>{t('btn_volver_catalogo')}</span>
        </Link>
      </div>

      {/* Ficha técnica principal */}
      <section className="relative px-gutter pt-6">
        <div className="flex flex-col gap-8 md:flex-row md:items-start">
          {/* Póster */}
          <div className="w-full max-w-[280px] shrink-0 self-center md:self-start">
            <Poster
              src={pelicula.poster}
              titulo={pelicula.title}
              prioridad
              className="rounded-sm shadow-card"
            />
          </div>

          {/* Información y sinopsis */}
          <div className="flex-1">
            <h1 className="text-3xl sm:text-4xl lg:text-5xl font-extrabold tracking-tight text-fg">
              {pelicula.title || 'Sin título'}
            </h1>

            {/* Metadatos */}
            <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm font-medium text-fg-muted">
              {pelicula.year && <span>{pelicula.year}</span>}
              {duracionTexto && <span>{duracionTexto}</span>}
              {generosTexto && <span>{generosTexto}</span>}
              {pelicula.rated && (
                <span className="rounded-sm border border-line px-1.5 py-0.5 text-xs font-bold text-fg">
                  {pelicula.rated}
                </span>
              )}
              {pelicula.imdb_rating && (
                <span className="flex items-center gap-1 rounded-sm bg-surface px-2 py-0.5 text-xs font-bold text-ok">
                  ★ {pelicula.imdb_rating}
                </span>
              )}
            </div>

            {/* Sinopsis */}
            <div className="mt-6">
              <div className="flex items-center justify-between gap-4">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-semibold uppercase tracking-wider text-fg-subtle">
                    {t('sinopsis_titulo')}
                  </h2>
                  {!esOriginal && cargandoTraduccion && (
                    <span className="inline-flex items-center gap-1 rounded bg-accent/10 px-2 py-0.5 text-[10px] font-bold text-accent animate-pulse">
                      <span className="size-1.5 rounded-full bg-accent animate-ping" />
                      {t('traduciendo_a')} {idiomaActualInfo.nombre}...
                    </span>
                  )}
                  {!esOriginal && estaTraducidaSinopsis && !mostrarOriginal['synopsis'] && (
                    <span className="rounded bg-accent/20 px-2 py-0.5 text-[10px] font-bold text-accent-fg">
                      {idiomaActualInfo.nombre}
                    </span>
                  )}
                  {fallidaSinopsis && (
                    <span
                      className="rounded bg-surface-hover px-2 py-0.5 text-[10px] font-medium text-fg-subtle"
                      title="No se pudo traducir este bloque. Mostrando texto original."
                    >
                      {t('traduccion_no_disponible')}
                    </span>
                  )}
                </div>

                {!esOriginal && estaTraducidaSinopsis && (
                  <button
                    type="button"
                    onClick={() => toggleOriginal('synopsis')}
                    className="text-xs font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent"
                  >
                    {mostrarOriginal['synopsis'] ? t('btn_ver_traduccion') : t('btn_ver_original')}
                  </button>
                )}
              </div>

              <p className="mt-2 text-base leading-relaxed text-fg max-w-3xl">
                {textoSinopsisMostrar}
              </p>
            </div>

            {/* Ficha técnica: Reparto, Directores, Escritores, Países */}
            <dl className="mt-8 grid grid-cols-1 gap-y-3 sm:grid-cols-2 text-sm max-w-2xl border-t border-line pt-6">
              {pelicula.directors && pelicula.directors.length > 0 && (
                <div>
                  <dt className="text-xs uppercase font-semibold text-fg-subtle">{t('meta_direccion')}</dt>
                  <dd className="mt-0.5 text-fg font-medium">{pelicula.directors.join(', ')}</dd>
                </div>
              )}
              {pelicula.cast && pelicula.cast.length > 0 && (
                <div>
                  <dt className="text-xs uppercase font-semibold text-fg-subtle">{t('meta_reparto')}</dt>
                  <dd className="mt-0.5 text-fg font-medium">{pelicula.cast.join(', ')}</dd>
                </div>
              )}
              {pelicula.writers && pelicula.writers.length > 0 && (
                <div>
                  <dt className="text-xs uppercase font-semibold text-fg-subtle">{t('meta_guion')}</dt>
                  <dd className="mt-0.5 text-fg font-medium">{pelicula.writers.join(', ')}</dd>
                </div>
              )}
              {pelicula.countries && pelicula.countries.length > 0 && (
                <div>
                  <dt className="text-xs uppercase font-semibold text-fg-subtle">{t('meta_pais')}</dt>
                  <dd className="mt-0.5 text-fg font-medium">{pelicula.countries.join(', ')}</dd>
                </div>
              )}
            </dl>
          </div>
        </div>
      </section>

      {/* Sección de películas similares (§7.5, Commit 11) */}
      <FilaSimilares
        similares={similares}
        cargando={cargandoSimilares}
        esperandoRecomendador={!recommenderReady}
        error={errorSimilares ? (errSimilares as Error) : null}
        onReintentar={() => reintentarSimilares()}
      />

      {/* Sección de críticas y reseñas */}
      <section className="px-gutter pt-14" aria-label="Críticas y reseñas">
        <div className="border-t border-line pt-8">
          {/* Formulario unificado de valoración (§7.4, E4-P6, E4-P7) */}
          <FormularioValoracion
            movieId={id!}
            onReviewEnviada={iniciarSeguimiento}
          />

          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <h2 className="flex items-center gap-2 text-2xl font-bold text-fg">
              <span aria-hidden="true" className="h-6 w-1 bg-accent" />
              {t('criticas_titulo')} ({resenasData?.total ?? 0})
            </h2>

            {/* Selector de ordenamiento */}
            <div className="flex items-center gap-2 text-sm text-fg-muted">
              <label htmlFor="orden-resenas" className="shrink-0">{t('ordenar_por')}</label>
              <select
                id="orden-resenas"
                value={criterioOrden}
                onChange={(e) => {
                  setCriterioOrden(
                    e.target.value as 'date_desc' | 'date_asc' | 'rating_desc' | 'rating_asc'
                  );
                  setPaginaResenas(1);
                }}
                className="rounded-sm border border-line bg-surface px-2.5 py-1.5 text-xs text-fg focus-visible:outline-2 focus-visible:outline-fg"
              >
                <option value="date_desc">{t('orden_recientes')}</option>
                <option value="date_asc">{t('orden_antiguas')}</option>
                <option value="rating_desc">{t('orden_mayor_puntaje')}</option>
                <option value="rating_asc">{t('orden_menor_puntaje')}</option>
              </select>
            </div>
          </div>

          {/* Listado de reseñas */}
          <div className="mt-6 space-y-4">
            {/* Reseña en cola / confirmada / vencida por interaction_id (RO-1..RO-4) */}
            {resenaEnCola && estadoConfirmacion !== 'inactiva' && (
              <article
                className={`rounded-sm border-2 bg-surface/90 p-4 shadow-md transition-all ${
                  estadoConfirmacion === 'no_confirmada'
                    ? 'border-amber-500/60'
                    : estadoConfirmacion === 'confirmada'
                    ? 'border-emerald-500/60'
                    : 'border-accent/40'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm text-fg">
                      {resenaEnCola.user_name || t('usuario_tu')}
                    </span>
                    <span className="rounded-sm bg-accent/20 px-2 py-0.5 text-xs font-bold text-accent-fg">
                      ★ {resenaEnCola.rating} / 5
                    </span>
                    {estadoConfirmacion === 'en_cola' && (
                      <span className="flex items-center gap-1 rounded bg-accent px-2 py-0.5 text-[10px] font-bold text-white uppercase tracking-wider animate-pulse">
                        <span className="size-1.5 rounded-full bg-white animate-ping" />
                        {t('resena_en_cola')}
                      </span>
                    )}
                    {estadoConfirmacion === 'confirmada' && (
                      <span className="rounded bg-emerald-600 px-2 py-0.5 text-[10px] font-bold text-white uppercase tracking-wider">
                        {t('resena_publicada')}
                      </span>
                    )}
                    {estadoConfirmacion === 'no_confirmada' && (
                      <span className="rounded bg-amber-600 px-2 py-0.5 text-[10px] font-bold text-white uppercase tracking-wider">
                        {t('resena_no_confirmada')}
                      </span>
                    )}
                  </div>
                  <time className="text-xs text-fg-subtle">{t('recien_enviado')}</time>
                </div>
                {resenaEnCola.comment && (
                  <p className="mt-2 text-sm text-fg leading-relaxed">
                    {resenaEnCola.comment}
                  </p>
                )}
                {estadoConfirmacion === 'no_confirmada' && (
                  <div className="mt-3 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={verificarDeNuevo}
                      className="rounded-sm bg-accent px-3 py-1 text-xs font-semibold text-white hover:bg-accent/90"
                    >
                      {t('resena_verificar_de_nuevo')}
                    </button>
                    <button
                      type="button"
                      onClick={descartar}
                      className="rounded-sm border border-line px-3 py-1 text-xs font-semibold text-fg-muted hover:bg-surface-hover"
                    >
                      {t('resena_descartar')}
                    </button>
                  </div>
                )}
              </article>
            )}

            {cargandoResenas ? (
              <div className="space-y-3">
                <div className="h-20 w-full rounded-sm bg-surface animate-pulse" />
                <div className="h-20 w-full rounded-sm bg-surface animate-pulse" />
              </div>
            ) : errorResenas ? (
              <div className="rounded-md border border-line bg-surface p-4 text-center text-sm text-fg-muted">
                {t('error_resenas')}
              </div>
            ) : !resenasData || resenasData.items.length === 0 ? (
              <div className="rounded-md border border-line bg-surface p-6 text-center text-sm text-fg-muted">
                {t('sin_resenas')}
              </div>
            ) : (
              resenasData.items.map((resena) => (
                <article
                  key={resena.id}
                  className="rounded-sm border border-line bg-surface p-4 transition-colors hover:bg-surface-hover"
                >
                  <div className="flex items-center justify-between gap-4">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-sm text-fg">
                        {resena.user_name || t('usuario_default')}
                      </span>
                      {resena.rating !== null &&
                      resena.rating !== undefined &&
                      resena.rating !== '' ? (
                        <span className="rounded-sm bg-accent/20 px-2 py-0.5 text-xs font-bold text-accent-fg">
                          ★ {resena.rating} / 10
                        </span>
                      ) : (
                        <span className="rounded-sm bg-surface px-2 py-0.5 text-xs text-fg-subtle">
                          {t('sin_puntaje')}
                        </span>
                      )}
                    </div>
                    {resena.date && (
                      <time className="text-xs text-fg-subtle">
                        {typeof resena.date === 'string' ? resena.date.slice(0, 10) : ''}
                      </time>
                    )}
                  </div>
                  {resena.comment && (
                    <div className="mt-2">
                      <p className="text-sm text-fg-muted leading-relaxed">
                        {mostrarOriginal[`rev_${resena.id}`] ||
                        esOriginal ||
                        mapaTraducciones.get(`rev_${resena.id}`)?.status !== 'ok'
                          ? resena.comment
                          : mapaTraducciones.get(`rev_${resena.id}`)!.text}
                      </p>
                      {!esOriginal &&
                        mapaTraducciones.get(`rev_${resena.id}`)?.status === 'ok' && (
                          <div className="mt-1.5 flex items-center justify-between">
                            <span className="text-[10px] text-fg-subtle">
                              {t('traducido_a')} {idiomaActualInfo.nombre}
                            </span>
                            <button
                              type="button"
                              onClick={() => toggleOriginal(`rev_${resena.id}`)}
                              className="text-xs font-semibold text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent"
                            >
                              {mostrarOriginal[`rev_${resena.id}`]
                                ? t('btn_ver_traduccion')
                                : t('btn_ver_original')}
                            </button>
                          </div>
                        )}
                    </div>
                  )}
                </article>
              ))
            )}
          </div>

          {/* Paginador de reseñas */}
          {resenasData && resenasData.total_pages > 1 && (
            <div className="mt-6 flex items-center justify-between border-t border-line pt-4 text-sm">
              <span className="text-xs text-fg-muted">
                {t('pagina')} {resenasData.page} {t('de')} {resenasData.total_pages}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={resenasData.page <= 1}
                  onClick={() => setPaginaResenas((p) => Math.max(1, p - 1))}
                  className="rounded-sm border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-fg transition-colors hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none"
                >
                  {t('btn_anterior')}
                </button>
                <button
                  type="button"
                  disabled={resenasData.page >= resenasData.total_pages}
                  onClick={() => setPaginaResenas((p) => p + 1)}
                  className="rounded-sm border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-fg transition-colors hover:bg-surface-hover disabled:opacity-40 disabled:pointer-events-none"
                >
                  {t('btn_siguiente')}
                </button>
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
