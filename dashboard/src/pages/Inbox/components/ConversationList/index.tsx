import { OrderCustomerBadge } from '../../../../components/inbox/OrderContext';
/**
 * CarbonCraft Inbox - Conversation List
 *
 * Displays the list of conversations with:
 * - Search input
 * - Virtualized list for performance
 * - Calm conversation cards (name + preview + ONE priority chip)
 * - Full-width on mobile with touch-optimized items
 */

import { memo, useCallback, useRef } from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Search, Loader2, Instagram, Clock, AlertTriangle, Megaphone } from 'lucide-react';
import clsx from 'clsx';
import { useInbox } from '../../contexts/InboxContext';
import { useWebSocketContext, ConnectionState } from '../../../../contexts/WebSocketContext';
import Avatar from '../../../../components/Avatar';
import WhatsappIcon from '../../../../components/WhatsappIcon';
import { formatAdSlug } from '../../types';
import type { Conversation } from '../../types';

// Relative "time ago" label for the row timestamp. Neutral colour only —
// urgency is expressed by the single priority chip, never the timestamp.
function formatTimeAgo(timestamp: string | undefined | null): string {
  if (!timestamp) return '';
  const diffMs = Date.now() - new Date(timestamp).getTime();
  const diffMin = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);
  if (diffMin < 1) return 'now';
  if (diffMin < 60) return `${diffMin}m`;
  if (diffHours < 24) return `${diffHours}h`;
  if (diffDays < 7) return `${diffDays}d`;
  return new Date(timestamp).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

// Is the customer waiting on us? (no agent reply after their last message)
function isCustomerWaiting(conversation: Conversation): { waiting: boolean; minutes: number } {
  const lastCustomerMsg = conversation.last_customer_message_at;
  if (!lastCustomerMsg) return { waiting: false, minutes: 0 };
  const customerTime = new Date(lastCustomerMsg).getTime();
  const agentTime = conversation.last_agent_reply_at ? new Date(conversation.last_agent_reply_at).getTime() : 0;
  const aiTime = conversation.last_ai_reply_at ? new Date(conversation.last_ai_reply_at).getTime() : 0;
  if (Math.max(agentTime, aiTime) >= customerTime) return { waiting: false, minutes: 0 };
  return { waiting: true, minutes: Math.floor((Date.now() - customerTime) / 60000) };
}

// The SINGLE status chip a card may show. Priority: window closed / expiring
// (urgent, red) > waiting (amber). Returns null when nothing is actionable.
function getPriorityChip(conversation: Conversation): { text: string; tone: 'waiting' | 'urgent' } | null {
  const { waiting, minutes } = isCustomerWaiting(conversation);
  if (!waiting) return null;
  const customerTime = new Date(conversation.last_customer_message_at as string).getTime();
  const remaining = customerTime + 24 * 60 * 60 * 1000 - Date.now();
  if (remaining <= 0) return { text: 'Window closed', tone: 'urgent' };
  const hoursLeft = Math.floor(remaining / (60 * 60 * 1000));
  if (hoursLeft < 2) {
    const minsLeft = Math.floor((remaining % (60 * 60 * 1000)) / 60000);
    return { text: `Expiring ${hoursLeft >= 1 ? `${hoursLeft}h` : `${minsLeft}m`}`, tone: 'urgent' };
  }
  const waitText = minutes < 60 ? `${minutes}m` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
  return { text: `Waiting ${waitText}`, tone: 'waiting' };
}

// Conversation item height for virtualization (matches the rendered row).
const ITEM_HEIGHT = 76;

