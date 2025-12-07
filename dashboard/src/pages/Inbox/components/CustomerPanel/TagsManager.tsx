/**
 * CarbonCraft Inbox - Tags Manager Component
 *
 * Manages conversation tags with add/remove functionality.
 */

import { memo, useCallback } from 'react';
import { Tag, X, Plus } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { useTagOptions, useUpdateConversationTags } from '../../../../hooks/useApi';

interface TagsManagerProps {
  conversationId: string;
  tags: string[];
}

function TagsManager({ conversationId, tags }: TagsManagerProps) {
  const { data: tagOptionsData } = useTagOptions();
  const updateTagsMutation = useUpdateConversationTags();

  const handleRemoveTag = useCallback(
    (tag: string) => {
      const newTags = tags.filter((t) => t !== tag);
      updateTagsMutation.mutate({
        conversationId,
        tags: newTags,
      });
    },
    [conversationId, tags, updateTagsMutation]
  );

  const handleAddTag = useCallback(
    (tag: string, close: () => void) => {
      const newTags = [...tags, tag];
      updateTagsMutation.mutate({
        conversationId,
        tags: newTags,
      });
      close();
    },
    [conversationId, tags, updateTagsMutation]
  );

  const availableTags = (tagOptionsData?.tags || []).filter(
    (tag: string) => !tags.includes(tag)
  );

  return (
    <div>
      <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">
        Tags
      </label>

      {/* Current Tags */}
      <div className="flex flex-wrap gap-1.5 mb-2">
        {tags.length > 0 ? (
          tags.map((tag) => (
            <span
              key={tag}
              className="inline-flex items-center gap-1 px-2 py-1 bg-primary-50 text-primary-700 rounded-full text-xs font-medium"
            >
              <Tag className="w-3 h-3" />
              {tag.replace(/_/g, ' ')}
              <button
                onClick={() => handleRemoveTag(tag)}
                disabled={updateTagsMutation.isPending}
                className="ml-0.5 hover:text-primary-900 transition-colors"
              >
                <X className="w-3 h-3" />
              </button>
            </span>
          ))
        ) : (
          <span className="text-xs text-gray-400 italic">No tags assigned</span>
        )}
      </div>

      {/* Add Tag Dropdown */}
      <Popover className="relative">
        <PopoverButton className="flex items-center gap-1 px-2 py-1.5 text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 rounded-lg transition-colors">
          <Plus className="w-3 h-3" />
          Add Tag
        </PopoverButton>
        <PopoverPanel
          anchor="bottom start"
          className="z-50 bg-white rounded-lg shadow-xl border border-gray-200 p-2 w-48 mt-1"
        >
          {({ close }) => (
            <div className="space-y-1 max-h-64 overflow-y-auto">
              {availableTags.map((tag: string) => (
                <button
                  key={tag}
                  onClick={() => handleAddTag(tag, close)}
                  disabled={updateTagsMutation.isPending}
                  className="w-full text-left px-3 py-2 text-sm text-gray-700 hover:bg-primary-50 hover:text-primary-700 rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50"
                >
                  <Tag className="w-3 h-3" />
                  {tag.replace(/_/g, ' ')}
                </button>
              ))}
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
