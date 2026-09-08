/**
 * CarbonCraft Inbox - Mobile List Header
 *
 * Compact top bar for the mobile conversation list (replaces the old plain title
 * + floating filter button):
 * - hamburger → opens the app drawer
 * - folder picker → current folder + count, tap to switch (Unassigned/Mine/All/Resolved)
 * - filter button → opens the Filters bottom sheet; shows a dot when any
 *   chip/channel/brand/tag filter is active
 *
 * Folders live here so the most common action (switching queue) is one tap and
 * always visible; the sheet carries the rest (channel/brand/tags/chips).
 */

import { memo } from 'react';
import type { ReactNode } from 'react';
import {
  Menu,
  SlidersHorizontal,
  ChevronDown,
  Inbox as InboxIcon,
  User,
  Layers,
  CheckCircle2,
} from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import clsx from 'clsx';
import { useInbox } from '../contexts/InboxContext';
import { useLayout } from '../../../components/layout/Layout';
import type { InboxFolder } from '../types';

const FOLDERS: { key: InboxFolder; label: string; icon: ReactNode }[] = [
  { key: 'unassigned', label: 'Unassigned', icon: <InboxIcon className="w-4 h-4" /> },
  { key: 'mine', label: 'Mine', icon: <User className="w-4 h-4" /> },
  { key: 'all', label: 'All', icon: <Layers className="w-4 h-4" /> },
  { key: 'resolved', label: 'Resolved', icon: <CheckCircle2 className="w-4 h-4" /> },
];

interface Props {
  /** Open the Filters bottom sheet (channel / source / brand / tags / quick chips). */
  onOpenFilters: () => void;
}

function MobileListHeader({ onOpenFilters }: Props) {
  const {
    folder,
    setFolder,
    counts,
    activeChips,
    selectedChannel,
    selectedBrand,
    selectedTag,
    selectedSource,
    lockedBrand,
  } = useInbox();
  const { openDrawer } = useLayout();

  const countFor = (k: InboxFolder): number =>
    k === 'unassigned'
      ? counts.unassigned
      : k === 'mine'
        ? counts.my
        : k === 'resolved'
          ? counts.resolved
          : counts.all;

  const current = FOLDERS.find((f) => f.key === folder) ?? FOLDERS[2];
  const currentCount = countFor(current.key);

  // A filter (beyond the current folder) is narrowing the list.
  const filtersActive =
    activeChips.size > 0 ||
    !!selectedChannel ||
    (!lockedBrand && !!selectedBrand) ||
    !!selectedTag ||
    !!selectedSource;

  return (
    <header className="sticky top-0 z-40 bg-surface border-b border-hairline px-2 min-h-[3.5rem] pt-safe flex items-center gap-1">
      {/* Hamburger → app drawer */}
      <button
        onClick={openDrawer}
        className="p-2.5 text-ink-muted hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors touch-target flex items-center justify-center flex-shrink-0"
        aria-label="Open menu"
      >
        <Menu className="w-5 h-5" />
      </button>

      {/* Folder picker */}
      <Popover className="relative flex-1 min-w-0">
        <PopoverButton className="flex items-center gap-1.5 max-w-full px-2 py-2 rounded-lg hover:bg-surface-subtle active:bg-surface-inset transition-colors focus:outline-none">
          <span className="font-semibold text-ink truncate">{current.label}</span>
          {currentCount > 0 && (
            <span className="text-xs font-medium text-ink-muted tabular-nums flex-shrink-0">{currentCount}</span>
          )}
          <ChevronDown className="w-4 h-4 text-ink-faint flex-shrink-0" />
        </PopoverButton>
        <PopoverPanel
          anchor="bottom start"
          className="z-50 w-56 bg-surface rounded-xl shadow-card border border-hairline p-1 mt-1 [--anchor-gap:0.25rem]"
        >
          {({ close }) => (
            <>
              {FOLDERS.map((f) => {
                const active = f.key === folder;
                const count = countFor(f.key);
                return (
                  <button
                    key={f.key}
                    onClick={() => {
                      setFolder(f.key);
                      close();
                    }}
                    className={clsx(
                      'w-full flex items-center gap-2.5 px-2.5 py-3 rounded-lg text-sm transition-colors',
                      active ? 'bg-accent-soft text-accent font-medium' : 'text-ink-muted active:bg-surface-subtle'
                    )}
                  >
                    <span className={clsx('flex-shrink-0', active ? 'text-accent' : 'text-ink-faint')}>{f.icon}</span>
                    <span className="flex-1 text-left">{f.label}</span>
                    {count > 0 && (
                      <span
                        className={clsx(
                          'text-xs px-1.5 py-0.5 rounded-full tabular-nums',
                          active ? 'bg-accent/10 text-accent' : 'bg-surface-inset text-ink-muted'
                        )}
                      >
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
            </>
          )}
        </PopoverPanel>
      </Popover>

      {/* Filters → bottom sheet */}
      <button
        onClick={onOpenFilters}
        className="relative p-2.5 text-ink-muted hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors touch-target flex items-center justify-center flex-shrink-0"
        aria-label="Filters"
      >
        <SlidersHorizontal className="w-5 h-5" />
        {filtersActive && (
          <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-accent rounded-full ring-2 ring-surface" />
        )}
      </button>
    </header>
  );
}

export default memo(MobileListHeader);
