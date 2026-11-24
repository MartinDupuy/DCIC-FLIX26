import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { useIdioma } from '../contextos/IdiomaContext';

interface MenuGenerosProps {
  generos: string[];
  seleccionado: string | null;
  onSeleccionar: (genero: string | null) => void;
}

const itemClase =
  'flex cursor-pointer items-center justify-between gap-6 rounded-sm px-3 py-2 text-sm text-fg-muted outline-none data-[highlighted]:bg-surface-hover data-[highlighted]:text-fg data-[state=checked]:font-semibold data-[state=checked]:text-fg';

export function MenuGeneros({ generos, seleccionado, onSeleccionar }: MenuGenerosProps) {
  const { t, traducirGenero } = useIdioma();

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger className="inline-flex items-center gap-2 rounded-sm border border-line bg-surface px-3 py-2 text-sm font-medium text-fg transition-colors duration-150 hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg data-[state=open]:bg-surface-hover">
        {seleccionado ? traducirGenero(seleccionado) : t('todos_los_generos')}
        <svg
          viewBox="0 0 24 24"
          className="size-4"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.5"
          aria-hidden="true"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={8}
          className="z-50 max-h-80 min-w-52 animate-menu-in overflow-y-auto rounded-md border border-line bg-surface p-1 shadow-card motion-reduce:animate-none"
        >
          <DropdownMenu.RadioGroup
            value={seleccionado ?? ''}
            onValueChange={(valor) => onSeleccionar(valor === '' ? null : valor)}
          >
            <DropdownMenu.RadioItem value="" className={itemClase}>
              {t('todos_los_generos')}
              <DropdownMenu.ItemIndicator>
                <span aria-hidden="true" className="size-1.5 rounded-full bg-accent" />
              </DropdownMenu.ItemIndicator>
            </DropdownMenu.RadioItem>
            {generos.map((genero) => (
              <DropdownMenu.RadioItem key={genero} value={genero} className={itemClase}>
                {traducirGenero(genero)}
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