function ConversationList() {
  const {
    searchQuery,
    setSearchQuery,
    filteredConversations,
    selectedConversationId,
    isListLoading,
    listError,
    retryList,
    agents,
    agent,
    // View scope (drives which contextual signals the card shows)
    selectedBrand,
    lockedBrand,
    folder,
    // Infinite scroll
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
    totalConversations,
    // Mobile state
    isMobile,
    navigateToChat,
    listScrollTopRef,
  } = useInbox();

  const { connectionState } = useWebSocketContext();

  // Brand stripe only matters in the all-brands cockpit; assignee avatar only in
  // shared views (it is redundant in "Mine").
  const showBrandStripe = !lockedBrand && !selectedBrand;
  const showAssignee = folder !== 'mine';

  // Parent ref for virtualization
  const parentRef = useRef<HTMLDivElement>(null);

  // Virtual list configuration
  const virtualizer = useVirtualizer({
    count: filteredConversations.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ITEM_HEIGHT,
    overscan: 6,
    // Initialize the virtualizer itself at the saved position on mobile remount.
    // A later DOM-only scroll restoration races its initial offset of zero.
    initialOffset: () => isMobile ? listScrollTopRef.current : 0,
    getItemKey: useCallback((index: number) => filteredConversations[index].id, [filteredConversations]),
  });

  const handleSelect = useCallback(
    (id: string) => {
      // Use navigateToChat which handles both selection and mobile view transition
      navigateToChat(id);
    },
    [navigateToChat]
  );

  // --- Mobile: preserve list scroll position across the chat<->list cycle ---
  // Capture on scroll; a detached node reads zero during unmount. The
  // virtualizer restores this offset when the mobile list mounts again.
  const handleListScroll = useCallback(() => {
    if (isMobile && parentRef.current) {
      listScrollTopRef.current = parentRef.current.scrollTop;
    }
  }, [isMobile, listScrollTopRef]);

  return (
    <div className={clsx(
      "bg-surface flex flex-col",
      // Full width on mobile, fixed 320px on desktop
      isMobile ? "w-full h-full" : "w-80 border-r border-hairline"
    )}>
      {/* Disconnection banner — only when connection is down */}
      {connectionState !== ConnectionState.CONNECTED && connectionState !== ConnectionState.CONNECTING && (
        <div className={clsx(
          'px-3 py-1.5 text-xs text-center',
          connectionState === ConnectionState.RECONNECTING
            ? 'bg-status-waiting-tint text-status-waiting'
            : 'bg-status-urgent-tint text-status-urgent'
        )}>
          {connectionState === ConnectionState.RECONNECTING
            ? 'Reconnecting to server...'
            : 'Disconnected — messages may be delayed'}
        </div>
      )}

      {/* Search Header */}
      <div className="p-3 border-b border-hairline">
        <div className="relative flex items-center gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-ink-faint" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by name, phone, or message..."
              className="w-full pl-9 pr-4 py-2 text-base sm:text-sm border border-hairline rounded-lg focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent bg-surface-inset text-ink placeholder:text-ink-faint"
            />
          </div>
          {/* Connection status dot */}
          <div className="relative group flex-shrink-0">
            <div className={clsx(
              'w-2 h-2 rounded-full',
              connectionState === ConnectionState.CONNECTED
                ? 'bg-status-healthy'
                : connectionState === ConnectionState.RECONNECTING || connectionState === ConnectionState.CONNECTING
                  ? 'bg-status-waiting animate-pulse'
                  : 'bg-status-urgent'
            )} />
            <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 text-xs text-white bg-ink rounded whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none z-10">
              {connectionState === ConnectionState.CONNECTED ? 'Connected' :
               connectionState === ConnectionState.RECONNECTING ? 'Reconnecting...' :
               connectionState === ConnectionState.CONNECTING ? 'Connecting...' :
               connectionState === ConnectionState.ERROR ? 'Connection error' :
               'Disconnected'}
            </div>
          </div>
        </div>
      </div>

      {/* A refresh failure keeps the already-loaded list and its scroll height. */}
      {listError && (
        <div role="alert" className="px-3 py-2 text-sm text-status-urgent bg-status-urgent-tint">
          Could not refresh conversations.{' '}
          <button onClick={() => retryList()} className="underline">Retry list</button>
        </div>
      )}

      {/* Keep this viewport and its rows intact while the selected chat loads. */}
      <div ref={parentRef} data-testid="conversation-list-scroll" onScroll={handleListScroll} className="flex-1 min-h-0 overflow-y-auto overscroll-contain mobile-scroll-fix scroll-momentum">
        {isListLoading && filteredConversations.length === 0 ? (
          <div className="flex items-center justify-center h-48">
            <Loader2 className="w-6 h-6 text-ink-faint animate-spin" />
          </div>
        ) : filteredConversations.length === 0 ? (
          <div className="p-8 text-center text-ink-muted text-sm">{listError ? 'Conversations are unavailable' : 'No conversations found'}</div>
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
                      showBrandStripe={showBrandStripe}
                      showAssignee={showAssignee}
                    />
                  </div>
                );
              })}
            </div>
            {/* Load More Button */}
            {hasNextPage && (
              <div className="p-3 border-t border-hairline">
                <button
                  onClick={fetchNextPage}
                  disabled={isFetchingNextPage}
                  className="w-full py-2 px-4 text-sm font-medium text-accent bg-accent-soft hover:bg-accent/10 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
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
              <div className="p-3 text-center text-xs text-ink-faint">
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
  /** Show the brand colour stripe (all-brands cockpit only). */
  showBrandStripe?: boolean;
  /** Show the assignee avatar (shared views only — redundant in "Mine"). */
  showAssignee?: boolean;
}

const ACCENT = '#2563EB'; // accent.DEFAULT — used for the selected-row left stripe

const ConversationItem = memo(function ConversationItem({
  conversation,
  isSelected,
  onSelect,
  currentAgentId,
  agents,
  isMobile = false,
  showBrandStripe = false,
  showAssignee = false,
}: ConversationItemProps) {
  const handleClick = useCallback(() => {
    onSelect(conversation.id);
  }, [onSelect, conversation.id]);

  const unread = !!(conversation.needs_attention || (conversation.unread || 0) > 0);

  // Format last message preview (label media instead of raw markers)
  const lastMessagePreview = (() => {
    const msg = conversation.last_message;
    if (!msg) return 'No messages yet';
    if (msg.startsWith('[IMAGE]')) return '📷 Photo';
    if (msg.startsWith('[Video')) return '🎥 Video';
    if (msg.startsWith('[Audio')) return '🎵 Audio';
    if (msg.startsWith('[Document') || msg.startsWith('[File')) return '📄 Document';
    return msg;
  })();

  // Resolve the assignee (real initials, even when it's the current agent)
  const assignedAgent = conversation.assigned_to_id
    ? agents.find((a) => a.id === conversation.assigned_to_id)
    : undefined;
  const assigneeName = conversation.assigned_to_id ? (assignedAgent?.name || 'Agent') : null;
  const assignedToMe = !!conversation.assigned_to_id && conversation.assigned_to_id === currentAgentId;

  const chip = getPriorityChip(conversation);

  // Acquisition badge: the pushed ad name when the ads engine has sent labels,
  // else the creative slug made readable. Absent on organic conversations.
  const adLabel = conversation.ad
    ? (conversation.ad.ad_name || (conversation.ad.slug ? formatAdSlug(conversation.ad.slug) : 'From ad'))
    : null;

  const timestamp = formatTimeAgo(
    conversation.last_message_at || conversation.last_customer_message_at || conversation.created_at
  );

  // Left edge: brand colour (cockpit) takes priority, else selection accent, else none.
  const stripeColor = showBrandStripe && conversation.brand
    ? conversation.brand.color
    : isSelected ? ACCENT : 'transparent';

  return (
    <div
      onClick={handleClick}
      style={{ borderLeftWidth: 3, borderLeftStyle: 'solid', borderLeftColor: stripeColor }}
      className={clsx(
        'group h-full flex items-center cursor-pointer border-b border-hairline transition-colors',
        isMobile ? 'px-4 active:bg-surface-subtle' : 'px-3 hover:bg-surface-subtle',
        isSelected && 'bg-accent-soft'
      )}
    >
      <div className="flex items-start gap-3 w-full">
        {/* Avatar */}
        <div className="relative flex-shrink-0">
          <Avatar
            name={conversation.customer?.name}
            src={conversation.customer?.profile_picture_url}
            sizeClassName="w-11 h-11 text-base"
          />
          {/* Platform glyph */}
          <div className="absolute -bottom-0.5 -right-0.5 w-[18px] h-[18px] bg-surface rounded-full flex items-center justify-center border border-hairline">
            {conversation.channel === 'instagram' ? (
              <Instagram className="w-3 h-3 text-pink-500" />
            ) : (
              <WhatsappIcon className="w-3 h-3 text-green-500" />
            )}
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 min-w-0">
          {/* Line 1: name + assignee + timestamp + unread dot */}
          <div className="flex items-center gap-2">
            <h4 className={clsx(
              'flex-1 min-w-0 truncate text-sm',
              unread ? 'font-semibold text-ink' : 'font-medium text-ink'
            )}>
              {conversation.customer?.name || 'Unknown'}
            </h4>
            <OrderCustomerBadge context={conversation.order_context} compact />
            <div className="flex items-center gap-1.5 flex-shrink-0">
              {showAssignee && assigneeName && (
                <span title={assignedToMe ? 'Assigned to you' : `Assigned to ${assigneeName}`}>
                  <Avatar name={assigneeName} sizeClassName="w-4 h-4 text-[8px]" />
                </span>
              )}
              {timestamp && <span className="text-xs text-ink-faint">{timestamp}</span>}
              {isMobile && (conversation.unread || 0) > 0 ? (
                <span className="min-w-[18px] h-[18px] px-1.5 rounded-full bg-accent text-white text-[10px] font-bold flex items-center justify-center tabular-nums flex-shrink-0">
                  {conversation.unread! > 99 ? '99+' : conversation.unread}
                </span>
              ) : unread ? (
                <span className="w-2 h-2 rounded-full bg-accent flex-shrink-0" />
              ) : null}
            </div>
          </div>

          {/* Line 2: preview + single priority chip */}
          <div className="flex items-center gap-2 mt-0.5">
            <p className={clsx(
              'flex-1 min-w-0 truncate text-xs leading-relaxed',
              unread ? 'text-ink' : 'text-ink-muted'
            )}>
              {lastMessagePreview}
            </p>
            {adLabel && (
              /* Icon only. The ad name is long ("CC-CTWA-Warm-IN-2609 | IG engagers")
                 and crowded the row out of readability; the horn alone says "from an
                 ad", and the name stays one hover away. The full label, ad set and
                 campaign live in the customer panel's Acquisition card. */
              <span
                title={`From ad: ${adLabel}`}
                aria-label={`From ad: ${adLabel}`}
                className="flex-shrink-0 inline-flex items-center text-ink-muted"
              >
                <Megaphone className="w-3.5 h-3.5" />
              </span>
            )}
            {chip && (
              <span className={clsx(
                'inline-flex items-center gap-1 flex-shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium',
                chip.tone === 'urgent'
                  ? 'bg-status-urgent-tint text-status-urgent'
                  : 'bg-status-waiting-tint text-status-waiting'
              )}>
                {chip.tone === 'urgent'
                  ? <AlertTriangle className="w-3 h-3" />
                  : <Clock className="w-3 h-3" />}
                {chip.text}
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
});

export default memo(ConversationList);
