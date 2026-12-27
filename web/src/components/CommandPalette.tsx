import * as Dialog from '@radix-ui/react-dialog';
import { Command } from 'cmdk';
import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';

import { useZones } from '../lib/queries';
import { useView } from '../lib/view';
import { PAGES } from './pages';

/** Jump anywhere with the keyboard: Ctrl or Command + K. */
export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const zones = useZones();
  const { params } = useView();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const go = (path: string, zone?: string) => {
    const next = new URLSearchParams(params);
    if (zone) next.set('zone', zone);
    void navigate({ pathname: path, search: next.toString() });
    setOpen(false);
  };

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger className="button button-quiet">
        <Search size={16} aria-hidden="true" />
        Go to
        <kbd>Ctrl K</kbd>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="palette" aria-describedby={undefined}>
          <Dialog.Title className="visually-hidden">Go to a system or page</Dialog.Title>
          <Command label="Go to a system or page" loop>
            <Command.Input placeholder="Search systems and pages" />
            <Command.List>
              <Command.Empty>Nothing matches. Try the name of an island.</Command.Empty>
              <Command.Group heading="Systems">
                {zones.data?.map((zone) => (
                  <Command.Item
                    key={zone.key}
                    value={zone.name}
                    onSelect={() => {
                      go('/forecast', zone.key);
                    }}
                  >
                    {zone.name}
                  </Command.Item>
                ))}
              </Command.Group>
              <Command.Group heading="Pages">
                {PAGES.map((page) => (
                  <Command.Item
                    key={page.path}
                    value={page.label}
                    onSelect={() => {
                      go(page.path);
                    }}
                  >
                    {page.label}
                  </Command.Item>
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
