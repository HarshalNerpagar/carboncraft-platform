/**
 * CarbonCraft Inbox - Filter Sidebar
 *
 * Left sidebar / bottom sheet with all filter options:
 * - Inbox section (All, Active, AI Handling, Waiting, Unread)
 * - Assignment section (My Chats, Unassigned)
 * - AI Agents section
 * - Tag Filters section (now fetched from API)
 * - Team Inbox section
 *
 * Responsive: Fixed width sidebar on desktop, full-width in bottom sheet on mobile.
 */

import { memo, useMemo, useCallback } from 'react';
import {
  Inbox as InboxIcon,
  User,
  Tag,
  Building2,
  MessageSquare,
  Instagram,
  ChevronDown,
  ChevronRight,
  Loader2,
  AlertTriangle,
  Clock,
  CheckCircle,
} from 'lucide-react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import { TEAM_MEMBERS } from '../../types';
import { useTagOptions, useBrands } from '../../../../hooks/useApi';
import type { Tag as TagType } from '../../../../services/api';

interface FilterSidebarProps {
  /** Callback when a filter is selected (for closing bottom sheet on mobile) */
  onFilterSelect?: () => void;
}

function FilterSidebar({ onFilterSelect }: FilterSidebarProps) {
  const {
    selectedFilter,
    assignmentFilter,
    selectedTag,
    selectedBrand,
    selectedChannel,
    lockedBrand,
    expandedSections,
    searchQuery,
    counts,
    setSelectedFilter,
    setAssignmentFilter,
    setSelectedTag,
    setSelectedBrand,
    setSelectedChannel,
    toggleSection,
    clearFilters,
    isMobile,
  } = useInbox();

  // Wrap filter actions to close bottom sheet on mobile after selection
  const handleFilterSelect = useCallback((action: () => void) => {
    action();
    onFilterSelect?.();
  }, [onFilterSelect]);

  const handleClearFilters = useCallback(() => {
    clearFilters();
    setSelectedFilter('all');
    onFilterSelect?.();
  }, [clearFilters, setSelectedFilter, onFilterSelect]);

  const handleSetSelectedFilter = useCallback((filter: typeof selectedFilter) => {
    clearFilters();
    setSelectedFilter(filter);
    onFilterSelect?.();
  }, [clearFilters, setSelectedFilter, onFilterSelect]);

  const handleSetAssignmentFilter = useCallback((filter: typeof assignmentFilter) => {
    setAssignmentFilter(filter);
    onFilterSelect?.();
  }, [setAssignmentFilter, onFilterSelect]);

  const handleSetSelectedTag = useCallback((tag: string | null) => {
    setSelectedTag(tag);
    onFilterSelect?.();
  }, [setSelectedTag, onFilterSelect]);

  const handleSetSelectedBrand = useCallback((brandId: string | null) => {
    setSelectedBrand(brandId);
    onFilterSelect?.();
  }, [setSelectedBrand, onFilterSelect]);

  const handleSetSelectedChannel = useCallback((channel: string | null) => {
    setSelectedChannel(channel);
    onFilterSelect?.();
  }, [setSelectedChannel, onFilterSelect]);

  // Fetch tags + brands from API
  const { data: tagsData, isLoading: tagsLoading } = useTagOptions();
  const { data: brandsData, isLoading: brandsLoading } = useBrands();
  const brandsList = brandsData?.brands ?? [];

  // Transform API tags to the format we need
  const tagsList = useMemo(() => {
    if (!tagsData?.tags) return [];
    return tagsData.tags.map((tag) => ({
      id: tag.name,
      label: tag.label,
      emoji: tag.emoji || '',
      color: tag.color,
    }));
  }, [tagsData?.tags]);

  // Helper to determine if no filters are active
  const isAllConversationsActive =
    selectedFilter === 'all' &&
    !selectedTag &&
    assignmentFilter === 'all' &&
    !searchQuery;

  return (
    <div className={clsx(
      "bg-white flex flex-col",
      // Desktop: fixed width with border
      // Mobile: full width (bottom sheet provides container)
      isMobile ? "w-full" : "w-56 border-r border-gray-200"
    )}>
      {/* Title hidden on mobile (bottom sheet has its own title) */}
      {!isMobile && (
        <div className="p-4 border-b border-gray-100">
          {lockedBrand ? (
            <h2 className="font-semibold text-gray-900 flex items-center gap-2">
              <span
                className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                style={{ backgroundColor: lockedBrand.color }}
              />
              {lockedBrand.name}
            </h2>
          ) : (
            <h2 className="font-semibold text-gray-900">Inbox</h2>
          )}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-2">
        {/* Main Inbox Section */}
        <div className="mb-4">
          <button
            onClick={() => toggleSection('inbox')}
            className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
          >
            {expandedSections.inbox ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            Inbox
          </button>
          {expandedSections.inbox && (
            <div className="mt-1 space-y-0.5">
              <FilterButton
                icon={<InboxIcon className="w-4 h-4" />}
                label="All Conversations"
                count={counts.all}
                isActive={isAllConversationsActive}
                onClick={handleClearFilters}
                isMobile={isMobile}
              />
              <FilterButton
                icon={<AlertTriangle className="w-4 h-4" />}
                label="Needs Reply"
                count={counts.needsEscalation}
                isActive={selectedFilter === 'needs_escalation' && assignmentFilter === 'all'}
                onClick={() => handleSetSelectedFilter('needs_escalation')}
                countVariant={counts.needsEscalation > 0 ? 'red' : 'default'}
                isMobile={isMobile}
              />
              <FilterButton
                icon={<Clock className="w-4 h-4" />}
                label="Active Window"
                count={counts.windowActive}
                isActive={selectedFilter === 'window_active' && assignmentFilter === 'all'}
                onClick={() => handleSetSelectedFilter('window_active')}
                countVariant={counts.windowActive > 0 ? 'green' : 'default'}
                isMobile={isMobile}
              />
              {counts.windowExpiring > 0 && (
                <FilterButton
                  icon={<AlertTriangle className="w-4 h-4" />}
                  label="Expiring Soon"
                  count={counts.windowExpiring}
                  isActive={selectedFilter === 'window_expiring' && assignmentFilter === 'all'}
                  onClick={() => handleSetSelectedFilter('window_expiring')}
                  countVariant="red"
                  isMobile={isMobile}
                />
              )}
              <FilterButton
                icon={<CheckCircle className="w-4 h-4" />}
                label="You Replied"
                count={counts.repliedWaiting}
                isActive={selectedFilter === 'replied_waiting' && assignmentFilter === 'all'}
                onClick={() => handleSetSelectedFilter('replied_waiting')}
                countVariant="default"
                isMobile={isMobile}
              />
            </div>
          )}
        </div>

        {/* Assignment Section */}
        <div className="mb-4">
          <button
            onClick={() => toggleSection('assignment')}
            className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
          >
            {expandedSections.assignment ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            Assignment
          </button>
          {expandedSections.assignment && (
            <div className="mt-1 space-y-0.5">
              <FilterButton
                icon={<User className="w-4 h-4" />}
                label="My Chats"
                count={counts.my}
                isActive={assignmentFilter === 'my'}
                onClick={() => handleSetAssignmentFilter('my')}
                countVariant={counts.my > 0 ? 'primary' : 'default'}
                hasRing
                isMobile={isMobile}
              />
              <FilterButton
                icon={<InboxIcon className="w-4 h-4" />}
                label="Unassigned"
                count={counts.unassigned}
                isActive={assignmentFilter === 'unassigned'}
                onClick={() => handleSetAssignmentFilter('unassigned')}
                countVariant={counts.unassigned > 0 ? 'orange' : 'default'}
                hasRing
                isMobile={isMobile}
              />
            </div>
          )}
        </div>

        {/* Brand Filters Section — segregates the unified inbox by business.
            Hidden in per-brand inbox views (the route already locks the brand). */}
        {!lockedBrand && brandsList.length > 1 && (
          <div className="mb-4">
            <button
              onClick={() => toggleSection('brands')}
              className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
            >
              {expandedSections.brands ? (
                <ChevronDown className="w-3 h-3" />
              ) : (
                <ChevronRight className="w-3 h-3" />
              )}
              <Building2 className="w-3 h-3" />
              Brands
            </button>
            {expandedSections.brands && (
              <div className="mt-1 space-y-0.5">
                {brandsLoading ? (
                  <div className="flex items-center justify-center py-4">
                    <Loader2 className="w-4 h-4 animate-spin text-gray-400" />
                  </div>
                ) : (
                  brandsList.map((brand) => (
                    <button
                      key={brand.id}
                      onClick={() =>
                        handleSetSelectedBrand(selectedBrand === brand.id ? null : brand.id)
                      }
                      className={clsx(
                        'flex items-center gap-2 w-full px-3 text-sm rounded-lg transition-colors',
                        isMobile ? 'py-3 active:bg-gray-100' : 'py-2 hover:bg-gray-50',
                        selectedBrand === brand.id
                          ? 'bg-primary-50 text-primary-700 font-medium'
                          : 'text-gray-700'
                      )}
                    >
                      <span
                        className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                        style={{ backgroundColor: brand.color }}
                      />
                      <span className="truncate">{brand.name}</span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
        )}

        {/* Channel Filters Section — separate WhatsApp vs Instagram (composes with brand) */}
        <div className="mb-4">
          <button
            onClick={() => toggleSection('channels')}
            className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
          >
            {expandedSections.channels ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            <MessageSquare className="w-3 h-3" />
            Channel
          </button>
          {expandedSections.channels && (
            <div className="mt-1 space-y-0.5">
              {[
                { id: 'whatsapp', label: 'WhatsApp', icon: <MessageSquare className="w-4 h-4 text-green-500" /> },
                { id: 'instagram', label: 'Instagram', icon: <Instagram className="w-4 h-4 text-pink-500" /> },
              ].map((ch) => (
                <button
                  key={ch.id}
                  onClick={() => handleSetSelectedChannel(selectedChannel === ch.id ? null : ch.id)}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 text-sm rounded-lg transition-colors',
                    isMobile ? 'py-3 active:bg-gray-100' : 'py-2 hover:bg-gray-50',
                    selectedChannel === ch.id
                      ? 'bg-primary-50 text-primary-700 font-medium'
                      : 'text-gray-700'
                  )}
                >
                  {ch.icon}
                  <span className="truncate">{ch.label}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Tag Filters Section */}
        <div className="mb-4">
          <button
            onClick={() => toggleSection('tags')}
            className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
          >
            {expandedSections.tags ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            <Tag className="w-3 h-3" />
            Tag Filters
          </button>
          {expandedSections.tags && (
            <div className="mt-1 space-y-0.5">
              {tagsLoading ? (
                <div className="flex items-center justify-center py-4">
                  <Loader2 className="w-4 h-4 animate-spin text-gray-400" />
                </div>
              ) : tagsList.length > 0 ? (
                tagsList.map((tag) => (
                  <button
                    key={tag.id}
                    onClick={() => handleSetSelectedTag(selectedTag === tag.id ? null : tag.id)}
                    className={clsx(
                      'flex items-center gap-2 w-full px-3 text-sm rounded-lg transition-colors',
                      // Touch-friendly padding on mobile
                      isMobile ? 'py-3 active:bg-gray-100' : 'py-2 hover:bg-gray-50',
                      selectedTag === tag.id
                        ? 'bg-primary-50 text-primary-700'
                        : 'text-gray-700'
                    )}
                  >
                    <span>{tag.emoji || '🏷️'}</span>
                    <span className="truncate">{tag.label}</span>
                    <span
                      className={clsx(
                        'ml-auto text-xs px-2 py-0.5 rounded-full',
                        counts.tagCounts[tag.id] > 0
                          ? 'bg-primary-100 text-primary-700 font-medium'
                          : 'bg-gray-100 text-gray-600'
                      )}
                    >
                      {counts.tagCounts[tag.id] || 0}
                    </span>
                  </button>
                ))
              ) : (
                <p className="text-xs text-gray-400 text-center py-2">No tags available</p>
              )}
            </div>
          )}
        </div>

        {/* Team Inbox Section */}
        <div className="mb-4">
          <button
            onClick={() => toggleSection('team')}
            className="flex items-center gap-2 w-full px-2 py-2.5 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 active:bg-gray-100 rounded min-h-[44px]"
          >
            {expandedSections.team ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            Team Inbox
          </button>
          {expandedSections.team && (
            <div className="mt-1 space-y-0.5">
              {TEAM_MEMBERS.map((member) => (
                <button
                  key={member.id}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg text-gray-700 hover:bg-gray-50"
                >
                  <div className="w-6 h-6 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 text-xs font-medium">
                    {member.avatar}
                  </div>
                  <span>{member.name}</span>
                  <span className="ml-auto text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">
                    {member.count}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// Filter Button Sub-component
interface FilterButtonProps {
  icon: React.ReactNode;
  label: string;
  count: number;
  isActive: boolean;
  onClick: () => void;
  countVariant?: 'default' | 'primary' | 'orange' | 'red' | 'cyan' | 'green';
  hasRing?: boolean;
  isMobile?: boolean;
}

const FilterButton = memo(function FilterButton({
  icon,
  label,
  count,
  isActive,
  onClick,
  countVariant = 'default',
  hasRing = false,
  isMobile = false,
}: FilterButtonProps) {
  const countClasses = {
    default: 'bg-gray-100 text-gray-600',
    primary: 'bg-primary-100 text-primary-700 font-medium',
    orange: 'bg-orange-100 text-orange-700 font-medium',
    red: 'bg-red-100 text-red-700 font-medium',
    cyan: 'bg-cyan-100 text-cyan-700 font-medium',
    green: 'bg-green-100 text-green-700 font-medium',
  };

  return (
    <button
      onClick={onClick}
      className={clsx(
        'flex items-center gap-2 w-full px-3 text-sm rounded-lg transition-colors',
        // Touch-friendly padding on mobile
        isMobile ? 'py-3 active:bg-gray-100' : 'py-2 hover:bg-gray-50',
        isActive
          ? `bg-primary-50 text-primary-700 ${hasRing ? 'ring-1 ring-primary-200' : ''}`
          : 'text-gray-700'
      )}
    >
      {icon}
      {label}
      <span
        className={clsx(
          'ml-auto text-xs px-2 py-0.5 rounded-full',
          count > 0 ? countClasses[countVariant] : countClasses.default
        )}
      >
        {count}
      </span>
    </button>
  );
});

export default memo(FilterSidebar);
