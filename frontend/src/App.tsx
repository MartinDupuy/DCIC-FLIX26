import React, { Suspense, lazy, useMemo } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { BannerCuracion } from './componentes/BannerCuracion';
import { ChatCinefilo } from './componentes/ChatCinefilo';
import { RielNavegacion, type ItemRiel } from './componentes/RielNavegacion';
import { SelectorIdioma } from './componentes/SelectorIdioma';
import { SelectorUsuario } from './componentes/SelectorUsuario';
import { IdiomaProvider, useIdioma } from './contextos/IdiomaContext';
import { UsuarioProvider } from './contextos/UsuarioContext';
import Catalogo from './pages/Catalogo';
import DetallePelicula from './pages/DetallePelicula';

const Audit = lazy(() => import('./pages/Audit'));
const HistorialUsuario = lazy(() => import('./pages/HistorialUsuario'));

function ContenidoApp(): React.ReactElement {
  const { t } = useIdioma();

  const itemsRiel: ItemRiel[] = useMemo(
    () => [
      {
        a: '/',
        etiqueta: t('nav_inicio'),
        icono: (
          <svg
            viewBox="0 0 24 24"
            className="size-5"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
          >
            <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
            <polyline points="9 22 9 12 15 12 15 22" />
          </svg>
        ),
      },
      {
        a: '/historial',
        etiqueta: t('nav_historial'),
        icono: (
          <svg
            viewBox="0 0 24 24"
            className="size-5"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
          >
            <path d="M12 8v4l3 3" />
            <circle cx="12" cy="12" r="9" />
          </svg>
        ),
      },
    ],
    [t]
  );

  return (
    <div className="min-h-screen bg-bg text-fg flex flex-col font-sans md:pl-16 pb-14 md:pb-0">
      {/* Riel de navegación fijo (vertical en desktop, inferior en móvil) */}
      <RielNavegacion items={itemsRiel} />

      {/* Cabecera superior con logo, selector de idioma y selector de usuario */}
      <header className="sticky top-0 z-30 border-b border-line bg-bg/90 backdrop-blur">
        <div className="flex h-16 items-center justify-between px-gutter">
          <Link
            to="/"
            className="flex items-center gap-2 text-xl font-extrabold tracking-tight text-fg transition-opacity hover:opacity-80"
          >
            <span className="flex h-6 w-1 bg-accent" aria-hidden="true" />
            <span className="text-accent font-black tracking-wider text-xl">DCIC</span>
            <span className="text-fg font-light tracking-wide text-xl">FLIX</span>
          </Link>

          {/* Controles de cabecera: Idioma y Usuario Activo */}
          <div className="flex items-center gap-3">
            <SelectorIdioma />
            <SelectorUsuario />
          </div>
        </div>
      </header>

      {/* Banner reactivo de estado del ciclo de vida y curación */}
      <BannerCuracion />

      {/* Contenido principal */}
      <main className="flex-1">
        <Suspense
          fallback={
            <div className="p-12 text-center text-fg-muted">
              {t('cargando_seccion')}
            </div>
          }
        >
          <Routes>
            <Route path="/" element={<Catalogo />} />
            <Route path="/peliculas" element={<Catalogo key="peliculas" tipo="movie" />} />
            <Route path="/series" element={<Catalogo key="series" tipo="series" />} />
            <Route path="/pelicula/:id" element={<DetallePelicula />} />
            <Route path="/historial" element={<HistorialUsuario />} />
            <Route path="/audit" element={<Audit />} />
          </Routes>
        </Suspense>
      </main>

      {/* Pie de página sobrio */}
      <footer className="border-t border-line py-8 text-center text-xs text-fg-subtle">
        {t('pie_pagina')}
      </footer>

      {/* Asistente conversacional cinéfilo flotante no-modal (E6b) */}
      <ChatCinefilo />
    </div>
  );
}

export default function App(): React.ReactElement {
  return (
    <UsuarioProvider>
      <IdiomaProvider>
        <ContenidoApp />
      </IdiomaProvider>
    </UsuarioProvider>
  );
}
