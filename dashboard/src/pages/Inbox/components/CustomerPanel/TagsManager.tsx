/**
 * CarbonCraft Inbox - Tags Manager Component
 *
 * Manages conversation tags with add/remove functionality.
 * Now uses database-backed tags with emoji and color support.
 */

import { memo, useCallback, useMemo } from 'react';
import { Tag as TagIcon, X, Plus } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { useTagOptions, useUpdateConversationTags } from '../../../../hooks/useApi';
import type { Tag } from '../../../../services/api';

// Color mapping for tag backgrounds
const TAG_COLOR_CLASSES: Record<string, { bg: string; text: string }> = {
  gray: { bg: 'bg-gray-100', text: 'text-gray-700' },
  red: { bg: 'bg-red-100', text: 'text-red-700' },
  orange: { bg: 'bg-orange-100', text: 'text-orange-700' },
  yellow: { bg: 'bg-yellow-100', text: 'text-yellow-700' },
  green: { bg: 'bg-green-100', text: 'text-green-700' },
  teal: { bg: 'bg-teal-100', text: 'text-teal-700' },
  cyan: { bg: 'bg-cyan-100', text: 'text-cyan-700' },
  blue: { bg: 'bg-blue-100', text: 'text-blue-700' },
  indigo: { bg: 'bg-indigo-100', text: 'text-indigo-700' },
  purple: { bg: 'bg-purple-100', text: 'text-purple-700' },
  pink: { bg: 'bg-pink-100', text: 'text-pink-700' },
  gold: { bg: 'bg-amber-100', text: 'text-amber-700' },
};

function getTagColorClasses(color: string) {
  return TAG_COLOR_CLASSES[color] || TAG_COLOR_CLASSES.gray;
}

interface TagsManagerProps {
  conversationId: string;
  tags: string[];
}

function TagsManager({ conversationId, tags }: TagsManagerProps) {
  const { data: tagOptionsData } = useTagOptions();
  const updateTagsMutation = useUpdateConversationTags();

  // Build a map of tag name to tag object for quick lookup
  const tagMap = useMemo(() => {
    const map = new Map<string, Tag>();
    if (tagOptionsData?.tags) {
      for (const tag of tagOptionsData.tags) {
        map.set(tag.name, tag);
      }
    }
    return map;
  }, [tagOptionsData?.tags]);

  const handleRemoveTag = useCallback(
    (tagName: string) => {
      const newTags = tags.filter((t) => t !== tagName);
      updateTagsMutation.mutate({
        conversationId,
        tags: newTags,
      });
    },
    [conversationId, tags, updateTagsMutation]
  );

  const handleAddTag = useCallback(
    (tagName: string, close: () => void) => {
      const newTags = [...tags, tagName];
      updateTagsMutation.mutate({
        conversationId,
        tags: newTags,
      });
      close();
    },
    [conversationId, tags, updateTagsMutation]
  );

  // Get available tags (not yet assigned to this conversation)
  const availableTags = useMemo(() => {
    if (!tagOptionsData?.tags) return [];
    return tagOptionsData.tags.filter((tag) => !tags.includes(tag.name));
  }, [tagOptionsData?.tags, tags]);

  return (
    <div>
      <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">
        Tags
      </label>

      {/* Current Tags */}
      <div className="flex flex-wrap gap-1.5 mb-2">
        {tags.length > 0 ? (
          tags.map((tagName) => {
            const tagData = tagMap.get(tagName);
            const colorClasses = getTagColorClasses(tagData?.color || 'gray');
            return (
              <span
                key={tagName}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${colorClasses.bg} ${colorClasses.text}`}
              >
                {tagData?.emoji ? (
                  <span>{tagData.emoji}</span>
                ) : (
                  <TagIcon className="w-3 h-3" />
                )}
                {tagData?.label || tagName.replace(/_/g, ' ')}
                <button
                  onClick={() => handleRemoveTag(tagName)}
                  disabled={updateTagsMutation.isPending}
                  className="ml-0.5 p-1 -mr-0.5 hover:opacity-70 active:opacity-50 transition-opacity rounded-full"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            );
          })
        ) : (
          <span className="text-xs text-gray-400 italic">No tags assigned</span>
        )}
      </div>

      {/* Add Tag Dropdown */}
      <Popover className="relative">
        <PopoverButton className="flex items-center gap-1 px-3 py-2 text-xs bg-gray-100 hover:bg-gray-200 active:bg-gray-300 text-gray-700 rounded-lg transition-colors min-h-[44px]">
          <Plus className="w-3 h-3" />
          Add Tag
        </PopoverButton>
        <PopoverPanel
          anchor="bottom start"
          className="z-50 bg-white rounded-lg shadow-xl border border-gray-200 p-2 w-48 mt-1"
        >
          {({ close }) => (
            <div className="space-y-1 max-h-64 overflow-y-auto">
              {availableTags.map((tag) => {
                const colorClasses = getTagColorClasses(tag.color);
                return (
                  <button
                    key={tag.name}
                    onClick={() => handleAddTag(tag.name, close)}
                    disabled={updateTagsMutation.isPending}
                    className="w-full text-left px-3 py-2 text-sm text-gray-700 hover:bg-gray-50 rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50"
                  >
                    <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs ${colorClasses.bg} ${colorClasses.text}`}>
                      {tag.emoji && <span>{tag.emoji}</span>}
                      {tag.label}
                    </span>
                  </button>
                );
              })}
              {availableTags.length === 0 && (
                <p className="text-xs text-gray-400 text-center py-2">All tags assigned</p>
              )}
            </div>
          )}
        </PopoverPanel>
      </Popover>
    </div>
  );
}

export default memo(TagsManager);
