import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import {
  obtenerGeneros,
  obtenerPeliculas,
  obtenerRecomendacionesUsuario,
} from '../api/cliente';
import { EsqueletoTarjeta } from '../componentes/EsqueletoTarjeta';
import { Fila } from '../componentes/Fila';
import { FilaRecomendaciones } from '../componentes/FilaRecomendaciones';
import { Hero } from '../componentes/Hero';
import { MenuGeneros } from '../componentes/MenuGeneros';
import { TarjetaPelicula } from '../componentes/TarjetaPelicula';
import { useIdioma } from '../contextos/IdiomaContext';
import { useUsuario } from '../contextos/UsuarioContext';
import { useCentinela } from '../hooks/useCentinela';
import { useEstadoSistema } from '../hooks/useEstadoSistema';

const GENEROS_DESTACADOS = ['Action', 'Comedy', 'Drama', 'Sci-Fi'];

export default function Catalogo() {
  const { t, traducirGenero } = useIdioma();
  const [generoSeleccionado, setGeneroSeleccionado] = useState<string | null>(null);
  const [busqueda, setBusqueda] = useState('');
  const [busquedaDebounced, setBusquedaDebounced] = useState('');

  const { usuarioActivo } = useUsuario();
  const { data: estadoSistema } = useEstadoSistema();
  const recommenderReady = Boolean(estadoSistema?.recommender_ready);

  useEffect(() => {
    const timer = setTimeout(() => {
      setBusquedaDebounced(busqueda.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [busqueda]);

  const modoFiltrado = Boolean(generoSeleccionado || busquedaDebounced);

  // Recomendaciones para el usuario activo (§7.5, Commit 10)
  const {
    data: recomendaciones = [],
    isLoading: cargandoRecomendaciones,
    isError: errorRecomendaciones,
    error: errRecomendaciones,
    refetch: reintentarRecomendaciones,
  } = useQuery({
    queryKey: ['recomendaciones', usuarioActivo?.user_id],
    queryFn: () =>
      usuarioActivo
        ? obtenerRecomendacionesUsuario(usuarioActivo.user_id, 18)
        : Promise.resolve([]),
    enabled: Boolean(usuarioActivo && recommenderReady && !modoFiltrado),
    staleTime: 30_000,
  });

  // Consulta de géneros para el menú desplegable
  const { data: generos = [] } = useQuery({
    queryKey: ['generos'],
    queryFn: obtenerGeneros,
    staleTime: 60_000,
  });

  // Películas destacadas para el Hero y primer carrusel
  const { data: destacadasData } = useQuery({
    queryKey: ['peliculas', 'destacadas'],
    queryFn: () => obtenerPeliculas({ page: 1, page_size: 24 }),
    staleTime: 60_000,
  });

  // Carruseles por género para la vista inicial
  const { data: accionData } = useQuery({
    queryKey: ['peliculas', 'fila', 'Action'],
    queryFn: () => obtenerPeliculas({ genre: 'Action', page: 1, page_size: 18 }),
    staleTime: 60_000,
    enabled: !generoSeleccionado && !busquedaDebounced,
  });

  const { data: comediaData } = useQuery({
    queryKey: ['peliculas', 'fila', 'Comedy'],
    queryFn: () => obtenerPeliculas({ genre: 'Comedy', page: 1, page_size: 18 }),
    staleTime: 60_000,
    enabled: !generoSeleccionado && !busquedaDebounced,
  });

  const { data: scifiData } = useQuery({
    queryKey: ['peliculas', 'fila', 'Sci-Fi'],
    queryFn: () => obtenerPeliculas({ genre: 'Sci-Fi', page: 1, page_size: 18 }),
    staleTime: 60_000,
    enabled: !generoSeleccionado && !busquedaDebounced,
  });

  // Grilla paginada con scroll infinito
  const {
    data,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
    isLoading,
    isError,
    error,
  } = useInfiniteQuery({
    queryKey: ['peliculas', 'grilla', generoSeleccionado, busquedaDebounced],
    queryFn: ({ pageParam = 1 }) =>
      obtenerPeliculas({
        page: pageParam,
        page_size: 24,
        genre: generoSeleccionado || undefined,
        title_search: busquedaDebounced || undefined,
      }),
    initialPageParam: 1,
    getNextPageParam: (lastPage) =>
      lastPage.page < lastPage.total_pages ? lastPage.page + 1 : undefined,
  });

  const centinela = useCentinela(
    () => {
      if (hasNextPage && !isFetchingNextPage) {
        fetchNextPage();
      }
    },
    Boolean(hasNextPage && !isFetchingNextPage)
  );

  const peliculasGrilla = data?.pages.flatMap((pagina) => pagina.items) ?? [];
  const totalCoincidencias = data?.pages[0]?.total ?? 0;

  // Elegir película con póster para el Hero
  const peliculaHero = destacadasData?.items.find((p) => p.poster && p.title) ?? destacadasData?.items[0];

  return (
    <div className="min-h-screen pb-16">
      {/* Hero cinematográfico (solo en modo exploración sin filtros) */}
      {!modoFiltrado && peliculaHero && <Hero pelicula={peliculaHero} />}

      {/* Barra de control: Menú de géneros y búsqueda */}
      <div className={`px-gutter ${modoFiltrado ? 'pt-8' : 'pt-4'} pb-6`}>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <MenuGeneros
              generos={generos.length > 0 ? generos : GENEROS_DESTACADOS}
              seleccionado={generoSeleccionado}
              onSeleccionar={(g) => setGeneroSeleccionado(g)}
            />
            {modoFiltrado && (
              <button
                type="button"
                onClick={() => {
                  setGeneroSeleccionado(null);
                  setBusqueda('');
                  setBusquedaDebounced('');
                }}
                className="text-xs font-semibold text-fg-muted hover:text-fg underline underline-offset-4 transition-colors"
              >
                {t('limpiar_filtros')}
              </button>
            )}
          </div>

          <div className="relative w-full sm:w-72">
            <input
              type="search"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              placeholder={t('buscar_placeholder')}
              aria-label={t('buscar_placeholder')}
              maxLength={100}
              className="w-full rounded-sm border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-fg-subtle outline-none transition-colors duration-150 focus:border-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg"
            />
            {busqueda && (
              <button
                type="button"
                onClick={() => setBusqueda('')}
                aria-label="Borrar búsqueda"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-fg-muted hover:text-fg text-sm"
              >
                ✕
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Sección "Recomendadas para vos" según usuario activo (§7.5, Commit 10) */}
      {!modoFiltrado && (
        <FilaRecomendaciones
          recomendaciones={recomendaciones}
          cargando={cargandoRecomendaciones}
          esperandoRecomendador={!recommenderReady}
          error={errorRecomendaciones ? (errRecomendaciones as Error) : null}
          usuarioActivo={usuarioActivo}
          onReintentar={() => reintentarRecomendaciones()}
        />
      )}

      {/* Carruseles horizontales por género (solo en modo exploración sin filtros) */}
      {!modoFiltrado && (
        <div className="space-y-4">
          {accionData && accionData.items.length > 0 && (
            <Fila titulo={traducirGenero('Action')} peliculas={accionData.items} prioridad />
          )}
          {comediaData && comediaData.items.length > 0 && (
            <Fila titulo={traducirGenero('Comedy')} peliculas={comediaData.items} />
          )}
          {scifiData && scifiData.items.length > 0 && (
            <Fila titulo={traducirGenero('Sci-Fi')} peliculas={scifiData.items} />
          )}
        </div>
      )}

      {/* Sección de grilla (exploración completa o resultados filtrados) */}
      <section className="px-gutter pt-8" aria-label="Catálogo de películas">
        <h2 className="mb-4 flex items-center gap-2 text-xl font-semibold text-fg">
          <span aria-hidden="true" className="h-5 w-1 bg-accent" />
          {modoFiltrado
            ? `${t('resultados_busqueda')} (${totalCoincidencias})`
            : t('explorar_catalogo')}
        </h2>

        {isLoading ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
            {Array.from({ length: 12 }).map((_, i) => (
              <EsqueletoTarjeta key={i} />
            ))}
          </div>
        ) : isError ? (
          <div className="rounded-md border border-line bg-surface p-6 text-center text-fg-muted">
            <p className="text-base font-semibold text-fg">{t('error_catalogo')}</p>
            <p className="mt-1 text-sm">{error instanceof Error ? error.message : 'Error desconocido'}</p>
          </div>
        ) : peliculasGrilla.length === 0 ? (
          <div className="rounded-md border border-line bg-surface p-8 text-center text-fg-muted">
            <p className="text-base font-semibold text-fg">{t('no_se_encontraron_peliculas')}</p>
            <p className="mt-1 text-sm">{t('no_se_encontraron_peliculas_desc')}</p>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
              {peliculasGrilla.map((pelicula) => (
                <div key={pelicula.id}>
                  <TarjetaPelicula pelicula={pelicula} />
                </div>
              ))}
              {isFetchingNextPage &&
                Array.from({ length: 6 }).map((_, i) => (
                  <EsqueletoTarjeta key={`next-${i}`} />
                ))}
            </div>
            {/* Centinela de intersección para scroll infinito */}
            <div ref={centinela} aria-hidden="true" className="h-10" />
          </>
        )}
      </section>
    </div>
  );
}
