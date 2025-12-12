/**
 * CarbonCraft Inbox - Main Component
 *
 * Modular inbox page with:
 * - FilterSidebar (left)
 * - ConversationList (left-center)
 * - ChatPanel (center)
 * - CustomerPanel (right)
 *
 * Uses InboxContext for shared state management.
 * Components are lazy-loaded for better performance.
 */

import { Suspense, lazy, useState, useEffect, useCallback, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Loader2, AlertCircle } from 'lucide-react';
import { InboxProvider, useInbox } from './contexts/InboxContext';
import TransferModal from '../../components/TransferModal';
import CreateOrderModal from '../../components/orders/CreateOrderModal';
import ShortcutsHelp from '../../components/ShortcutsHelp';
import { useKeyboardShortcuts, ShortcutAction } from '../../hooks/useKeyboardShortcuts';

// Lazy-load components for code splitting
const FilterSidebar = lazy(() => import('./components/FilterSidebar'));
const ConversationList = lazy(() => import('./components/ConversationList'));
const ChatPanel = lazy(() => import('./components/ChatPanel'));
const CustomerPanel = lazy(() => import('./components/CustomerPanel'));

// Loading fallback component
function LoadingFallback() {
  return (
    <div className="flex items-center justify-center h-full">
      <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
    </div>
  );
}

