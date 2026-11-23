import React, { createContext, useContext, useEffect, useState } from 'react';
import { obtenerUsuario } from '../api/cliente';
import type { UsuarioResumen } from '../tipos';

const CLAVE_STORAGE_USUARIO = 'dcic_flix_active_user';
const USUARIO_DEFAULT_ID = 'usr_0001';

interface UsuarioContextType {
  usuarioActivo: UsuarioResumen | null;
  cargandoUsuario: boolean;
  setUsuarioActivo: (usuario: UsuarioResumen) => void;
}

const UsuarioContext = createContext<UsuarioContextType | undefined>(undefined);

export function UsuarioProvider({ children }: { children: React.ReactNode }): React.ReactElement {
  const [usuarioActivo, setUsuarioActivoState] = useState<UsuarioResumen | null>(null);
  const [cargandoUsuario, setCargandoUsuario] = useState<boolean>(true);

  useEffect(() => {
    const idGuardado = localStorage.getItem(CLAVE_STORAGE_USUARIO) || USUARIO_DEFAULT_ID;

    obtenerUsuario(idGuardado)
      .then((u) => {
        setUsuarioActivoState(u);
      })
      .catch(() => {
        // Fallback optimista si el backend aún no está listo
        setUsuarioActivoState({
          user_id: idGuardado,
          user_name: idGuardado,
          reviews_count: 0,
        });
      })
      .finally(() => {
        setCargandoUsuario(false);
      });
  }, []);

  const setUsuarioActivo = (usuario: UsuarioResumen) => {
    setUsuarioActivoState(usuario);
    localStorage.setItem(CLAVE_STORAGE_USUARIO, usuario.user_id);
  };

  return (
    <UsuarioContext.Provider value={{ usuarioActivo, cargandoUsuario, setUsuarioActivo }}>
      {children}
    </UsuarioContext.Provider>
  );
}

export function useUsuario(): UsuarioContextType {
  const context = useContext(UsuarioContext);
  if (!context) {
    throw new Error('useUsuario debe ser utilizado dentro de un UsuarioProvider');
  }
  return context;
}
