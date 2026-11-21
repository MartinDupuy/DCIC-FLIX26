import type { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';

export interface ItemRiel {
  a: string;
  etiqueta: string;
  icono: ReactNode;
}

interface RielNavegacionProps {
  items: ItemRiel[];
}

export function RielNavegacion({ items }: RielNavegacionProps) {
  return (
    <>
      {/* Barra vertical fija en pantallas medianas y superiores */}
      <nav
        aria-label="Navegación principal"
        className="fixed inset-y-0 left-0 z-40 hidden w-16 flex-col items-center justify-center gap-3 bg-gradient-to-r from-bg to-transparent md:flex"
      >
        {items.map((item) => (
          <NavLink
            key={item.a}
            to={item.a}
            end={item.a === '/'}
            aria-label={item.etiqueta}
            title={item.etiqueta}
            className={({ isActive }) =>
              `relative grid size-10 place-items-center rounded-md transition-colors duration-150 hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg ${
                isActive
                  ? 'text-fg after:absolute after:inset-x-2 after:-bottom-1 after:h-0.5 after:bg-accent'
                  : 'text-fg-muted'
              }`
            }
          >
            {item.icono}
          </NavLink>
        ))}
      </nav>

      {/* Barra inferior en pantallas móviles */}
      <nav
        aria-label="Navegación móvil"
        className="fixed inset-x-0 bottom-0 z-40 flex h-14 items-center justify-around border-t border-line bg-bg/95 backdrop-blur md:hidden"
      >
        {items.map((item) => (
          <NavLink
            key={item.a}
            to={item.a}
            end={item.a === '/'}
            aria-label={item.etiqueta}
            className={({ isActive }) =>
              `relative flex flex-col items-center gap-0.5 py-1 text-xs transition-colors duration-150 ${
                isActive
                  ? 'font-semibold text-fg after:absolute after:top-0 after:h-0.5 after:w-6 after:bg-accent'
                  : 'text-fg-muted'
              }`
            }
          >
            {item.icono}
            <span>{item.etiqueta}</span>
          </NavLink>
        ))}
      </nav>
    </>
  );
}
