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
import { Search, Loader2, MessageSquare, Instagram, User } from 'lucide-react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import { useWebSocketContext, ConnectionState } from '../../../../contexts/WebSocketContext';
import type { Conversation } from '../../types';

function formatWaitingTime(timestamp: string | undefined | null): { text: string; color: string } {
  if (!timestamp) return { text: '', color: 'text-gray-400' };

  const now = Date.now();
  const then = new Date(timestamp).getTime();
  const diffMs = now - then;
  const diffMin = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  let text: string;
  if (diffMin < 1) text = 'Just now';
  else if (diffMin < 60) text = `${diffMin}m`;
  else if (diffHours < 24) text = `${diffHours}h`;
  else if (diffDays < 7) text = `${diffDays}d`;
  else text = new Date(timestamp).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });

  let color: string;
  if (diffMin < 15) color = 'text-gray-400';
  else if (diffMin < 60) color = 'text-yellow-600';
  else if (diffHours < 4) color = 'text-orange-600';
  else color = 'text-red-600';

  return { text, color };
}

function getWaitingStatus(conversation: Conversation): { isWaiting: boolean; minutes: number; level: 'ok' | 'warning' | 'urgent' | 'expired' } {
  const lastCustomerMsg = conversation.last_customer_message_at;
  const lastAgentReply = conversation.last_agent_reply_at;
  const lastAiReply = conversation.last_ai_reply_at;

  if (!lastCustomerMsg) return { isWaiting: false, minutes: 0, level: 'ok' };

  const customerTime = new Date(lastCustomerMsg).getTime();
  const agentTime = lastAgentReply ? new Date(lastAgentReply).getTime() : 0;
  const aiTime = lastAiReply ? new Date(lastAiReply).getTime() : 0;
  const lastReplyTime = Math.max(agentTime, aiTime);

  // Customer hasn't sent a message, or agent/AI already replied after customer's last message
  if (lastReplyTime >= customerTime) return { isWaiting: false, minutes: 0, level: 'ok' };

  // Customer IS waiting for a reply
  const waitingMs = Date.now() - customerTime;
  const waitingMin = Math.floor(waitingMs / 60000);

  if (waitingMs > 24 * 60 * 60 * 1000) return { isWaiting: true, minutes: waitingMin, level: 'expired' };
  if (waitingMin > 120) return { isWaiting: true, minutes: waitingMin, level: 'urgent' };
  if (waitingMin > 15) return { isWaiting: true, minutes: waitingMin, level: 'warning' };
  return { isWaiting: true, minutes: waitingMin, level: 'ok' };
}

