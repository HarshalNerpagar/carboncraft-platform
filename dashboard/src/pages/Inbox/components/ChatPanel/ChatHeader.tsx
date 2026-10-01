import { OrderCustomerBadge } from '../../../../components/inbox/OrderContext';
/**
 * CarbonCraft Inbox - Chat Header
 *
 * Single 56px toolbar: customer (tappable to open the context panel) + the live
 * 24h-window status, then the assignment control, Resolve/Reopen, and a ⋮ menu.
 * The "Replying as <brand>" guardrail now lives by the composer (where you reply).
 */

import { memo } from 'react';
import {
  UserPlus,
  Check,
  RotateCcw,
  ArrowLeft,
  ChevronRight,
  Sparkles,
} from 'lucide-react';
import clsx from 'clsx';
import { useIsMobile } from '../../../../hooks/useMediaQuery';
import Avatar from '../../../../components/Avatar';
import ConversationMenu from './ConversationMenu';
import HandlerStatus from './HandlerStatus';
import type { Conversation, Agent } from '../../types';

interface ChatHeaderProps {
  conversation: Conversation;
  agents: Agent[];
  currentAgentId?: string;
  isAdmin: boolean;
  onAssignToMe: () => void;
  onUnassign: () => void;
  onTransfer: () => void;
  onShowCustomerPanel?: () => void;
  onBack?: () => void;
  onShowMira?: () => void;
  isAssigning: boolean;
  isUnassigning: boolean;
  onMarkResolved?: () => void;
  onReopen?: () => void;
  onMarkUnread?: () => void;
  isResolving?: boolean;
}

// Live 24h messaging-window status (from the customer's last message).
function getWindowPill(conversation: Conversation): { text: string; urgent: boolean } | null {
  if (!conversation.last_customer_message_at) return null;
  const remaining =
    new Date(conversation.last_customer_message_at).getTime() + 24 * 60 * 60 * 1000 - Date.now();
  if (remaining <= 0) return { text: 'Window closed', urgent: true };
  const h = Math.floor(remaining / (60 * 60 * 1000));
  const m = Math.floor((remaining % (60 * 60 * 1000)) / 60000);
  if (h < 2) return { text: `${h > 0 ? `${h}h ` : ''}${m}m left`, urgent: true };
  return { text: `${h}h left`, urgent: false };
}

