/**
 * CarbonCraft Inbox - Conversation Menu
 *
 * Three-dot dropdown for secondary actions (Resolve/Reopen are top-level buttons):
 * - Mark as Unread
 * - Unassign (when it's assigned to you)
 * - Transfer to Agent (admin only)
 *
 * Renders nothing when there are no applicable actions.
 */

import { memo } from 'react';
import { Menu, MenuButton, MenuItems, MenuItem } from '@headlessui/react';
import { MoreVertical, Eye, UserMinus, ArrowRightLeft } from 'lucide-react';
import type { Conversation } from '../../types';

interface ConversationMenuProps {
  conversation: Conversation;
  isAdmin: boolean;
  hasMultipleAgents: boolean;
  isAssignedToMe: boolean;
  onMarkUnread: () => void;
  onUnassign: () => void;
  onTransfer: () => void;
}

function ConversationMenu({
  conversation,
  isAdmin,
  hasMultipleAgents,
  isAssignedToMe,
  onMarkUnread,
  onUnassign,
  onTransfer,
}: ConversationMenuProps) {
  const canMarkUnread = !conversation.needs_attention;
  const canUnassign = isAssignedToMe;
  const canTransfer = isAdmin && hasMultipleAgents && !!conversation.assigned_to_id;

  if (!canMarkUnread && !canUnassign && !canTransfer) return null;

  const itemClass = (focus: boolean) =>
    `flex items-center gap-3 w-full px-3 py-2.5 text-sm ${focus ? 'bg-surface-subtle text-ink' : 'text-ink-muted'}`;

  return (
    <Menu as="div" className="relative">
      <MenuButton className="p-2 min-w-[40px] min-h-[40px] flex items-center justify-center text-ink-muted hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors">
        <MoreVertical className="w-5 h-5" />
      </MenuButton>
      <MenuItems
        anchor="bottom end"
        className="z-50 w-52 bg-surface rounded-xl shadow-card border border-hairline py-1 focus:outline-none"
      >
        {canMarkUnread && (
          <MenuItem>
            {({ focus }) => (
              <button onClick={onMarkUnread} className={itemClass(focus)}>
                <Eye className="w-4 h-4 text-status-waiting" />
                <span className="flex-1 text-left">Mark as Unread</span>
                <kbd className="text-xs text-ink-faint hidden sm:inline">Ctrl+Shift+U</kbd>
              </button>
            )}
          </MenuItem>
        )}

        {canUnassign && (
          <MenuItem>
            {({ focus }) => (
              <button onClick={onUnassign} className={itemClass(focus)}>
                <UserMinus className="w-4 h-4 text-ink-faint" />
                <span className="flex-1 text-left">Unassign</span>
              </button>
            )}
          </MenuItem>
        )}

        {canTransfer && (
          <>
            {(canMarkUnread || canUnassign) && <div className="my-1 border-t border-hairline" />}
            <MenuItem>
              {({ focus }) => (
                <button onClick={onTransfer} className={itemClass(focus)}>
                  <ArrowRightLeft className="w-4 h-4 text-accent" />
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
