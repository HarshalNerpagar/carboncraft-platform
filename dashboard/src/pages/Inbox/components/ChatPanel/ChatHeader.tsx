/**
 * CarbonCraft Inbox - Chat Header
 *
 * Header showing customer info, AI status, and assignment controls.
 */

import { memo } from 'react';
import {
  Phone,
  MoreVertical,
  Bot,
  UserPlus,
  UserMinus,
  ArrowRightLeft,
  Inbox as InboxIcon,
} from 'lucide-react';
import clsx from 'clsx';
import Badge from '../../../../components/ui/Badge';
import type { Conversation, Agent } from '../../types';

interface ChatHeaderProps {
  conversation: Conversation;
  agents: Agent[];
  currentAgentId?: string;
  isAdmin: boolean;
  onAssignToMe: () => void;
  onUnassign: () => void;
  onTransfer: () => void;
  isAssigning: boolean;
  isUnassigning: boolean;
}

function ChatHeader({
  conversation,
  agents,
  currentAgentId,
  isAdmin,
  onAssignToMe,
  onUnassign,
  onTransfer,
  isAssigning,
  isUnassigning,
}: ChatHeaderProps) {
  const isAssignedToMe = conversation.assigned_to_id === currentAgentId;
  const assignedAgentName = conversation.assigned_to_id
    ? isAssignedToMe
      ? 'You'
      : agents.find((a) => a.id === conversation.assigned_to_id)?.name || 'Agent'
    : null;

  return (
    <div className="px-4 py-3 bg-white border-b border-gray-200">
      <div className="flex items-center justify-between">
        {/* Customer Info */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white font-medium">
            {conversation.customer?.name?.charAt(0) || '?'}
          </div>
          <div>
            <p className="font-medium text-gray-900">
              {conversation.customer?.name || 'Unknown'}
            </p>
            <p className="text-sm text-gray-500 flex items-center gap-1">
              <Phone className="w-3 h-3" />
              {conversation.customer?.phone || 'No phone'}
            </p>
          </div>
        </div>

        {/* Right side controls */}
        <div className="flex items-center gap-2">
          <Badge variant={conversation.ai_enabled ? 'info' : 'default'}>
            <Bot className="w-3 h-3 mr-1" />
            {conversation.ai_enabled ? 'AI Active' : 'Manual'}
          </Badge>
          <button className="p-2 hover:bg-gray-100 rounded-lg transition-colors">
            <MoreVertical className="w-5 h-5 text-gray-500" />
          </button>
        </div>
      </div>

      {/* Assignment Bar */}
      <div className="flex items-center justify-between mt-2 pt-2 border-t border-gray-100">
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
        <div className="flex items-center gap-2">
          {!conversation.assigned_to_id ? (
            <button
              onClick={onAssignToMe}
              disabled={isAssigning}
              className="flex items-center gap-1 px-3 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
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
                  className="flex items-center gap-1 px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors disabled:opacity-50"
                >
                  <UserMinus className="w-4 h-4" />
                  Unassign
                </button>
              )}
              {isAdmin && agents.length > 1 && (
                <button
                  onClick={onTransfer}
                  className="flex items-center gap-1 px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors"
                >
                  <ArrowRightLeft className="w-4 h-4" />
                  Transfer
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default memo(ChatHeader);