function ChatHeader({
  conversation,
  agents,
  currentAgentId,
  isAdmin,
  onAssignToMe,
  onUnassign,
  onTransfer,
  onShowCustomerPanel,
  onBack,
  onShowMira,
  isAssigning,
  onMarkResolved,
  onReopen,
  onMarkUnread,
  isResolving,
}: ChatHeaderProps) {
  const isMobile = useIsMobile();
  const isAssignedToMe = conversation.assigned_to_id === currentAgentId;
  const assignedAgent = conversation.assigned_to_id
    ? agents.find((a) => a.id === conversation.assigned_to_id)
    : undefined;
  const assigneeLabel = conversation.assigned_to_id
    ? isAssignedToMe ? 'You' : (assignedAgent?.name?.split(' ')[0] || 'Agent')
    : null;
  const isResolved = conversation.status === 'resolved';
  const isInstagram = conversation.channel === 'instagram';
  const identifier = isInstagram
    ? (conversation.customer?.instagram_username
        ? `@${conversation.customer.instagram_username}`
        : (conversation.customer?.phone || 'Instagram'))
    : (conversation.customer?.phone || 'No phone');
  const windowPill = getWindowPill(conversation);

  return (
    <>
    <div className="px-2 sm:px-3 h-14 shrink-0 flex items-center gap-2 bg-surface border-b border-hairline">
      {/* Back button — mobile only */}
      {isMobile && onBack && (
        <button
          onClick={onBack}
          className="p-2.5 -ml-1 min-w-[44px] min-h-[44px] flex items-center justify-center text-ink-muted hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors"
          aria-label="Go back"
        >
          <ArrowLeft className="w-5 h-5" />
        </button>
      )}

      {/* Customer info — tappable to toggle the context panel */}
      <button
        onClick={onShowCustomerPanel || undefined}
        disabled={!onShowCustomerPanel}
        className={clsx(
          'flex items-center gap-2.5 min-w-0 flex-1 text-left rounded-lg px-1.5 py-1 -mx-1',
          onShowCustomerPanel && 'hover:bg-surface-subtle transition-colors cursor-pointer'
        )}
      >
        <Avatar
          name={conversation.customer?.name}
          src={conversation.customer?.profile_picture_url}
          sizeClassName={isMobile ? 'w-10 h-10 text-base' : 'w-9 h-9 text-sm'}
          className="flex-shrink-0"
        />
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 min-w-0">
            <p className="font-semibold text-ink truncate text-sm leading-tight">{conversation.customer?.name || 'Unknown'}</p>
            <OrderCustomerBadge context={conversation.order_context} compact />
          </div>
          {/* Desktop: identifier + window. Mobile: only an urgent window pill —
              the phone/handle live one tap away in the customer sheet. */}
          {isMobile ? (
            windowPill?.urgent && (
              <p className="text-xs text-status-urgent font-medium truncate leading-tight mt-0.5">
                {windowPill.text}
              </p>
            )
          ) : (
            <p className="text-xs text-ink-muted flex items-center gap-1.5 truncate leading-tight mt-0.5">
              <span className="truncate">{identifier}</span>
              {windowPill && (
                <>
                  <span className="text-ink-faint">·</span>
                  <span className={clsx('flex-shrink-0', windowPill.urgent ? 'text-status-urgent font-medium' : 'text-ink-faint')}>
                    {windowPill.text}
                  </span>
                </>
              )}
            </p>
          )}
        </div>
        {onShowCustomerPanel && (
          <ChevronRight className="w-4 h-4 text-ink-faint flex-shrink-0 hidden sm:block" />
        )}
      </button>

      {/* Right cluster: assignment · resolve · menu */}
      <div className="flex items-center gap-1.5 flex-shrink-0">
        {onShowMira && <button onClick={onShowMira} aria-label="Work with Mira" title="Work with Mira privately" className="inline-flex min-h-[40px] min-w-[40px] items-center justify-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100"><Sparkles className="h-4 w-4" /><span className="hidden sm:inline">Mira</span></button>}
        {!conversation.assigned_to_id ? (
          <button
            onClick={onAssignToMe}
            disabled={isAssigning}
            className={clsx(
              'inline-flex items-center gap-1.5 px-2.5 py-1.5 text-sm font-medium rounded-lg bg-accent text-white hover:bg-accent-strong transition-colors disabled:opacity-50',
              isMobile && 'min-w-[44px] min-h-[44px] justify-center'
            )}
          >
            <UserPlus className="w-4 h-4" />
            <span className="hidden md:inline">Assign to me</span>
          </button>
        ) : (
          <span
            className="inline-flex items-center gap-1.5 pl-1 pr-2 py-1 rounded-lg bg-surface-inset"
            title={isAssignedToMe ? 'Assigned to you' : `Assigned to ${assigneeLabel}`}
          >
            <Avatar name={assignedAgent?.name || 'Agent'} sizeClassName="w-5 h-5 text-[9px]" />
            <span className="text-xs font-medium text-ink-muted hidden md:inline">{assigneeLabel}</span>
          </span>
        )}

        {!isResolved ? (
          <button
            onClick={onMarkResolved}
            disabled={isResolving}
            title="Resolve (Ctrl+Shift+R)"
            className={clsx(
              'inline-flex items-center gap-1.5 px-2.5 py-1.5 text-sm font-medium rounded-lg border border-hairline text-ink-muted hover:bg-surface-subtle hover:text-ink transition-colors disabled:opacity-50',
              isMobile && 'min-w-[44px] min-h-[44px] justify-center'
            )}
          >
            <Check className="w-4 h-4" />
            <span className="hidden lg:inline">Resolve</span>
          </button>
        ) : (
          <button
            onClick={onReopen}
            title="Reopen conversation"
            className={clsx(
              'inline-flex items-center gap-1.5 px-2.5 py-1.5 text-sm font-medium rounded-lg border border-hairline text-ink-muted hover:bg-surface-subtle hover:text-ink transition-colors',
              isMobile && 'min-w-[44px] min-h-[44px] justify-center'
            )}
          >
            <RotateCcw className="w-4 h-4" />
            <span className="hidden lg:inline">Reopen</span>
          </button>
        )}

        <ConversationMenu
          conversation={conversation}
          isAdmin={isAdmin}
          hasMultipleAgents={(agents?.length || 0) > 1}
          isAssignedToMe={isAssignedToMe}
          onMarkUnread={onMarkUnread || (() => {})}
          onUnassign={onUnassign}
          onTransfer={onTransfer}
        />
      </div>
    </div>
    <HandlerStatus conversationId={conversation.id} />
    </>
  );
}

export default memo(ChatHeader);
