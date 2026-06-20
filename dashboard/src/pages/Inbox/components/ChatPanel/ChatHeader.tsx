/**
 * CarbonCraft Inbox - Chat Header
 *
 * Header showing customer info, AI status, and assignment controls.
 * On mobile: includes back button and customer info is tappable to show details.
 */

import { memo } from 'react';
import {
  Phone,
  UserPlus,
  UserMinus,
  ArrowRightLeft,
  Inbox as InboxIcon,
  ArrowLeft,
  ChevronRight,
} from 'lucide-react';
import clsx from 'clsx';
import { useIsMobile } from '../../../../hooks/useMediaQuery';
import Avatar from '../../../../components/Avatar';
import ConversationMenu from './ConversationMenu';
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
  isAssigning: boolean;
  isUnassigning: boolean;
  onMarkResolved?: () => void;
  onReopen?: () => void;
  onMarkUnread?: () => void;
  isResolving?: boolean;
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
  isAssigning,
  isUnassigning,
  onMarkResolved,
  onReopen,
  onMarkUnread,
  isResolving,
}: ChatHeaderProps) {
  const isMobile = useIsMobile();
  const isAssignedToMe = conversation.assigned_to_id === currentAgentId;
  const assignedAgentName = conversation.assigned_to_id
    ? isAssignedToMe
      ? 'You'
      : agents.find((a) => a.id === conversation.assigned_to_id)?.name || 'Agent'
    : null;

  return (
    <div className="px-3 sm:px-4 py-3 bg-white border-b border-gray-200 overflow-hidden">
      <div className="flex items-center justify-between gap-1">
        {/* Left side: Back button (mobile) + Customer Info */}
        <div className="flex items-center gap-3 flex-1 min-w-0">
          {/* Back button - Mobile only */}
          {isMobile && onBack && (
            <button
              onClick={onBack}
              className="p-2.5 -ml-2 min-w-[44px] min-h-[44px] flex items-center justify-center text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors"
              aria-label="Go back"
            >
              <ArrowLeft className="w-5 h-5" />
            </button>
          )}

          {/* Customer Info - Tappable to toggle customer panel */}
          <button
            onClick={onShowCustomerPanel || undefined}
            className={clsx(
              "flex items-center gap-3 min-w-0",
              onShowCustomerPanel && "active:bg-gray-50 rounded-lg p-1 -m-1 transition-colors cursor-pointer"
            )}
            disabled={!onShowCustomerPanel}
          >
            <Avatar
              name={conversation.customer?.name}
              src={conversation.customer?.profile_picture_url}
              sizeClassName="w-10 h-10 text-base"
              className="flex-shrink-0"
            />
            <div className="min-w-0 text-left">
              <p className="font-medium text-gray-900 truncate">
                {conversation.customer?.name || 'Unknown'}
              </p>
              <p className="text-sm text-gray-500 flex items-center gap-1">
                <Phone className="w-3 h-3 flex-shrink-0" />
                <span className="truncate">{conversation.customer?.phone || 'No phone'}</span>
              </p>
            </div>
            {/* Chevron indicator — shows customer panel can be toggled */}
            {onShowCustomerPanel && (
              <ChevronRight className="w-4 h-4 text-gray-400 flex-shrink-0 hidden sm:block" />
            )}
          </button>
        </div>

        {/* Right side controls */}
        <div className="flex items-center gap-1 sm:gap-2 flex-shrink-0 ml-1">
          <ConversationMenu
            conversation={conversation}
            isAdmin={isAdmin}
            hasMultipleAgents={(agents?.length || 0) > 1}
            onMarkResolved={onMarkResolved || (() => {})}
            onReopen={onReopen || (() => {})}
            onMarkUnread={onMarkUnread || (() => {})}
            onTransfer={onTransfer}
            isResolving={isResolving}
          />
        </div>
      </div>

      {/* Assignment Bar - Simplified on mobile */}
      <div className={clsx(
        "flex items-center justify-between mt-2 pt-2 border-t border-gray-100",
        isMobile && "flex-wrap gap-2"
      )}>
        <div className="flex items-center gap-2 text-sm">
          {assignedAgentName ? (
            <>
              <span className="text-gray-500">Assigned to:</span>
              <span className="font-medium text-gray-900">{assignedAgentName}</span>
            </>
          ) : (
            <span className="text-orange-600 font-medium flex items-center gap-1">
              <InboxIcon className="w-4 h-4" />
              Unassigned
            </span>
          )}
        </div>

        {/* Assignment Actions */}
        <div className={clsx(
          "flex items-center gap-2",
          isMobile && "w-full"
        )}>
          {!conversation.assigned_to_id ? (
            <button
              onClick={onAssignToMe}
              disabled={isAssigning}
              className={clsx(
                "flex items-center justify-center gap-1 px-3 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 active:bg-primary-800 transition-colors disabled:opacity-50",
                isMobile && "flex-1 py-2"
              )}
            >
              <UserPlus className="w-4 h-4" />
              Assign to Me
            </button>
          ) : (
            <>
              {isAssignedToMe && (
                <button
                  onClick={onUnassign}
                  disabled={isUnassigning}
                  className={clsx(
                    "flex items-center justify-center gap-1 px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors disabled:opacity-50",
                    isMobile && "flex-1 py-2.5"
                  )}
                >
                  <UserMinus className="w-4 h-4" />
                  Unassign
                </button>
              )}
              {isAdmin && agents.length > 1 && (
                <button
                  onClick={onTransfer}
                  className={clsx(
                    "flex items-center justify-center gap-1 px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors",
                    isMobile && "flex-1 py-2.5"
                  )}
                >
                  <ArrowRightLeft className="w-4 h-4" />
                  Transfer
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {/* Outbound-identity indicator: the brand/number this reply will send from.
          Guardrail so an agent never replies to one brand from another's number. */}
      {conversation.brand && (
        <div className="flex items-center gap-1.5 mt-2 text-xs text-gray-500">
          <span>Replying as</span>
          <span
            className="inline-flex items-center gap-1 font-semibold"
            style={{ color: conversation.brand.color }}
          >
            <span
              className="w-2 h-2 rounded-full"
              style={{ backgroundColor: conversation.brand.color }}
            />
            {conversation.brand.name}
          </span>
          {conversation.channel_display_number && (
            <span className="text-gray-400">· {conversation.channel_display_number}</span>
          )}
        </div>
      )}
    </div>
  );
}

export default memo(ChatHeader);
