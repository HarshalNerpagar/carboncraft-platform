/**
 * CarbonCraft Inbox - Conversation List
 *
 * Displays the list of conversations with:
 * - Search input
 * - Virtualized list for performance
 * - Conversation item cards
 * - Full-width on mobile with touch-optimized items
 */

import { memo, useCallback, useRef } from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Search, Loader2, MessageSquare, Instagram, Bot, User } from 'lucide-react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import type { Conversation } from '../../types';

// Conversation item height for virtualization
const ITEM_HEIGHT = 92;

function ConversationList() {
  const {
    searchQuery,
    setSearchQuery,
    filteredConversations,
    selectedConversationId,
    isLoading,
    agents,
    agent,
    // Infinite scroll
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
    totalConversations,
    // Mobile state
    isMobile,
    navigateToChat,
  } = useInbox();

  // Parent ref for virtualization
  const parentRef = useRef<HTMLDivElement>(null);

  // Virtual list configuration
  const virtualizer = useVirtualizer({
    count: filteredConversations.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ITEM_HEIGHT,
    overscan: 5,
  });

  const handleSelect = useCallback(
    (id: string) => {
      // Use navigateToChat which handles both selection and mobile view transition
      navigateToChat(id);
    },
    [navigateToChat]
  );

  return (
    <div className={clsx(
      "bg-white flex flex-col",
      // Full width on mobile, fixed 320px on desktop
      isMobile ? "w-full h-full" : "w-80 border-r border-gray-200"
    )}>
      {/* Search Header */}
      <div className="p-3 border-b border-gray-200">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by name, phone, or message..."
            className="w-full pl-9 pr-4 py-2 text-base sm:text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent bg-gray-50"
          />
        </div>
      </div>

      {/* Conversation List */}
      <div ref={parentRef} className="flex-1 min-h-0 overflow-y-auto overscroll-contain mobile-scroll-fix">
        {isLoading ? (
          <div className="flex items-center justify-center h-48">
            <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
          </div>
        ) : filteredConversations.length === 0 ? (
          <div className="p-8 text-center text-gray-500">No conversations found</div>
        ) : (
          <>
            <div
              style={{
                height: `${virtualizer.getTotalSize()}px`,
                width: '100%',
                position: 'relative',
              }}
            >
              {virtualizer.getVirtualItems().map((virtualItem) => {
                const conv = filteredConversations[virtualItem.index];
                return (
                  <div
                    key={conv.id}
                    style={{
                      position: 'absolute',
                      top: 0,
                      left: 0,
                      width: '100%',
                      height: `${virtualItem.size}px`,
                      transform: `translateY(${virtualItem.start}px)`,
                    }}
                  >
                    <ConversationItem
                      conversation={conv}
                      isSelected={selectedConversationId === conv.id}
                      onSelect={handleSelect}
                      currentAgentId={agent?.id}
                      agents={agents}
                      isMobile={isMobile}
                    />
                  </div>
                );
              })}
            </div>
            {/* Load More Button */}
            {hasNextPage && (
              <div className="p-3 border-t border-gray-100">
                <button
                  onClick={fetchNextPage}
                  disabled={isFetchingNextPage}
                  className="w-full py-2 px-4 text-sm font-medium text-primary-600 bg-primary-50 hover:bg-primary-100 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
                >
                  {isFetchingNextPage ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Loading...
                    </>
                  ) : (
                    <>Load More ({filteredConversations.length} of {totalConversations})</>
                  )}
                </button>
              </div>
            )}
            {/* Show total count when all loaded */}
            {!hasNextPage && filteredConversations.length > 0 && (
              <div className="p-3 text-center text-xs text-gray-400">
                Showing all {filteredConversations.length} conversations
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// Conversation Item Sub-component
interface ConversationItemProps {
  conversation: Conversation;
  isSelected: boolean;
  onSelect: (id: string) => void;
  currentAgentId?: string;
  agents: { id: string; name: string }[];
  isMobile?: boolean;
}

const ConversationItem = memo(function ConversationItem({
  conversation,
  isSelected,
  onSelect,
  currentAgentId,
  agents,
  isMobile = false,
}: ConversationItemProps) {
  const handleClick = useCallback(() => {
    onSelect(conversation.id);
  }, [onSelect, conversation.id]);

  // Format last message preview
  const lastMessagePreview = (() => {
    const msg = conversation.last_message;
    if (!msg) return 'No messages yet';
    if (msg.startsWith('[IMAGE]')) return '📷 Image';
    if (msg.startsWith('[Video')) return '🎥 Video';
    if (msg.startsWith('[Audio')) return '🎵 Audio';
    return msg;
  })();

  // Get assigned agent name
  const getAssignedAgentName = () => {
    if (!conversation.assigned_to_id) return null;
    if (conversation.assigned_to_id === currentAgentId) return 'You';
    const assignedAgent = agents.find((a) => a.id === conversation.assigned_to_id);
    return assignedAgent?.name?.split(' ')[0] || 'Agent';
  };

  return (
    <div
      onClick={handleClick}
      className={clsx(
        'border-b border-gray-100 cursor-pointer transition-colors',
        // Touch-friendly padding on mobile
        isMobile ? 'p-4 active:bg-gray-100' : 'p-3 hover:bg-gray-50',
        isSelected && !isMobile && 'bg-primary-50 border-l-2 border-l-primary-500'
      )}
    >
      <div className="flex items-start gap-3">
        {/* Avatar */}
        <div className="relative flex-shrink-0">
          <div className="w-11 h-11 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white font-semibold text-base">
            {conversation.customer?.name?.charAt(0)?.toUpperCase() || '?'}
          </div>
          {/* Platform Icon */}
          <div className="absolute -bottom-0.5 -right-0.5 w-5 h-5 bg-white rounded-full flex items-center justify-center shadow-sm border border-gray-100">
            {conversation.channel === 'instagram' ? (
              <Instagram className="w-3 h-3 text-pink-500" />
            ) : (
              <MessageSquare className="w-3 h-3 text-green-500" />
            )}
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 min-w-0">
          {/* Customer name */}
          <h4 className="text-sm font-semibold text-gray-900 mb-1">
            {conversation.customer?.name || 'Unknown'}
          </h4>
          {/* Last message preview */}
          <p className="text-xs text-gray-500 truncate leading-relaxed">
            {lastMessagePreview}
          </p>
          {/* Status badges row */}
          <div className="flex items-center gap-1.5 mt-2 flex-wrap">
            {/* AI enabled badge */}
            {conversation.ai_enabled && (
              <span className="text-[10px] px-1.5 py-0.5 rounded font-medium bg-cyan-100 text-cyan-700 flex items-center gap-0.5">
                <Bot className="w-2.5 h-2.5" />
                AI On
              </span>
            )}
            {/* Assignment badge */}
            {conversation.assigned_to_id && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 flex items-center gap-0.5 font-medium">
                <User className="w-2.5 h-2.5" />
                {getAssignedAgentName()}
              </span>
            )}
            {/* Unread indicator */}
            {(conversation.needs_attention || (conversation.unread || 0) > 0) && (
              <span className="ml-auto w-2.5 h-2.5 bg-blue-500 rounded-full flex-shrink-0" />
            )}
          </div>
        </div>
      </div>
    </div>
  );
});

export default memo(ConversationList);
