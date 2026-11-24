import React, { useState, useRef, useEffect, useCallback } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { Link } from 'react-router-dom';
import { useEstadoSistema } from '../hooks/useEstadoSistema';
import { useUsuario } from '../contextos/UsuarioContext';
import { useIdioma } from '../contextos/IdiomaContext';
import { enviarMensajeChat } from '../api/cliente';
import type { MensajeChat, ChatPick } from '../tipos';

const SUGERENCIAS_INICIALES = [
  'Ciencia ficción de los 90 con giro inesperado',
  '¿Qué tienen en común Inception e Interstellar?',
];

export function ChatCinefilo(): React.ReactElement {
  const [abierto, setAbierto] = useState(false);
  const [entrada, setEntrada] = useState('');
  const [cargando, setCargando] = useState(false);
  const [mensajes, setMensajes] = useState<MensajeChat[]>([]);
  const finMensajesRef = useRef<HTMLDivElement>(null);

  const { data: estado } = useEstadoSistema();
  const { usuarioActivo } = useUsuario();
  const { idioma } = useIdioma();

  const llmSaludable = estado?.services?.llm === 'healthy';
  const catalogoEnCuracion = estado?.phase !== 'ready';

  // Mensaje de bienvenida inicial
  const inicializarChat = useCallback(() => {
    setMensajes([
      {
        id: 'msg-bienvenida',
        role: 'assistant',
        content:
          '¡Hola! Soy tu Asistente Cinéfilo. Preguntame lo que quieras sobre nuestro catálogo o pedime recomendaciones fundamentadas.',
      },
    ]);
  }, []);

  useEffect(() => {
    if (mensajes.length === 0) {
      inicializarChat();
    }
  }, [mensajes.length, inicializarChat]);

  // Auto-scroll al final en nuevos mensajes
  useEffect(() => {
    if (abierto) {
      finMensajesRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [mensajes, cargando, abierto]);

  const enviar = async (texto: string) => {
    const promptLimpio = texto.trim();
    if (!promptLimpio || cargando || !llmSaludable) return;

    const mensajeUsuario: MensajeChat = {
      id: `usr-${Date.now()}`,
      role: 'user',
      content: promptLimpio.slice(0, 800),
    };

    // Actualizar estado en memoria inmediatamente
    const nuevosMensajes = [...mensajes, mensajeUsuario];
    setMensajes(nuevosMensajes);
    setEntrada('');
    setCargando(true);

    // Preparar hasta 10 mensajes previos para el servidor (E6b-P3)
    const historialParaServidor = nuevosMensajes
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    try {
      const respuesta = await enviarMensajeChat({
        messages: historialParaServidor,
        user_name: usuarioActivo?.user_name || undefined,
        preferred_language: idioma,
      });

      const mensajeAsistente: MensajeChat = {
        id: `ast-${Date.now()}`,
        role: 'assistant',
        content: respuesta.reply,
        picks: respuesta.picks,
      };

      setMensajes((prev) => [...prev, mensajeAsistente]);
    } catch (err: unknown) {
      const mensajeError: MensajeChat = {
        id: `err-${Date.now()}`,
        role: 'assistant',
        content:
          'No pude conectarme con el servicio en este momento. Por favor, intentá nuevamente.',
        error: true,
      };
      setMensajes((prev) => [...prev, mensajeError]);
    } finally {
      setCargando(false);
    }
  };

  const manejarEnvio = (e: React.FormEvent) => {
    e.preventDefault();
    enviar(entrada);
  };

  const reintentarUltimo = () => {
    // Buscar el último mensaje del usuario para reintentarlo
    for (let i = mensajes.length - 1; i >= 0; i--) {
      if (mensajes[i].role === 'user') {
        // Remover los mensajes de error posteriores
        setMensajes((prev) => prev.slice(0, i));
        enviar(mensajes[i].content);
        break;
      }
    }
  };

  return (
    <Dialog.Root modal={false} open={abierto} onOpenChange={setAbierto}>
      {/* Botón flotante accesible en la esquina inferior derecha (E6b-P9) */}
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="fixed bottom-20 md:bottom-6 right-4 md:right-6 z-40 flex items-center gap-2.5 rounded-full bg-accent px-4 py-3 text-white shadow-xl hover:bg-accent/90 transition-transform active:scale-95 focus:outline-none focus:ring-2 focus:ring-accent focus:ring-offset-2 focus:ring-offset-bg"
          aria-label="Abrir asistente cinéfilo"
        >
          {/* Indicador de disponibilidad del servicio LLM (E6b-P8) */}
          <span
            className={`size-2.5 rounded-full transition-colors ${
              llmSaludable ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'
            }`}
            title={llmSaludable ? 'Asistente disponible' : 'Asistente no disponible'}
          />
          <svg
            className="size-5"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z"
            />
          </svg>
          <span className="font-semibold text-sm hidden sm:inline">Asistente Cinéfilo</span>
        </button>
      </Dialog.Trigger>

      <Dialog.Portal>
        {/* Contenido no-modal: hoja inferior en móvil, panel flotante en escritorio (E6b-P9) */}
        <Dialog.Content
          className="fixed z-50 flex flex-col bg-surface border border-line shadow-2xl overflow-hidden focus:outline-none
            bottom-0 inset-x-0 h-[85vh] max-h-[85vh] rounded-t-2xl
            md:bottom-6 md:right-6 md:inset-auto md:w-[440px] md:h-[620px] md:max-h-[85vh] md:rounded-2xl"
          aria-describedby="chat-description"
        >
          {/* Cabecera del chat */}
          <header className="flex items-center justify-between border-b border-line px-4 py-3 bg-surface/95 backdrop-blur">
            <div className="flex items-center gap-2">
              <span
                className={`size-2 rounded-full ${
                  llmSaludable ? 'bg-emerald-500' : 'bg-amber-500'
                }`}
                aria-hidden="true"
              />
              <Dialog.Title className="text-base font-bold text-fg">
                Asistente Cinéfilo
              </Dialog.Title>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={inicializarChat}
                className="rounded px-2 py-1 text-xs font-medium text-fg-muted hover:text-fg hover:bg-bg transition-colors"
                title="Reiniciar conversación"
              >
                Nueva conversación
              </button>
              <Dialog.Close asChild>
                <button
                  type="button"
                  className="rounded-full p-1.5 text-fg-muted hover:text-fg hover:bg-bg transition-colors"
                  aria-label="Cerrar chat"
                >
                  <svg className="size-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </Dialog.Close>
            </div>
          </header>

          <span id="chat-description" className="sr-only">
            Panel interactivo del asistente cinéfilo para consultas y recomendaciones sobre el catálogo.
          </span>

          {/* Advertencia durante el arranque en frío / curación de datos (E6b-P8) */}
          {catalogoEnCuracion && (
            <div className="bg-amber-500/10 border-b border-amber-500/20 px-3.5 py-2 text-xs text-amber-200 flex items-center gap-2">
              <svg className="size-4 shrink-0 text-amber-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
              <span>El catálogo está actualizándose; los resultados pueden ser parciales.</span>
            </div>
          )}

          {/* Lista de mensajes */}
          <div className="flex-1 overflow-y-auto p-4 space-y-4 text-sm">
            {mensajes.map((m) => {
              const esUsuario = m.role === 'user';
              return (
                <div
                  key={m.id}
                  className={`flex flex-col ${esUsuario ? 'items-end' : 'items-start'}`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-2.5 leading-relaxed ${
                      esUsuario
                        ? 'bg-accent text-white rounded-br-sm'
                        : m.error
                        ? 'bg-red-500/10 border border-red-500/30 text-red-200 rounded-bl-sm'
                        : 'bg-bg border border-line text-fg rounded-bl-sm'
                    }`}
                  >
                    <p className="whitespace-pre-wrap">{m.content}</p>

                    {/* Botón de reintento si el mensaje reportó fallo (E6b-P12) */}
                    {m.error && (
                      <button
                        type="button"
                        onClick={reintentarUltimo}
                        className="mt-2 text-xs font-semibold underline text-red-300 hover:text-white"
                      >
                        Reintentar última consulta
                      </button>
                    )}
                  </div>

                  {/* Renderizado de tarjetas de películas recomendadas (E6b-P2) */}
                  {m.picks && m.picks.length > 0 && (
                    <div className="mt-2.5 w-full space-y-2 max-w-[95%]">
                      {m.picks.map((pick: ChatPick) => (
                        <div
                          key={pick.movie_id}
                          className="flex items-center gap-3 p-2.5 rounded-xl bg-bg/80 border border-line hover:border-accent/50 transition-colors"
                        >
                          {pick.poster ? (
                            <img
                              src={pick.poster}
                              alt={pick.title}
                              className="size-14 object-cover rounded-md bg-surface shrink-0"
                              onError={(e) => {
                                (e.currentTarget as HTMLImageElement).style.display = 'none';
                              }}
                            />
                          ) : (
                            <div className="size-14 rounded-md bg-surface flex items-center justify-center text-fg-muted shrink-0 text-xs font-bold">
                              CINE
                            </div>
                          )}

                          <div className="flex-1 min-w-0">
                            <div className="flex items-baseline gap-1.5">
                              <h4 className="font-bold text-fg text-sm truncate">
                                {pick.title}
                              </h4>
                              {pick.year && (
                                <span className="text-xs text-fg-muted">
                                  ({pick.year})
                                </span>
                              )}
                            </div>
                            <p className="text-xs text-fg-muted line-clamp-2 mt-0.5">
                              {pick.justification}
                            </p>
                            <Link
                              to={`/pelicula/${pick.movie_id}`}
                              className="inline-block mt-1 text-xs font-semibold text-accent hover:underline"
                            >
                              Ver ficha →
                            </Link>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}

            {/* Sugerencias iniciales si solo está el mensaje de bienvenida */}
            {mensajes.length === 1 && !cargando && (
              <div className="pt-2 space-y-2">
                <p className="text-xs text-fg-muted font-medium">Sugerencias:</p>
                <div className="flex flex-col gap-1.5">
                  {SUGERENCIAS_INICIALES.map((sug) => (
                    <button
                      key={sug}
                      type="button"
                      onClick={() => enviar(sug)}
                      disabled={!llmSaludable}
                      className="text-left text-xs bg-bg hover:bg-bg/60 border border-line hover:border-accent/40 rounded-lg p-2.5 text-fg transition-colors disabled:opacity-50"
                    >
                      {sug}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Indicador de carga / tipeo */}
            {cargando && (
              <div className="flex items-center gap-1.5 py-2 px-3 rounded-2xl bg-bg border border-line w-fit">
                <span className="size-2 rounded-full bg-accent animate-bounce" />
                <span className="size-2 rounded-full bg-accent animate-bounce [animation-delay:0.2s]" />
                <span className="size-2 rounded-full bg-accent animate-bounce [animation-delay:0.4s]" />
              </div>
            )}

            <div ref={finMensajesRef} />
          </div>

          {/* Área de formulario de entrada */}
          <form
            onSubmit={manejarEnvio}
            className="border-t border-line p-3 bg-surface flex items-center gap-2"
          >
            <input
              type="text"
              value={entrada}
              onChange={(e) => setEntrada(e.target.value)}
              placeholder={
                llmSaludable
                  ? 'Escribí tu consulta sobre películas...'
                  : 'Asistente temporalmente no disponible'
              }
              maxLength={800}
              disabled={!llmSaludable || cargando}
              className="flex-1 rounded-xl bg-bg border border-line px-3.5 py-2.5 text-sm text-fg placeholder:text-fg-muted focus:outline-none focus:ring-1 focus:ring-accent disabled:opacity-50 disabled:cursor-not-allowed"
            />
            <button
              type="submit"
              disabled={!entrada.trim() || cargando || !llmSaludable}
              className="rounded-xl bg-accent p-2.5 text-white hover:bg-accent/90 disabled:opacity-40 disabled:cursor-not-allowed transition-all"
              aria-label="Enviar mensaje"
            >
              <svg className="size-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M14 5l7 7m0 0l-7 7m7-7H3" />
              </svg>
            </button>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
