import React, { Suspense, lazy } from 'react';
import { Routes, Route, Link } from 'react-router-dom';
import Dashboard from './pages/Dashboard';

const Audit = lazy(() => import('./pages/Audit'));

export default function App(): React.ReactElement {
  return (
    <div className="min-h-screen bg-slate-900 text-slate-100 flex flex-col font-sans">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur sticky top-0 z-50">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <Link
            to="/"
            className="flex items-center gap-2 text-xl font-bold tracking-tight text-white hover:text-indigo-400 transition-colors"
          >
            <span className="text-2xl">🎬</span>
            <span>DCIC-Flix</span>
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-8">
        <Suspense fallback={<div className="p-8 text-center text-slate-400">Cargando sección...</div>}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/audit" element={<Audit />} />
          </Routes>
        </Suspense>
      </main>

      <footer className="border-t border-slate-800 py-6 text-center text-xs text-slate-500">
        DCIC-Flix26 • Plataforma de Streaming y Recomendación • Skeleton C9
      </footer>
    </div>
  );
}