// If customer is waiting and within 24h window, show countdown
function getWindowCountdown(conversation: Conversation): { text: string; color: string } | null {
  const lastCustomerMsg = conversation.last_customer_message_at;
  const lastAgentReply = conversation.last_agent_reply_at;
  const lastAiReply = conversation.last_ai_reply_at;

  if (!lastCustomerMsg) return null;

  const customerTime = new Date(lastCustomerMsg).getTime();
  const agentTime = lastAgentReply ? new Date(lastAgentReply).getTime() : 0;
  const aiTime = lastAiReply ? new Date(lastAiReply).getTime() : 0;
  const lastReplyTime = Math.max(agentTime, aiTime);

  // Only show countdown if customer is waiting (no reply after their message)
  if (lastReplyTime >= customerTime) return null;

  const windowEnd = customerTime + 24 * 60 * 60 * 1000;
  const remaining = windowEnd - Date.now();

  if (remaining <= 0) return { text: 'Expired', color: 'text-gray-500 bg-gray-100' };

  const hoursLeft = Math.floor(remaining / (60 * 60 * 1000));
  const minutesLeft = Math.floor((remaining % (60 * 60 * 1000)) / 60000);

  let text: string;
  let color: string;

  if (hoursLeft > 12) {
    text = `${hoursLeft}h left`;
    color = 'text-green-700 bg-green-50';
  } else if (hoursLeft > 2) {
    text = `${hoursLeft}h left`;
    color = 'text-yellow-700 bg-yellow-50';
  } else if (hoursLeft > 0) {
    text = `${hoursLeft}h ${minutesLeft}m`;
    color = 'text-orange-700 bg-orange-50';
  } else {
    text = `${minutesLeft}m left`;
    color = 'text-red-700 bg-red-50';
  }

  return { text, color };
}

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

  const { connectionState } = useWebSocketContext();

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
      {/* Disconnection banner — only when connection is down */}
      {connectionState !== ConnectionState.CONNECTED && connectionState !== ConnectionState.CONNECTING && (
        <div className={clsx(
          'px-3 py-1.5 text-xs text-center',
          connectionState === ConnectionState.RECONNECTING
            ? 'bg-amber-50 text-amber-700'
            : 'bg-red-50 text-red-700'
        )}>
          {connectionState === ConnectionState.RECONNECTING
            ? 'Reconnecting to server...'
            : 'Disconnected — messages may be delayed'}
        </div>
      )}

      {/* Search Header */}
      <div className="p-3 border-b border-gray-200">
        <div className="relative flex items-center gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by name, phone, or message..."
              className="w-full pl-9 pr-4 py-2 text-base sm:text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent bg-gray-50"
            />
          </div>
          {/* Connection status dot */}
          <div className="relative group flex-shrink-0">
            <div className={clsx(
              'w-2 h-2 rounded-full',
              connectionState === ConnectionState.CONNECTED
                ? 'bg-green-500'
                : connectionState === ConnectionState.RECONNECTING || connectionState === ConnectionState.CONNECTING
                  ? 'bg-amber-500 animate-pulse'
                  : 'bg-red-500'
            )} />
            <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 text-xs text-white bg-gray-800 rounded whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none z-10">
              {connectionState === ConnectionState.CONNECTED ? 'Connected' :
               connectionState === ConnectionState.RECONNECTING ? 'Reconnecting...' :
               connectionState === ConnectionState.CONNECTING ? 'Connecting...' :
               connectionState === ConnectionState.ERROR ? 'Connection error' :
               'Disconnected'}
            </div>
          </div>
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
          {/* Customer name + timestamp */}
          <div className="flex items-center justify-between mb-1">
            <h4 className="text-sm font-semibold text-gray-900 truncate">
              {conversation.customer?.name || 'Unknown'}
            </h4>
            {(() => {
              const wt = formatWaitingTime(conversation.last_customer_message_at || conversation.created_at);
              return wt.text ? (
                <span className={`text-xs flex-shrink-0 ml-2 ${wt.color}`}>
                  {wt.text}
                </span>
              ) : null;
            })()}
          </div>
          {/* Last message preview */}
          <p className="text-xs text-gray-500 truncate leading-relaxed">
            {lastMessagePreview}
          </p>
          {/* Status badges row */}
          <div className="flex items-center gap-1.5 mt-2 flex-wrap">
            {/* Brand chip — which business this conversation belongs to */}
            {conversation.brand && (
              <span
                className="text-[10px] px-1.5 py-0.5 rounded flex items-center gap-1 font-medium"
                style={{
                  backgroundColor: `${conversation.brand.color}1a`, // ~10% alpha
                  color: conversation.brand.color,
                }}
              >
                <span
                  className="w-1.5 h-1.5 rounded-full"
                  style={{ backgroundColor: conversation.brand.color }}
                />
                {conversation.brand.name}
              </span>
            )}
            {/* Assignment badge */}
            {conversation.assigned_to_id && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 flex items-center gap-0.5 font-medium">
                <User className="w-2.5 h-2.5" />
                {getAssignedAgentName()}
              </span>
            )}
            {/* Waiting time indicator */}
            {(() => {
              const waiting = getWaitingStatus(conversation);
              if (!waiting.isWaiting) return null;
              const colors = {
                ok: 'bg-green-50 text-green-700',
                warning: 'bg-amber-50 text-amber-700',
                urgent: 'bg-red-50 text-red-700',
                expired: 'bg-purple-50 text-purple-700',
              };
              const labels = {
                ok: `${waiting.minutes}m`,
                warning: `${Math.floor(waiting.minutes / 60)}h ${waiting.minutes % 60}m`,
                urgent: `${Math.floor(waiting.minutes / 60)}h`,
                expired: '24h+',
              };
              return (
                <span className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-xs font-medium ${colors[waiting.level]}`}>
                  <span className={`w-1.5 h-1.5 rounded-full ${
                    waiting.level === 'ok' ? 'bg-green-500' :
                    waiting.level === 'warning' ? 'bg-amber-500' :
                    waiting.level === 'urgent' ? 'bg-red-500 animate-pulse' :
                    'bg-purple-500'
                  }`} />
                  {labels[waiting.level]}
                </span>
              );
            })()}
            {/* Window countdown */}
            {(() => {
              const countdown = getWindowCountdown(conversation);
              if (!countdown) return null;
              return (
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${countdown.color}`}>
                  {countdown.text}
                </span>
              );
            })()}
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
