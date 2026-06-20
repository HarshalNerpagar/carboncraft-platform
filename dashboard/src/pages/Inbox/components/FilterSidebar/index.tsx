/**
 * CarbonCraft Inbox - Filter Sidebar
 *
 * Slim left rail:
 * - Primary folders (Unassigned / Mine / All / Resolved) — mutually exclusive
 * - Filter group: channel segmented control, brand pills (all-brands only),
 *   quick chips (Unreplied / Expiring), collapsible Tags
 *
 * Responsive: fixed width on desktop, full-width inside a bottom sheet on mobile.
 */

import { memo, useMemo, useCallback } from 'react';
import {
  Inbox as InboxIcon,
  User,
  Layers,
  CheckCircle2,
  Instagram,
  Tag,
  ChevronDown,
  ChevronRight,
  Loader2,
  Clock,
  AlertTriangle,
} from 'lucide-react';
import clsx from 'clsx';
import { Listbox, ListboxButton, ListboxOptions, ListboxOption } from '@headlessui/react';
import WhatsappIcon from '../../../../components/WhatsappIcon';
import { useInbox } from '../../contexts/InboxContext';
import { useTagOptions, useBrands } from '../../../../hooks/useApi';
import type { InboxFolder, QuickChip } from '../../types';

interface FilterSidebarProps {
  /** Callback when a filter is selected (for closing bottom sheet on mobile) */
  onFilterSelect?: () => void;
}

