import React, { createContext, useContext, useEffect, useState } from 'react';
import { t, traducirGenero, traducirListaGeneros } from '../i18n/mensajes';
import type { IdiomaCodigo, IdiomaInfo } from '../tipos';

const CLAVE_STORAGE_IDIOMA = 'dcic_flix_idioma';
const IDIOMA_DEFAULT: IdiomaCodigo = 'es';

export const IDIOMAS_DISPONIBLES: IdiomaInfo[] = [
  { codigo: 'es', nombre: 'Español', nativo: 'Español' },
  { codigo: 'en', nombre: 'Inglés (Original)', nativo: 'English' },
  { codigo: 'pt', nombre: 'Portugués', nativo: 'Português' },
  { codigo: 'fr', nombre: 'Francés', nativo: 'Français' },
  { codigo: 'de', nombre: 'Alemán', nativo: 'Deutsch' },
  { codigo: 'it', nombre: 'Italiano', nativo: 'Italiano' },
];

interface IdiomaContextType {
  idioma: IdiomaCodigo;
  esOriginal: boolean;
  setIdioma: (codigo: IdiomaCodigo) => void;
  idiomasDisponibles: IdiomaInfo[];
  idiomaActualInfo: IdiomaInfo;
  t: (clave: string, params?: Record<string, string | number>) => string;
  traducirGenero: (genero: string) => string;
  traducirListaGeneros: (generos: string[] | string | null | undefined) => string;
}

const IdiomaContext = createContext<IdiomaContextType | undefined>(undefined);

export function IdiomaProvider({ children }: { children: React.ReactNode }): React.ReactElement {
  const [idioma, setIdiomaState] = useState<IdiomaCodigo>(() => {
    const guardado = localStorage.getItem(CLAVE_STORAGE_IDIOMA) as IdiomaCodigo | null;
    if (guardado && IDIOMAS_DISPONIBLES.some((i) => i.codigo === guardado)) {
      return guardado;
    }
    return IDIOMA_DEFAULT;
  });

  useEffect(() => {
    localStorage.setItem(CLAVE_STORAGE_IDIOMA, idioma);
  }, [idioma]);

  const setIdioma = (nuevo: IdiomaCodigo) => {
    if (IDIOMAS_DISPONIBLES.some((i) => i.codigo === nuevo)) {
      setIdiomaState(nuevo);
    }
  };

  const idiomaActualInfo =
    IDIOMAS_DISPONIBLES.find((i) => i.codigo === idioma) || IDIOMAS_DISPONIBLES[0];

  return (
    <IdiomaContext.Provider
      value={{
        idioma,
        esOriginal: idioma === 'en',
        setIdioma,
        idiomasDisponibles: IDIOMAS_DISPONIBLES,
        idiomaActualInfo,
        t: (clave: string, params?: Record<string, string | number>) =>
          t(clave, idioma, params),
        traducirGenero: (g: string) => traducirGenero(g, idioma),
        traducirListaGeneros: (gl) => traducirListaGeneros(gl, idioma),
      }}
    >
      {children}
    </IdiomaContext.Provider>
  );
}

export function useIdioma(): IdiomaContextType {
  const context = useContext(IdiomaContext);
  if (!context) {
    throw new Error('useIdioma debe ser utilizado dentro de un IdiomaProvider');
  }
  return context;
}

