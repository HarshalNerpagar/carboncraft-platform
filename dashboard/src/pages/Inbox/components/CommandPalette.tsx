/**
 * CarbonCraft Inbox - Command Palette (Ctrl/Cmd+K)
 *
 * Fast keyboard launcher: jump to a conversation or run a view command
 * (switch folder, toggle panels, focus composer, shortcuts help).
 */

import { memo, useMemo, useState } from 'react';
import {
  Dialog,
  DialogPanel,
  Combobox,
  ComboboxInput,
  ComboboxOptions,
  ComboboxOption,
} from '@headlessui/react';
import { Search, Instagram, ChevronRight } from 'lucide-react';
import clsx from 'clsx';
import Avatar from '../../../components/Avatar';
import WhatsappIcon from '../../../components/WhatsappIcon';
import type { Conversation } from '../types';

export interface Command {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  conversations: Conversation[];
  commands: Command[];
  onJumpToConversation: (id: string) => void;
}

type Selection =
  | { type: 'conv'; id: string }
  | { type: 'cmd'; cmd: Command };

function CommandPalette({ open, onClose, conversations, commands, onJumpToConversation }: CommandPaletteProps) {
  const [query, setQuery] = useState('');

  const q = query.trim().toLowerCase();

  const matchedConversations = useMemo(() => {
    const base = !q
      ? conversations.slice(0, 6)
      : conversations.filter((c) => {
          const cust = c.customer;
          return (
            cust?.name?.toLowerCase().includes(q) ||
            cust?.phone?.toLowerCase().includes(q) ||
            cust?.instagram_username?.toLowerCase().includes(q) ||
            c.last_message?.toLowerCase().includes(q)
          );
        }).slice(0, 8);
    return base;
  }, [conversations, q]);

  const matchedCommands = useMemo(() => {
    if (!q) return commands;
    return commands.filter((c) => c.label.toLowerCase().includes(q));
  }, [commands, q]);

  const handleSelect = (item: Selection | null) => {
    if (!item) return;
    if (item.type === 'conv') onJumpToConversation(item.id);
    else item.cmd.run();
    onClose();
  };

  const nothing = matchedConversations.length === 0 && matchedCommands.length === 0;

  return (
    <Dialog open={open} onClose={onClose} className="relative z-[60]">
      <div className="fixed inset-0 bg-ink/30" aria-hidden="true" />
      <div className="fixed inset-0 flex items-start justify-center p-4 pt-[12vh]">
        <DialogPanel className="w-full max-w-xl bg-surface rounded-xl shadow-card border border-hairline overflow-hidden">
          <Combobox<Selection | null> onChange={handleSelect} immediate>
            <div className="flex items-center gap-2 px-3 border-b border-hairline">
              <Search className="w-4 h-4 text-ink-faint flex-shrink-0" />
              <ComboboxInput
                autoFocus
                className="w-full py-3 bg-transparent text-sm text-ink placeholder:text-ink-faint focus:outline-none"
                placeholder="Search conversations or run a command…"
                displayValue={() => ''}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>

            <ComboboxOptions static className="max-h-80 overflow-y-auto py-1">
              {nothing && (
                <p className="px-3 py-6 text-sm text-ink-faint text-center">No results</p>
              )}

              {matchedConversations.length > 0 && (
                <div className="mb-1">
                  <p className="px-3 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Conversations</p>
                  {matchedConversations.map((c) => (
                    <ComboboxOption
                      key={c.id}
                      value={{ type: 'conv', id: c.id } as Selection}
                      className={({ focus }) => clsx('flex items-center gap-2.5 px-3 py-2 cursor-pointer', focus && 'bg-surface-subtle')}
                    >
                      <div className="relative flex-shrink-0">
                        <Avatar name={c.customer?.name} src={c.customer?.profile_picture_url} sizeClassName="w-7 h-7 text-xs" />
                        <span className="absolute -bottom-0.5 -right-0.5 w-3.5 h-3.5 bg-surface rounded-full flex items-center justify-center">
                          {c.channel === 'instagram'
                            ? <Instagram className="w-2.5 h-2.5 text-pink-500" />
                            : <WhatsappIcon className="w-2.5 h-2.5 text-green-500" />}
                        </span>
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="text-sm text-ink truncate">{c.customer?.name || 'Unknown'}</p>
                        {c.last_message && <p className="text-xs text-ink-faint truncate">{c.last_message}</p>}
                      </div>
                    </ComboboxOption>
                  ))}
                </div>
              )}

              {matchedCommands.length > 0 && (
                <div>
                  <p className="px-3 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Commands</p>
                  {matchedCommands.map((cmd) => (
                    <ComboboxOption
                      key={cmd.id}
                      value={{ type: 'cmd', cmd } as Selection}
                      className={({ focus }) => clsx('flex items-center gap-2.5 px-3 py-2 cursor-pointer', focus && 'bg-surface-subtle')}
                    >
                      <ChevronRight className="w-4 h-4 text-ink-faint flex-shrink-0" />
                      <span className="flex-1 text-sm text-ink">{cmd.label}</span>
                      {cmd.hint && <kbd className="text-[11px] text-ink-faint">{cmd.hint}</kbd>}
                    </ComboboxOption>
                  ))}
                </div>
              )}
            </ComboboxOptions>
          </Combobox>
        </DialogPanel>
      </div>
    </Dialog>
  );
}

export default memo(CommandPalette);
