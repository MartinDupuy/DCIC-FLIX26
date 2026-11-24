import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { useIdioma } from '../contextos/IdiomaContext';
import { useEstadoSistema } from '../hooks/useEstadoSistema';
import type { IdiomaCodigo } from '../tipos';

const itemClase =
  'flex cursor-pointer items-center justify-between gap-6 rounded-sm px-3 py-2 text-sm text-fg-muted outline-none data-[highlighted]:bg-surface-hover data-[highlighted]:text-fg data-[state=checked]:font-semibold data-[state=checked]:text-fg';

export function SelectorIdioma() {
  const { idioma, setIdioma, idiomasDisponibles, idiomaActualInfo } = useIdioma();
  const { data: estadoSistema } = useEstadoSistema();

  // Decisión C-P7: el selector responde al estado de salud de llm-service
  const llmHealthy = estadoSistema?.services?.llm === 'healthy';

  if (!llmHealthy) {
    return (
      <div
        className="inline-flex items-center gap-2 rounded-sm border border-line bg-surface/50 px-3 py-1.5 text-xs font-medium text-fg-subtle cursor-not-allowed opacity-60"
        title="El servicio de traducción (LLM) no está disponible en este momento."
        aria-disabled="true"
      >
        <svg
          viewBox="0 0 24 24"
          className="size-4 shrink-0 text-fg-subtle"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="10" />
          <line x1="2" y1="12" x2="22" y2="12" />
          <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
        </svg>
        <span>{idiomaActualInfo.nombre}</span>
        <span className="rounded bg-line px-1 text-[10px] uppercase font-bold text-fg-subtle">
          Off
        </span>
      </div>
    );
  }

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        className="inline-flex items-center gap-2 rounded-sm border border-line bg-surface px-3 py-1.5 text-xs sm:text-sm font-medium text-fg transition-colors duration-150 hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg data-[state=open]:bg-surface-hover"
        aria-label="Seleccionar idioma de traducción"
      >
        <svg
          viewBox="0 0 24 24"
          className="size-4 shrink-0 text-accent"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="10" />
          <line x1="2" y1="12" x2="22" y2="12" />
          <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
        </svg>
        <span>{idiomaActualInfo.nombre}</span>
        <svg
          viewBox="0 0 24 24"
          className="size-3.5 text-fg-subtle"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={8}
          className="z-50 max-h-80 min-w-48 animate-menu-in overflow-y-auto rounded-md border border-line bg-surface p-1 shadow-card motion-reduce:animate-none"
        >
          <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
            Idioma de traducción
          </div>
          <DropdownMenu.RadioGroup
            value={idioma}
            onValueChange={(val) => setIdioma(val as IdiomaCodigo)}
          >
            {idiomasDisponibles.map((i) => (
              <DropdownMenu.RadioItem key={i.codigo} value={i.codigo} className={itemClase}>
                <div className="flex flex-col">
                  <span>{i.nombre}</span>
                  <span className="text-[10px] text-fg-subtle">{i.nativo}</span>
                </div>
                <DropdownMenu.ItemIndicator>
                  <span aria-hidden="true" className="size-1.5 rounded-full bg-accent" />
                </DropdownMenu.ItemIndicator>
              </DropdownMenu.RadioItem>
            ))}
          </DropdownMenu.RadioGroup>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
