/**
 * CarbonCraft Inbox - Conversation Menu
 *
 * Three-dot dropdown menu with conversation actions:
 * - Mark Resolved / Reopen
 * - Mark as Unread
 * - Transfer to Agent (admin only)
 */

import { memo } from 'react';
import { Menu, MenuButton, MenuItems, MenuItem } from '@headlessui/react';
import { MoreVertical, CheckCircle, RotateCcw, Eye, ArrowRightLeft } from 'lucide-react';
import type { Conversation } from '../../types';

interface ConversationMenuProps {
  conversation: Conversation;
  isAdmin: boolean;
  hasMultipleAgents: boolean;
  onMarkResolved: () => void;
  onReopen: () => void;
  onMarkUnread: () => void;
  onTransfer: () => void;
  isResolving?: boolean;
}

function ConversationMenu({
  conversation,
  isAdmin,
  hasMultipleAgents,
  onMarkResolved,
  onReopen,
  onMarkUnread,
  onTransfer,
  isResolving,
}: ConversationMenuProps) {
  const isResolved = conversation.status === 'resolved';

  return (
    <Menu as="div" className="relative">
      <MenuButton className="p-2.5 min-w-[44px] min-h-[44px] flex items-center justify-center hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors">
        <MoreVertical className="w-5 h-5 text-gray-500" />
      </MenuButton>
      <MenuItems
        anchor="bottom end"
        className="z-50 w-56 bg-white rounded-xl shadow-lg border border-gray-200 py-1 focus:outline-none"
      >
        {!isResolved ? (
          <MenuItem>
            {({ focus }) => (
              <button
                onClick={onMarkResolved}
                disabled={isResolving}
                className={`flex items-center gap-3 w-full px-3 py-3 text-sm ${
                  focus ? 'bg-gray-50 text-gray-900' : 'text-gray-700'
                } disabled:opacity-50`}
              >
                <CheckCircle className="w-4 h-4 text-green-500" />
                <span className="flex-1 text-left">Mark Resolved</span>
                <kbd className="text-xs text-gray-400 hidden sm:inline">Ctrl+Shift+R</kbd>
              </button>
            )}
          </MenuItem>
        ) : (
          <MenuItem>
            {({ focus }) => (
              <button
                onClick={onReopen}
                className={`flex items-center gap-3 w-full px-3 py-3 text-sm ${
                  focus ? 'bg-gray-50 text-gray-900' : 'text-gray-700'
                }`}
              >
                <RotateCcw className="w-4 h-4 text-blue-500" />
                <span className="flex-1 text-left">Reopen</span>
              </button>
            )}
          </MenuItem>
        )}

        {!conversation.needs_attention && (
          <MenuItem>
            {({ focus }) => (
              <button
                onClick={onMarkUnread}
                className={`flex items-center gap-3 w-full px-3 py-3 text-sm ${
                  focus ? 'bg-gray-50 text-gray-900' : 'text-gray-700'
                }`}
              >
                <Eye className="w-4 h-4 text-orange-500" />
                <span className="flex-1 text-left">Mark as Unread</span>
                <kbd className="text-xs text-gray-400 hidden sm:inline">Ctrl+Shift+U</kbd>
              </button>
            )}
          </MenuItem>
        )}

        {isAdmin && hasMultipleAgents && conversation.assigned_to_id && (
          <>
            <div className="my-1 border-t border-gray-100" />
            <MenuItem>
              {({ focus }) => (
                <button
                  onClick={onTransfer}
                  className={`flex items-center gap-3 w-full px-3 py-3 text-sm ${
                    focus ? 'bg-gray-50 text-gray-900' : 'text-gray-700'
                  }`}
                >
                  <ArrowRightLeft className="w-4 h-4 text-purple-500" />
                  <span className="flex-1 text-left">Transfer to Agent</span>
                </button>
              )}
            </MenuItem>
          </>
        )}
      </MenuItems>
    </Menu>
  );
}

export default memo(ConversationMenu);
