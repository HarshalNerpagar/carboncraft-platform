/**
 * CarbonCraft Inbox - Keyboard Shortcuts Hook
 *
 * Provides keyboard navigation and actions for the Inbox.
 * Supports conversation navigation, message sending, and quick actions.
 */

import { useEffect, useCallback, useRef } from 'react';

// Shortcut action types
export const ShortcutAction = {
  // Navigation
  NEXT_CONVERSATION: 'next_conversation',
  PREV_CONVERSATION: 'prev_conversation',
  FIRST_CONVERSATION: 'first_conversation',
  LAST_CONVERSATION: 'last_conversation',

  // Message actions
  SEND_MESSAGE: 'send_message',
  FOCUS_COMPOSER: 'focus_composer',

  // Quick actions
  TOGGLE_AI: 'toggle_ai',
  ASSIGN_CONVERSATION: 'assign_conversation',
  MARK_RESOLVED: 'mark_resolved',
  MARK_UNREAD: 'mark_unread',

  // Filters
  FILTER_ALL: 'filter_all',
  FILTER_UNREAD: 'filter_unread',
  FILTER_AI_OFF: 'filter_ai_off',
  FILTER_HOT_LEADS: 'filter_hot_leads',

  // UI
  TOGGLE_CUSTOMER_PANEL: 'toggle_customer_panel',
  TOGGLE_FILTER_SIDEBAR: 'toggle_filter_sidebar',
  OPEN_COMMAND_PALETTE: 'open_command_palette',
  SHOW_SHORTCUTS_HELP: 'show_shortcuts_help',

  // Search
  FOCUS_SEARCH: 'focus_search',
  CLEAR_SEARCH: 'clear_search',
} as const;

export type ShortcutAction = typeof ShortcutAction[keyof typeof ShortcutAction];

// Shortcut definition
export interface ShortcutDefinition {
  key: string;
  ctrl?: boolean;
  shift?: boolean;
  alt?: boolean;
  meta?: boolean;
  action: ShortcutAction;
  description: string;
  category: 'navigation' | 'actions' | 'filters' | 'ui';
}

// Default shortcuts configuration
export const DEFAULT_SHORTCUTS: ShortcutDefinition[] = [
  // Navigation shortcuts
  {
    key: 'ArrowDown',
    action: ShortcutAction.NEXT_CONVERSATION,
    description: 'Next conversation',
    category: 'navigation',
  },
  {
    key: 'ArrowUp',
    action: ShortcutAction.PREV_CONVERSATION,
    description: 'Previous conversation',
    category: 'navigation',
  },
  {
    key: 'j',
    action: ShortcutAction.NEXT_CONVERSATION,
    description: 'Next conversation (vim-style)',
    category: 'navigation',
  },
  {
    key: 'k',
    action: ShortcutAction.PREV_CONVERSATION,
    description: 'Previous conversation (vim-style)',
    category: 'navigation',
  },
  {
    key: 'Home',
    ctrl: true,
    action: ShortcutAction.FIRST_CONVERSATION,
    description: 'First conversation',
    category: 'navigation',
  },
  {
    key: 'End',
    ctrl: true,
    action: ShortcutAction.LAST_CONVERSATION,
    description: 'Last conversation',
    category: 'navigation',
  },

  // Message actions
  {
    key: 'Enter',
    ctrl: true,
    action: ShortcutAction.SEND_MESSAGE,
    description: 'Send message',
    category: 'actions',
  },
  {
    key: 'Enter',
    meta: true,
    action: ShortcutAction.SEND_MESSAGE,
    description: 'Send message (Mac)',
    category: 'actions',
  },
  {
    key: '/',
    action: ShortcutAction.FOCUS_COMPOSER,
    description: 'Focus message composer',
    category: 'actions',
  },

  // Quick actions
  {
    key: 't',
    ctrl: true,
    shift: true,
    action: ShortcutAction.TOGGLE_AI,
    description: 'Toggle AI for conversation',
    category: 'actions',
  },
  {
    key: 'a',
    ctrl: true,
    shift: true,
    action: ShortcutAction.ASSIGN_CONVERSATION,
    description: 'Assign conversation',
    category: 'actions',
  },
  {
    key: 'r',
    ctrl: true,
    shift: true,
    action: ShortcutAction.MARK_RESOLVED,
    description: 'Mark as resolved',
    category: 'actions',
  },
  {
    key: 'u',
    ctrl: true,
    shift: true,
    action: ShortcutAction.MARK_UNREAD,
    description: 'Mark as unread',
    category: 'actions',
  },

  // Filter shortcuts (Alt + number)
  {
    key: '1',
    alt: true,
    action: ShortcutAction.FILTER_ALL,
    description: 'Show all conversations',
    category: 'filters',
  },
  {
    key: '2',
    alt: true,
    action: ShortcutAction.FILTER_UNREAD,
    description: 'Show unread only',
    category: 'filters',
  },
  {
    key: '3',
    alt: true,
    action: ShortcutAction.FILTER_AI_OFF,
    description: 'Show AI-off conversations',
    category: 'filters',
  },
  {
    key: '4',
    alt: true,
    action: ShortcutAction.FILTER_HOT_LEADS,
    description: 'Show hot leads',
    category: 'filters',
  },

  // UI shortcuts
  {
    key: 'i',
    ctrl: true,
    action: ShortcutAction.TOGGLE_CUSTOMER_PANEL,
    description: 'Toggle customer info panel',
    category: 'ui',
  },
  {
    key: 'b',
    ctrl: true,
    action: ShortcutAction.TOGGLE_FILTER_SIDEBAR,
    description: 'Toggle filter sidebar',
    category: 'ui',
  },
  {
    key: 'k',
    ctrl: true,
    action: ShortcutAction.OPEN_COMMAND_PALETTE,
    description: 'Open command palette',
    category: 'ui',
  },
  {
    key: '?',
    shift: true,
    action: ShortcutAction.SHOW_SHORTCUTS_HELP,
    description: 'Show keyboard shortcuts',
    category: 'ui',
  },

  // Search
  {
    key: 'f',
    ctrl: true,
    action: ShortcutAction.FOCUS_SEARCH,
    description: 'Focus search',
    category: 'ui',
  },
  {
    key: 'Escape',
    action: ShortcutAction.CLEAR_SEARCH,
    description: 'Clear search / Close modal',
    category: 'ui',
  },
];

