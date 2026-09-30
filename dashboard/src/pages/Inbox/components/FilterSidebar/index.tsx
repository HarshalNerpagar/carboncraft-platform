/**
 * CarbonCraft Inbox - Filter Sidebar
 *
 * Slim left rail:
 * - Primary folders (Unassigned / Mine / All / Resolved) — mutually exclusive
 * - Filter group: channel segmented control, source (ads / organic) with its
 *   creative list, brand pills (all-brands only), quick chips
 *   (Unreplied / Expiring), collapsible Tags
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
  Megaphone,
  PanelLeftClose,
} from 'lucide-react';
import clsx from 'clsx';
import WhatsappIcon from '../../../../components/WhatsappIcon';
import BrandLogo from '../../../../components/BrandLogo';
import { useInbox } from '../../contexts/InboxContext';
import { useTagOptions, useBrands } from '../../../../hooks/useApi';
import { formatAdSlug } from '../../types';
import type { InboxFolder, SourceFilter } from '../../types';

interface FilterSidebarProps {
  /** Callback when a filter is selected (for closing bottom sheet on mobile) */
  onFilterSelect?: () => void;
  /** Hide the primary folders block (mobile sheet — folders live in the header). */
  hideFolders?: boolean;
  onCollapse?: () => void;
}

function FilterSidebar({ onFilterSelect, hideFolders = false, onCollapse }: FilterSidebarProps) {
  const {
    folder,
    activeChips,
    selectedTag,
    selectedBrand,
    selectedChannel,
    selectedSource,
    selectedAdSlug,
    lockedBrand,
    expandedSections,
    counts,
    setFolder,
    toggleChip,
    setSelectedTag,
    setSelectedBrand,
    setSelectedChannel,
    setSelectedSource,
    setSelectedAdSlug,
    toggleSection,
    isMobile,
  } = useInbox();

  const close = onFilterSelect;

  const handleFolder = useCallback((f: InboxFolder) => { setFolder(f); close?.(); }, [setFolder, close]);
  const selectChannel = useCallback((c: string | null) => { setSelectedChannel(c); close?.(); }, [setSelectedChannel, close]);
  const handleBrand = useCallback((id: string) => { setSelectedBrand(selectedBrand === id ? null : id); close?.(); }, [setSelectedBrand, selectedBrand, close]);
  const handleTag = useCallback((id: string) => { setSelectedTag(selectedTag === id ? null : id); close?.(); }, [setSelectedTag, selectedTag, close]);
  const selectSource = useCallback((s: SourceFilter | null) => {
    setSelectedSource(s);
    // "From ads" reveals the creative list in place — keep the mobile sheet open
    // so the agent can narrow further. The other two options are terminal.
    if (s !== 'ads') close?.();
  }, [setSelectedSource, close]);
  const handleAdSlug = useCallback((slug: string) => {
    setSelectedAdSlug(selectedAdSlug === slug ? null : slug);
    close?.();
  }, [setSelectedAdSlug, selectedAdSlug, close]);

  // Creatives, busiest first (the endpoint's order is not guaranteed).
  const adSlugs = useMemo(
    () => [...counts.adSlugs].sort((a, b) => b.count - a.count || a.slug.localeCompare(b.slug)),
    [counts.adSlugs]
  );

  // Fetch tags + brands from API
  const { data: tagsData, isLoading: tagsLoading } = useTagOptions();
  const { data: brandsData, isLoading: brandsLoading } = useBrands();
  const brandsList = brandsData?.brands ?? [];

  const tags = tagsData?.tags;
  const tagsList = useMemo(() => {
    if (!tags) return [];
    return tags.map((tag) => ({
      id: tag.name,
      label: tag.label,
      emoji: tag.emoji || '',
    }));
  }, [tags]);

  return (
    <div className={clsx(
      "bg-surface flex flex-col",
      isMobile ? "w-full" : "w-56 shrink-0 border-r border-hairline"
    )}>
      {/* Title (hidden on mobile — the bottom sheet has its own) */}
      {!isMobile && (
        <div className="px-4 h-14 shrink-0 flex items-center justify-between gap-2 border-b border-hairline">
          {lockedBrand ? (
            <h2 className="font-semibold text-ink flex items-center gap-2 truncate">
              <BrandLogo slug={lockedBrand.slug} name={lockedBrand.name} color={lockedBrand.color} className="w-5 h-5" />
              <span className="truncate">{lockedBrand.name}</span>
            </h2>
          ) : (
            <h2 className="font-semibold text-ink">Inbox</h2>
          )}
          {onCollapse && <button onClick={onCollapse} aria-label="Minimise inbox filters" title="Minimise filters (Ctrl+B)" className="shrink-0 rounded-lg p-1.5 text-ink-muted hover:bg-surface-subtle hover:text-ink"><PanelLeftClose className="h-4 w-4" /></button>}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-2 space-y-5">
        {/* Primary folders (hidden in the mobile sheet — they live in the header) */}
        {!hideFolders && (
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
        )}

        {/* Filters */}
        <div className="space-y-3">
          <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Filter</p>

          {/* Channel selector — all options visible, selected = white */}
          <ChannelSelect value={selectedChannel} onChange={selectChannel} />

          {/* Source — acquisition scope. Sent to the server (?source=/?ad_slug=),
              not narrowed client-side, so it stays correct under pagination. */}
          <div className="space-y-1.5">
            <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Source</p>
            <SourceSelect
              value={selectedSource}
              onChange={selectSource}
              adsCount={counts.ads}
              adsUnassigned={counts.adsUnassigned}
            />
            {selectedSource === 'ads' && (
              <div className="ml-2 pl-1.5 border-l border-hairline space-y-0.5">
                {adSlugs.length > 0 ? (
                  adSlugs.map((creative) => {
                    const active = selectedAdSlug === creative.slug;
                    return (
                      <button
                        key={creative.slug}
                        onClick={() => handleAdSlug(creative.slug)}
                        title={creative.slug}
                        className={clsx(
                          'flex items-center gap-2 w-full px-2.5 rounded-lg text-sm transition-colors',
                          isMobile ? 'py-3 active:bg-surface-subtle' : 'py-2 hover:bg-surface-subtle',
                          active ? 'bg-accent-soft text-accent font-medium' : 'text-ink-muted'
                        )}
                      >
                        <span className="flex-1 text-left truncate">{formatAdSlug(creative.slug)}</span>
                        {creative.count > 0 && (
                          <span className={clsx(
                            'text-xs px-1.5 py-0.5 rounded-full tabular-nums',
                            active ? 'bg-accent/10 text-accent' : 'bg-surface-inset text-ink-muted'
                          )}>
                            {creative.count}
                          </span>
                        )}
                      </button>
                    );
                  })
                ) : (
                  <p className="px-2.5 py-2 text-xs text-ink-faint">No creatives yet</p>
                )}
              </div>
            )}
          </div>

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
                          'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-xs font-medium border transition-colors',
                          active
                            ? 'bg-accent-soft text-accent border-accent/30'
                            : 'bg-surface-inset text-ink-muted border-transparent hover:text-ink'
                        )}
                      >
                        <BrandLogo slug={brand.slug} name={brand.name} color={brand.color} className="w-4 h-4" />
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

function ChannelSelect({ value, onChange }: { value: string | null; onChange: (v: string | null) => void }) {
  return (
    <div className="p-1 rounded-lg bg-surface-inset space-y-0.5">
      {CHANNELS.map((c) => {
        const active = c.value === value;
        return (
          <button
            key={c.label}
            onClick={() => onChange(c.value)}
            className={clsx(
              'w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-sm transition-colors',
              active ? 'bg-surface shadow-card text-ink font-medium' : 'text-ink-muted hover:text-ink'
            )}
          >
            {c.icon ?? <span className="w-3.5 flex-shrink-0" />}
            {c.label}
          </button>
        );
      })}
    </div>
  );
}

// Source selector — same grey/white stacked control as ChannelSelect. Only
// "From ads" carries counts: the endpoint reports the ad totals, and organic has
// no number of its own (deriving it from `all` would be a different scope).
const SOURCE_OPTIONS: { value: SourceFilter | null; label: string }[] = [
  { value: null, label: 'All sources' },
  { value: 'ads', label: 'From ads' },
  { value: 'organic', label: 'Organic' },
];

interface SourceSelectProps {
  value: SourceFilter | null;
  onChange: (value: SourceFilter | null) => void;
  /** Conversations attributable to an ad, in the current brand/channel scope. */
  adsCount: number;
  /** ...of which nobody has picked up yet — the queue worth reacting to. */
  adsUnassigned: number;
}

function SourceSelect({ value, onChange, adsCount, adsUnassigned }: SourceSelectProps) {
  return (
    <div className="p-1 rounded-lg bg-surface-inset space-y-0.5">
      {SOURCE_OPTIONS.map((option) => {
        const active = option.value === value;
        const isAds = option.value === 'ads';
        return (
          <button
            key={option.label}
            onClick={() => onChange(option.value)}
            className={clsx(
              'w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-sm transition-colors',
              active ? 'bg-surface shadow-card text-ink font-medium' : 'text-ink-muted hover:text-ink'
            )}
          >
            {isAds
              ? <Megaphone className="w-3.5 h-3.5 flex-shrink-0" />
              : <span className="w-3.5 flex-shrink-0" />}
            <span className="flex-1 text-left truncate">{option.label}</span>
            {isAds && adsUnassigned > 0 && (
              <span
                title={`${adsUnassigned} not picked up yet`}
                className="text-[11px] px-1.5 py-0.5 rounded-full tabular-nums font-medium bg-status-waiting-tint text-status-waiting"
              >
                {adsUnassigned}
              </span>
            )}
            {isAds && adsCount > 0 && (
              <span className={clsx('text-xs tabular-nums font-semibold', active ? 'text-ink' : 'text-ink-muted')}>
                {adsCount}
              </span>
            )}
          </button>
        );
      })}
    </div>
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
        'inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-medium border transition-colors',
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
