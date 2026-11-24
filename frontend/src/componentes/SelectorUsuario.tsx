import React, { useEffect, useRef, useState } from 'react';
import { obtenerUsuarios } from '../api/cliente';
import { useIdioma } from '../contextos/IdiomaContext';
import { useUsuario } from '../contextos/UsuarioContext';
import type { UsuarioResumen } from '../tipos';

export function SelectorUsuario(): React.ReactElement {
  const { usuarioActivo, cargandoUsuario, setUsuarioActivo } = useUsuario();
  const { t } = useIdioma();
  const [abierto, setAbierto] = useState(false);
  const [busqueda, setBusqueda] = useState('');
  const [usuarios, setUsuarios] = useState<UsuarioResumen[]>([]);
  const [cargandoLista, setCargandoLista] = useState(false);
  const contenedorRef = useRef<HTMLDivElement>(null);

  // Cerrar al hacer clic fuera
  useEffect(() => {
    function handleClickFuera(event: MouseEvent) {
      if (contenedorRef.current && !contenedorRef.current.contains(event.target as Node)) {
        setAbierto(false);
      }
    }
    if (abierto) {
      document.addEventListener('mousedown', handleClickFuera);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickFuera);
    };
  }, [abierto]);

  // Búsqueda con debounce (250ms) en el servidor para evitar congelar con 2000 usuarios (§7.3)
  useEffect(() => {
    if (!abierto) return;

    setCargandoLista(true);
    const timeout = setTimeout(() => {
      obtenerUsuarios(busqueda, 1, 25)
        .then((res) => {
          setUsuarios(res.items);
        })
        .catch(() => {
          setUsuarios([]);
        })
        .finally(() => {
          setCargandoLista(false);
        });
    }, 250);

    return () => clearTimeout(timeout);
  }, [busqueda, abierto]);

  return (
    <div className="relative" ref={contenedorRef}>
      {/* Botón trigger del selector */}
      <button
        type="button"
        onClick={() => setAbierto((prev) => !prev)}
        className="flex items-center gap-2.5 rounded-full border border-line bg-surface/80 px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:border-fg-muted hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        aria-haspopup="dialog"
        aria-expanded={abierto}
        aria-label="Seleccionar usuario activo"
      >
        <span className="flex size-6 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-white uppercase">
          {usuarioActivo?.user_name?.slice(0, 1) || usuarioActivo?.user_id?.slice(4, 6) || 'U'}
        </span>
        <div className="flex flex-col text-left">
          <span className="max-w-[120px] truncate font-semibold leading-tight text-fg">
            {cargandoUsuario ? 'Cargando...' : usuarioActivo?.user_name || usuarioActivo?.user_id || 'usr_0001'}
          </span>
          <span className="text-[10px] text-fg-subtle">
            {usuarioActivo?.user_id || 'usr_0001'}
          </span>
        </div>
        <svg
          className={`size-3 text-fg-muted transition-transform duration-200 ${abierto ? 'rotate-180' : ''}`}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {/* Menú desplegable con búsqueda */}
      {abierto && (
        <div className="absolute right-0 top-full z-50 mt-2 w-72 rounded-md border border-line bg-surface p-2 shadow-card backdrop-blur animate-menu-in">
          <div className="relative mb-2">
            <input
              type="text"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              placeholder={t('usuario_buscar_placeholder')}
              autoFocus
              className="w-full rounded border border-line bg-bg px-2.5 py-1.5 text-xs text-fg placeholder:text-fg-subtle focus:border-accent focus:outline-none"
            />
            {busqueda && (
              <button
                type="button"
                onClick={() => setBusqueda('')}
                className="absolute right-2 top-1.5 text-xs text-fg-subtle hover:text-fg"
              >
                ✕
              </button>
            )}
          </div>

          {/* Lista de usuarios con scroll */}
          <div className="max-h-56 overflow-y-auto divide-y divide-line/40">
            {cargandoLista ? (
              <div className="py-4 text-center text-xs text-fg-subtle">{t('usuario_buscando')}</div>
            ) : usuarios.length === 0 ? (
              <div className="py-4 text-center text-xs text-fg-subtle">{t('usuario_no_encontrado')}</div>
            ) : (
              usuarios.map((u) => {
                const seleccionado = usuarioActivo?.user_id === u.user_id;
                return (
                  <button
                    key={u.user_id}
                    type="button"
                    onClick={() => {
                      setUsuarioActivo(u);
                      setAbierto(false);
                    }}
                    className={`flex w-full items-center justify-between px-2.5 py-2 text-left text-xs transition-colors hover:bg-surface-hover ${
                      seleccionado ? 'bg-surface-hover/80 font-bold text-accent' : 'text-fg'
                    }`}
                  >
                    <div className="flex flex-col truncate pr-2">
                      <span className="truncate">{u.user_name || u.user_id}</span>
                      <span className="text-[10px] text-fg-subtle font-normal">{u.user_id}</span>
                    </div>
                    {u.reviews_count > 0 && (
                      <span className="shrink-0 rounded bg-line px-1.5 py-0.5 text-[10px] text-fg-muted font-normal">
                        {u.reviews_count}{' '}
                        {u.reviews_count === 1 ? t('resena_singular') : t('resena_plural')}
                      </span>
                    )}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