function FilterSidebar({ onFilterSelect }: FilterSidebarProps) {
  const {
    folder,
    activeChips,
    selectedTag,
    selectedBrand,
    selectedChannel,
    lockedBrand,
    expandedSections,
    counts,
    setFolder,
    toggleChip,
    setSelectedTag,
    setSelectedBrand,
    setSelectedChannel,
    toggleSection,
    isMobile,
  } = useInbox();

  const close = onFilterSelect;

  const handleFolder = useCallback((f: InboxFolder) => { setFolder(f); close?.(); }, [setFolder, close]);
  const selectChannel = useCallback((c: string | null) => { setSelectedChannel(c); close?.(); }, [setSelectedChannel, close]);
  const handleBrand = useCallback((id: string) => { setSelectedBrand(selectedBrand === id ? null : id); close?.(); }, [setSelectedBrand, selectedBrand, close]);
  const handleTag = useCallback((id: string) => { setSelectedTag(selectedTag === id ? null : id); close?.(); }, [setSelectedTag, selectedTag, close]);

  // Fetch tags + brands from API
  const { data: tagsData, isLoading: tagsLoading } = useTagOptions();
  const { data: brandsData, isLoading: brandsLoading } = useBrands();
  const brandsList = brandsData?.brands ?? [];

  const tagsList = useMemo(() => {
    if (!tagsData?.tags) return [];
    return tagsData.tags.map((tag) => ({
      id: tag.name,
      label: tag.label,
      emoji: tag.emoji || '',
    }));
  }, [tagsData?.tags]);

  return (
    <div className={clsx(
      "bg-surface flex flex-col",
      isMobile ? "w-full" : "w-56 border-r border-hairline"
    )}>
      {/* Title (hidden on mobile — the bottom sheet has its own) */}
      {!isMobile && (
        <div className="px-4 h-14 flex items-center border-b border-hairline">
          {lockedBrand ? (
            <h2 className="font-semibold text-ink flex items-center gap-2 truncate">
              <span className="w-2.5 h-2.5 rounded-full flex-shrink-0" style={{ backgroundColor: lockedBrand.color }} />
              <span className="truncate">{lockedBrand.name}</span>
            </h2>
          ) : (
            <h2 className="font-semibold text-ink">Inbox</h2>
          )}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-2 space-y-5">
        {/* Primary folders */}
        <div className="space-y-0.5">
          <FolderButton
            icon={<InboxIcon className="w-4 h-4" />}
            label="Unassigned"
            count={counts.unassigned}
            active={folder === 'unassigned'}
            onClick={() => handleFolder('unassigned')}
            emphasis
            isMobile={isMobile}
          />
          <FolderButton
            icon={<User className="w-4 h-4" />}
            label="Mine"
            count={counts.my}
            active={folder === 'mine'}
            onClick={() => handleFolder('mine')}
            isMobile={isMobile}
          />
          <FolderButton
            icon={<Layers className="w-4 h-4" />}
            label="All"
            count={counts.all}
            active={folder === 'all'}
            onClick={() => handleFolder('all')}
            isMobile={isMobile}
          />
          <FolderButton
            icon={<CheckCircle2 className="w-4 h-4" />}
            label="Resolved"
            count={counts.resolved}
            active={folder === 'resolved'}
            onClick={() => handleFolder('resolved')}
            isMobile={isMobile}
          />
        </div>

        {/* Filters */}
        <div className="space-y-3">
          <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Filter</p>

          {/* Channel dropdown */}
          <ChannelDropdown value={selectedChannel} onChange={selectChannel} />

          {/* Quick chips */}
          <div className="flex flex-wrap gap-1.5">
            <ChipButton
              active={activeChips.has('unreplied')}
              onClick={() => toggleChip('unreplied')}
              icon={<Clock className="w-3 h-3" />}
              label="Unreplied"
              count={counts.unreplied}
            />
            <ChipButton
              active={activeChips.has('expiring')}
              onClick={() => toggleChip('expiring')}
              icon={<AlertTriangle className="w-3 h-3" />}
              label="Expiring"
              count={counts.expiring}
            />
          </div>

          {/* Brand pills — only in the all-brands cockpit (route-locked views skip this) */}
          {!lockedBrand && brandsList.length > 1 && (
            <div className="space-y-1.5">
              <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Brand</p>
              {brandsLoading ? (
                <div className="flex items-center justify-center py-2">
                  <Loader2 className="w-4 h-4 animate-spin text-ink-faint" />
                </div>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {brandsList.map((brand) => {
                    const active = selectedBrand === brand.id;
                    return (
                      <button
                        key={brand.id}
                        onClick={() => handleBrand(brand.id)}
                        className={clsx(
                          'inline-flex items-center gap-1.5 px-2 py-1 rounded-full text-xs font-medium border transition-colors',
                          active
                            ? 'bg-accent-soft text-accent border-accent/30'
                            : 'bg-surface-inset text-ink-muted border-transparent hover:text-ink'
                        )}
                      >
                        <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ backgroundColor: brand.color }} />
                        {brand.name}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Tags (collapsible) */}
        <div>
          <button
            onClick={() => toggleSection('tags')}
            className="flex items-center gap-2 w-full px-1 py-2 text-[11px] font-semibold text-ink-faint uppercase tracking-wider hover:text-ink-muted transition-colors"
          >
            {expandedSections.tags ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
            <Tag className="w-3 h-3" />
            Tags
          </button>
          {expandedSections.tags && (
            <div className="mt-1 space-y-0.5">
              {tagsLoading ? (
                <div className="flex items-center justify-center py-3">
                  <Loader2 className="w-4 h-4 animate-spin text-ink-faint" />
                </div>
              ) : tagsList.length > 0 ? (
                tagsList.map((tag) => {
                  const active = selectedTag === tag.id;
                  const count = counts.tagCounts[tag.id] || 0;
                  return (
                    <button
                      key={tag.id}
                      onClick={() => handleTag(tag.id)}
                      className={clsx(
                        'flex items-center gap-2 w-full px-2.5 rounded-lg text-sm transition-colors',
                        isMobile ? 'py-3 active:bg-surface-subtle' : 'py-2 hover:bg-surface-subtle',
                        active ? 'bg-accent-soft text-accent font-medium' : 'text-ink-muted'
                      )}
                    >
                      <span>{tag.emoji || '🏷️'}</span>
                      <span className="flex-1 text-left truncate">{tag.label}</span>
                      {count > 0 && (
                        <span className={clsx(
                          'text-xs px-1.5 py-0.5 rounded-full tabular-nums',
                          active ? 'bg-accent/10 text-accent' : 'bg-surface-inset text-ink-muted'
                        )}>
                          {count}
                        </span>
                      )}
                    </button>
                  );
                })
              ) : (
                <p className="text-xs text-ink-faint text-center py-2">No tags available</p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// --- Sub-components ---

interface FolderButtonProps {
  icon: React.ReactNode;
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
  emphasis?: boolean; // draws the eye to the action queue (Unassigned)
  isMobile?: boolean;
}

const FolderButton = memo(function FolderButton({
  icon, label, count, active, onClick, emphasis = false, isMobile = false,
}: FolderButtonProps) {
  return (
    <button
      onClick={onClick}
      className={clsx(
        'flex items-center gap-2.5 w-full px-2.5 rounded-lg text-sm transition-colors',
        isMobile ? 'py-3 active:bg-surface-subtle' : 'py-2 hover:bg-surface-subtle',
        active ? 'bg-accent-soft text-accent font-medium' : 'text-ink-muted'
      )}
    >
      <span className={clsx('flex-shrink-0', active ? 'text-accent' : 'text-ink-faint')}>{icon}</span>
      <span className="flex-1 text-left truncate">{label}</span>
      {count > 0 && (
        <span className={clsx(
          'text-xs px-1.5 py-0.5 rounded-full tabular-nums',
          active
            ? 'bg-accent/10 text-accent'
            : emphasis
              ? 'bg-status-waiting-tint text-status-waiting font-medium'
              : 'bg-surface-inset text-ink-muted'
        )}>
          {count}
        </span>
      )}
    </button>
  );
});

// Channel selector — a grey/white dropdown (selected option shown white), mirroring
// the segmented-control look but compact.
const CHANNELS: { value: string | null; label: string; icon: React.ReactNode }[] = [
  { value: null, label: 'All channels', icon: null },
  { value: 'whatsapp', label: 'WhatsApp', icon: <WhatsappIcon className="w-3.5 h-3.5 text-green-500" /> },
  { value: 'instagram', label: 'Instagram', icon: <Instagram className="w-3.5 h-3.5 text-pink-500" /> },
];

function ChannelDropdown({ value, onChange }: { value: string | null; onChange: (v: string | null) => void }) {
  const current = CHANNELS.find((c) => c.value === value) ?? CHANNELS[0];
  return (
    <Listbox value={value} onChange={onChange}>
      <ListboxButton className="w-full flex items-center gap-2 p-1 pr-2 rounded-lg bg-surface-inset text-sm focus:outline-none">
        <span className="flex-1 inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-surface shadow-card text-ink font-medium">
          {current.icon}
          {current.label}
        </span>
        <ChevronDown className="w-4 h-4 text-ink-faint flex-shrink-0" />
      </ListboxButton>
      <ListboxOptions
        anchor="bottom start"
        className="z-50 w-[var(--button-width)] mt-1 p-1 rounded-lg bg-surface-inset border border-hairline shadow-card focus:outline-none"
      >
        {CHANNELS.map((c) => (
          <ListboxOption key={c.label} value={c.value} className="focus:outline-none">
            {({ selected }) => (
              <div className={clsx(
                'flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-sm cursor-pointer',
                selected ? 'bg-surface shadow-card text-ink font-medium' : 'text-ink-muted hover:bg-surface/60'
              )}>
                {c.icon}
                {c.label}
              </div>
            )}
          </ListboxOption>
        ))}
      </ListboxOptions>
    </Listbox>
  );
}

interface ChipButtonProps {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
  count?: number;
}

function ChipButton({ active, onClick, icon, label, count }: ChipButtonProps) {
  return (
    <button
      onClick={onClick}
      className={clsx(
        'inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium border transition-colors',
        active
          ? 'bg-accent-soft text-accent border-accent/30'
          : 'bg-surface-inset text-ink-muted border-transparent hover:text-ink'
      )}
    >
      {icon}
      {label}
      {count != null && count > 0 && (
        <span className={clsx('tabular-nums font-semibold', active ? 'text-accent' : 'text-ink')}>
          {count}
        </span>
      )}
    </button>
  );
}

export default memo(FilterSidebar);