// Inner content component that uses the context
function InboxContent() {
  const {
    selectedConversation,
    selectedConversationId,
    setSelectedConversationId,
    filteredConversations,
    agents,
    error,
    searchQuery,
    setSearchQuery,
    setSelectedFilter,
    setAssignmentFilter,
    setSelectedTag,
    clearFilters,
  } = useInbox();

  const [searchParams, setSearchParams] = useSearchParams();
  const [showTransferModal, setShowTransferModal] = useState(false);
  const [showCreateOrderModal, setShowCreateOrderModal] = useState(false);
  const [showShortcutsHelp, setShowShortcutsHelp] = useState(false);
  const [showCustomerPanel, setShowCustomerPanel] = useState(true);
  const [showFilterSidebar, setShowFilterSidebar] = useState(true);
  const [pendingQuickReply, setPendingQuickReply] = useState<string | null>(null);

  // Ref for composer focus management
  const composerRef = useRef<HTMLTextAreaElement>(null);

  // Handle keyboard shortcut actions
  const handleShortcutAction = useCallback(
    (action: ShortcutAction) => {
      switch (action) {
        // Navigation
        case ShortcutAction.NEXT_CONVERSATION: {
          const currentIndex = filteredConversations.findIndex(
            (c) => c.id === selectedConversationId
          );
          if (currentIndex < filteredConversations.length - 1) {
            setSelectedConversationId(filteredConversations[currentIndex + 1].id);
          }
          break;
        }
        case ShortcutAction.PREV_CONVERSATION: {
          const currentIndex = filteredConversations.findIndex(
            (c) => c.id === selectedConversationId
          );
          if (currentIndex > 0) {
            setSelectedConversationId(filteredConversations[currentIndex - 1].id);
          }
          break;
        }
        case ShortcutAction.FIRST_CONVERSATION:
          if (filteredConversations.length > 0) {
            setSelectedConversationId(filteredConversations[0].id);
          }
          break;
        case ShortcutAction.LAST_CONVERSATION:
          if (filteredConversations.length > 0) {
            setSelectedConversationId(
              filteredConversations[filteredConversations.length - 1].id
            );
          }
          break;

        // Message actions
        case ShortcutAction.SEND_MESSAGE:
          // Handled by the ChatPanel component directly
          break;
        case ShortcutAction.FOCUS_COMPOSER:
          composerRef.current?.focus();
          break;

        // Quick actions
        case ShortcutAction.TOGGLE_AI:
          // TODO: Implement toggle AI mutation
          break;
        case ShortcutAction.ASSIGN_CONVERSATION:
          if (selectedConversation) {
            setShowTransferModal(true);
          }
          break;
        case ShortcutAction.MARK_RESOLVED:
          // TODO: Implement mark resolved mutation
          break;
        case ShortcutAction.MARK_UNREAD:
          // TODO: Implement mark unread mutation
          break;

        // Filters
        case ShortcutAction.FILTER_ALL:
          setSelectedFilter('all');
          setAssignmentFilter('all');
          setSelectedTag(null);
          break;
        case ShortcutAction.FILTER_UNREAD:
          setSelectedFilter('unread');
          break;
        case ShortcutAction.FILTER_AI_OFF:
          setSelectedFilter('ai_handling');
          break;
        case ShortcutAction.FILTER_HOT_LEADS:
          setSelectedTag('hot_lead');
          break;

        // UI
        case ShortcutAction.TOGGLE_CUSTOMER_PANEL:
          setShowCustomerPanel((prev) => !prev);
          break;
        case ShortcutAction.TOGGLE_FILTER_SIDEBAR:
          setShowFilterSidebar((prev) => !prev);
          break;
        case ShortcutAction.OPEN_COMMAND_PALETTE:
          // TODO: Implement command palette
          break;
        case ShortcutAction.SHOW_SHORTCUTS_HELP:
          setShowShortcutsHelp(true);
          break;

        // Search
        case ShortcutAction.FOCUS_SEARCH:
          // Focus search is handled by the ConversationList component
          break;
        case ShortcutAction.CLEAR_SEARCH:
          if (showShortcutsHelp) {
            setShowShortcutsHelp(false);
          } else if (showTransferModal) {
            setShowTransferModal(false);
          } else if (showCreateOrderModal) {
            setShowCreateOrderModal(false);
          } else if (searchQuery) {
            clearFilters();
          }
          break;
      }
    },
    [
      filteredConversations,
      selectedConversationId,
      selectedConversation,
      setSelectedConversationId,
      setSelectedFilter,
      setAssignmentFilter,
      setSelectedTag,
      searchQuery,
      clearFilters,
      showShortcutsHelp,
      showTransferModal,
      showCreateOrderModal,
    ]
  );

  // Register keyboard shortcuts
  useKeyboardShortcuts({
    enabled: true,
    onAction: handleShortcutAction,
  });

  // Read URL search params on mount and apply them
  useEffect(() => {
    const searchParam = searchParams.get('search');
    const conversationParam = searchParams.get('conversation');

    if (searchParam) {
      setSearchQuery(searchParam);
      setSelectedFilter('all');
      setAssignmentFilter('all');
      setSelectedTag(null);
    }

    if (conversationParam) {
      setSelectedConversationId(conversationParam);
    }
  }, [searchParams, setSearchQuery, setSelectedFilter, setAssignmentFilter, setSelectedTag, setSelectedConversationId]);

  // Select first conversation by default (only if no URL params)
  useEffect(() => {
    if (filteredConversations.length > 0 && !selectedConversationId && !searchParams.get('search')) {
      setSelectedConversationId(filteredConversations[0].id);
    }
  }, [filteredConversations, selectedConversationId, searchParams, setSelectedConversationId]);

  // Auto-select first matching conversation when search is applied from URL
  useEffect(() => {
    if (searchQuery && filteredConversations.length > 0 && searchParams.get('search')) {
      setSelectedConversationId(filteredConversations[0].id);
    }
  }, [filteredConversations.length, searchQuery, searchParams, setSelectedConversationId]);

  // Error state
  if (error) {
    return (
      <div className="h-screen flex items-center justify-center">
        <div className="text-center">
          <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <p className="text-gray-600">Failed to load conversations</p>
          <p className="text-sm text-gray-400 mt-1">
            Make sure the backend server is running
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex">
      {/* Filter Sidebar */}
      {showFilterSidebar && (
        <Suspense fallback={<div className="w-56 border-r border-gray-200 bg-white"><LoadingFallback /></div>}>
          <FilterSidebar />
        </Suspense>
      )}

      {/* Conversation List */}
      <Suspense fallback={<div className="w-80 border-r border-gray-200 bg-white"><LoadingFallback /></div>}>
        <ConversationList />
      </Suspense>

      {/* Chat Panel */}
      <Suspense fallback={<div className="flex-1 bg-gray-50"><LoadingFallback /></div>}>
        <ChatPanel
          onShowTransferModal={() => setShowTransferModal(true)}
          composerRef={composerRef}
          pendingQuickReply={pendingQuickReply}
          onQuickReplyApplied={() => setPendingQuickReply(null)}
        />
      </Suspense>

      {/* Customer Panel */}
      {selectedConversation && showCustomerPanel && (
        <Suspense fallback={<div className="w-72 border-l border-gray-200 bg-white"><LoadingFallback /></div>}>
          <CustomerPanel
            onCreateOrder={() => setShowCreateOrderModal(true)}
            onSelectQuickReply={setPendingQuickReply}
          />
        </Suspense>
      )}

      {/* Transfer Modal */}
      <TransferModal
        isOpen={showTransferModal}
        onClose={() => setShowTransferModal(false)}
        onTransfer={async (toAgentId: string, note?: string) => {
          // Transfer logic is handled inside the modal
          // This is just for compatibility with existing modal
        }}
        agents={agents}
        currentAgentId={selectedConversation?.assigned_to_id || null}
        conversationCustomerName={selectedConversation?.customer?.name || 'Unknown'}
        isTransferring={false}
      />

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={showCreateOrderModal}
        onClose={() => setShowCreateOrderModal(false)}
        preselectedCustomerId={selectedConversation?.customer?.id}
      />

      {/* Keyboard Shortcuts Help Modal */}
      <ShortcutsHelp
        isOpen={showShortcutsHelp}
        onClose={() => setShowShortcutsHelp(false)}
      />
    </div>
  );
}

// Main export with Provider wrapper
export default function Inbox() {
  return (
    <InboxProvider>
      <InboxContent />
    </InboxProvider>
  );
}