// Check if an element is an input field
function isInputElement(element: Element | null): boolean {
  if (!element) return false;
  const tagName = element.tagName.toLowerCase();
  return (
    tagName === 'input' ||
    tagName === 'textarea' ||
    tagName === 'select' ||
    (element as HTMLElement).isContentEditable
  );
}

// Match a keyboard event to a shortcut
function matchesShortcut(event: KeyboardEvent, shortcut: ShortcutDefinition): boolean {
  // Check modifiers
  if (shortcut.ctrl && !event.ctrlKey) return false;
  if (shortcut.shift && !event.shiftKey) return false;
  if (shortcut.alt && !event.altKey) return false;
  if (shortcut.meta && !event.metaKey) return false;

  // Check that we don't have extra modifiers (except for modifier-only shortcuts)
  if (!shortcut.ctrl && event.ctrlKey) return false;
  if (!shortcut.shift && event.shiftKey && shortcut.key !== '?') return false;
  if (!shortcut.alt && event.altKey) return false;
  if (!shortcut.meta && event.metaKey) return false;

  // Check key
  return event.key === shortcut.key || event.key.toLowerCase() === shortcut.key.toLowerCase();
}

// Format shortcut for display
export function formatShortcut(shortcut: ShortcutDefinition): string {
  const parts: string[] = [];

  if (shortcut.ctrl) parts.push('Ctrl');
  if (shortcut.alt) parts.push('Alt');
  if (shortcut.shift) parts.push('Shift');
  if (shortcut.meta) parts.push('⌘');

  // Format the key nicely
  let keyDisplay = shortcut.key;
  switch (shortcut.key) {
    case 'ArrowUp': keyDisplay = '↑'; break;
    case 'ArrowDown': keyDisplay = '↓'; break;
    case 'ArrowLeft': keyDisplay = '←'; break;
    case 'ArrowRight': keyDisplay = '→'; break;
    case 'Enter': keyDisplay = '↵'; break;
    case 'Escape': keyDisplay = 'Esc'; break;
    case ' ': keyDisplay = 'Space'; break;
    default: keyDisplay = shortcut.key.toUpperCase();
  }

  parts.push(keyDisplay);

  return parts.join(' + ');
}

// Get shortcuts grouped by category
export function getShortcutsByCategory(): Record<string, ShortcutDefinition[]> {
  const categories: Record<string, ShortcutDefinition[]> = {
    navigation: [],
    actions: [],
    filters: [],
    ui: [],
  };

  for (const shortcut of DEFAULT_SHORTCUTS) {
    categories[shortcut.category].push(shortcut);
  }

  return categories;
}

// Hook options
interface UseKeyboardShortcutsOptions {
  enabled?: boolean;
  onAction: (action: ShortcutAction) => void;
  allowInInputs?: ShortcutAction[];
}

/**
 * Hook for handling keyboard shortcuts in the Inbox.
 */
export function useKeyboardShortcuts({
  enabled = true,
  onAction,
  allowInInputs = [ShortcutAction.SEND_MESSAGE, ShortcutAction.CLEAR_SEARCH],
}: UseKeyboardShortcutsOptions): void {
  const onActionRef = useRef(onAction);

  // Keep callback ref up to date
  useEffect(() => {
    onActionRef.current = onAction;
  }, [onAction]);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (!enabled) return;

      // Check if we're in an input field
      const inInput = isInputElement(document.activeElement);

      // Find matching shortcut
      for (const shortcut of DEFAULT_SHORTCUTS) {
        if (matchesShortcut(event, shortcut)) {
          // Skip if in input and action not allowed
          if (inInput && !allowInInputs.includes(shortcut.action)) {
            continue;
          }

          // Prevent default browser behavior
          event.preventDefault();
          event.stopPropagation();

          // Execute action
          onActionRef.current(shortcut.action);
          return;
        }
      }
    },
    [enabled, allowInInputs]
  );

  useEffect(() => {
    if (!enabled) return;

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [enabled, handleKeyDown]);
}

export default useKeyboardShortcuts;
