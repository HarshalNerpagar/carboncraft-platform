/**
 * CarbonCraft Inbox - Main Component
 *
 * Modular inbox page with responsive design:
 *
 * Desktop (4-column layout):
 * - FilterSidebar (left)
 * - ConversationList (left-center)
 * - ChatPanel (center)
 * - CustomerPanel (right)
 *
 * Mobile (single-view navigation):
 * - ConversationList (full screen) → tap → ChatPanel (full screen)
 * - FilterSidebar → Bottom sheet via FAB
 * - CustomerPanel → Bottom sheet via header tap
 *
 * Uses InboxContext for shared state management.
 * Components are lazy-loaded for better performance.
 */

import { Suspense, lazy, useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { useSearchParams, useParams } from 'react-router-dom';
import { Loader2, AlertCircle, Filter, SlidersHorizontal, Menu, PanelRightOpen } from 'lucide-react';
import clsx from 'clsx';
import { InboxProvider, useInbox } from './contexts/InboxContext';
import TransferModal from '../../components/TransferModal';
import CreateOrderModal from '../../components/orders/CreateOrderModal';
import ShortcutsHelp from '../../components/ShortcutsHelp';
import BottomSheet from '../../components/ui/BottomSheet';
import { useKeyboardShortcuts, ShortcutAction } from '../../hooks/useKeyboardShortcuts';
import { useLayout } from '../../components/layout/Layout';
import { updateConversationStatus } from '../../services/api';
import CommandPalette, { type Command } from './components/CommandPalette';

// Lazy-load components for code splitting
const FilterSidebar = lazy(() => import('./components/FilterSidebar'));
const ConversationList = lazy(() => import('./components/ConversationList'));
const ChatPanel = lazy(() => import('./components/ChatPanel'));
const CustomerPanel = lazy(() => import('./components/CustomerPanel'));

// Loading fallback component
function LoadingFallback() {
  return (
    <div className="flex items-center justify-center h-full">
      <Loader2 className="w-6 h-6 text-ink-faint animate-spin" />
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
    allConversations,
    agents,
    error,
    searchQuery,
    setSearchQuery,
    setFolder,
    setChips,
    setSelectedTag,
    clearFilters,
    // Mobile state
    isMobile,
    mobileView,
    showCustomerSheet,
    showFilterSheet,
    setShowCustomerSheet,
    setShowFilterSheet,
    navigateToChat,
    navigateBackToList,
  } = useInbox();

  // Get drawer control from Layout
  const { openDrawer } = useLayout();

  const [searchParams, setSearchParams] = useSearchParams();
  const [showTransferModal, setShowTransferModal] = useState(false);
  const [showCreateOrderModal, setShowCreateOrderModal] = useState(false);
  const [showShortcutsHelp, setShowShortcutsHelp] = useState(false);
  // Desktop-only panel visibility (mobile uses sheets). Default: open for context.
  const [showCustomerPanel, setShowCustomerPanel] = useState(true);
  const [showFilterSidebar, setShowFilterSidebar] = useState(true);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [pendingQuickReply, setPendingQuickReply] = useState<string | null>(null);

  // Count active filters for FAB badge
  const activeFilterCount = [
    selectedConversationId !== null ? 0 : 0, // selection doesn't count
    searchQuery ? 1 : 0,
    // Don't count 'all' as active filter
  ].reduce((a, b) => a + b, 0);

  // Ref for composer focus management
  const composerRef = useRef<HTMLTextAreaElement>(null);

  // Command palette (Ctrl/Cmd+K) — navigation + view commands
  const commands = useMemo<Command[]>(() => [
    { id: 'folder-unassigned', label: 'Go to Unassigned', run: () => setFolder('unassigned') },
    { id: 'folder-mine', label: 'Go to Mine', run: () => setFolder('mine') },
    { id: 'folder-all', label: 'Go to All', run: () => setFolder('all') },
    { id: 'folder-resolved', label: 'Go to Resolved', run: () => setFolder('resolved') },
    { id: 'toggle-customer', label: 'Toggle customer panel', hint: 'Ctrl+I', run: () => setShowCustomerPanel((p) => !p) },
    { id: 'toggle-filters', label: 'Toggle filter sidebar', hint: 'Ctrl+B', run: () => setShowFilterSidebar((p) => !p) },
    { id: 'focus-composer', label: 'Reply (focus composer)', run: () => composerRef.current?.focus() },
    { id: 'shortcuts', label: 'Keyboard shortcuts', hint: '?', run: () => setShowShortcutsHelp(true) },
  ], [setFolder]);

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
        case ShortcutAction.ASSIGN_CONVERSATION:
          if (selectedConversation) {
            setShowTransferModal(true);
          }
          break;
        case ShortcutAction.MARK_RESOLVED:
          if (selectedConversationId && selectedConversation?.status !== 'resolved') {
            if (window.confirm('Mark this conversation as resolved?')) {
              updateConversationStatus(selectedConversationId, 'resolved').catch(
                (e) => console.error('Failed to mark resolved:', e)
              );
            }
          }
          break;
        case ShortcutAction.MARK_UNREAD:
          if (selectedConversationId && !selectedConversation?.needs_attention) {
            updateConversationStatus(selectedConversationId, undefined, undefined, true).catch(
              (e) => console.error('Failed to mark unread:', e)
            );
          }
          break;

        // Filters
        case ShortcutAction.FILTER_ALL:
          setFolder('all');
          setChips([]);
          setSelectedTag(null);
          break;
        case ShortcutAction.FILTER_UNREAD:
          setFolder('all');
          setChips(['unreplied']);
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
          setShowCommandPalette(true);
          break;
        case ShortcutAction.SHOW_SHORTCUTS_HELP:
          setShowShortcutsHelp(true);
          break;

        // Search
        case ShortcutAction.FOCUS_SEARCH:
          // Focus search is handled by the ConversationList component
          break;
        case ShortcutAction.CLEAR_SEARCH:
          if (showCommandPalette) {
            setShowCommandPalette(false);
          } else if (showShortcutsHelp) {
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
      setFolder,
      setChips,
      setSelectedTag,
      searchQuery,
      clearFilters,
      showShortcutsHelp,
      showTransferModal,
      showCreateOrderModal,
      showCommandPalette,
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
      setFolder('all');
      setSelectedTag(null);
    }

    if (conversationParam) {
      setSelectedConversationId(conversationParam);
    }
  }, [searchParams, setSearchQuery, setFolder, setSelectedTag, setSelectedConversationId]);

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
    <div className="h-dvh flex relative overflow-hidden">
      {/* ===== DESKTOP LAYOUT ===== */}
      {!isMobile && (
        <>
          {/* Filter Sidebar - Desktop */}
          {showFilterSidebar && (
            <Suspense fallback={<div className="w-56 border-r border-hairline bg-surface"><LoadingFallback /></div>}>
              <FilterSidebar />
            </Suspense>
          )}

          {/* Conversation List - Desktop */}
          <Suspense fallback={<div className="w-80 border-r border-hairline bg-surface"><LoadingFallback /></div>}>
            <ConversationList />
          </Suspense>

          {/* Chat Panel - Desktop */}
          <Suspense fallback={<div className="flex-1 bg-surface-subtle"><LoadingFallback /></div>}>
            <ChatPanel
              onShowTransferModal={() => setShowTransferModal(true)}
              onShowCustomerPanel={() => setShowCustomerPanel(prev => !prev)}
              composerRef={composerRef}
              pendingQuickReply={pendingQuickReply}
              onQuickReplyApplied={() => setPendingQuickReply(null)}
            />
          </Suspense>

          {/* Customer Panel - Desktop (collapsible) */}
          {selectedConversation && showCustomerPanel && (
            <Suspense fallback={<div className="w-72 border-l border-hairline bg-surface"><LoadingFallback /></div>}>
              <CustomerPanel
                onCreateOrder={() => setShowCreateOrderModal(true)}
                onSelectQuickReply={setPendingQuickReply}
                onClose={() => setShowCustomerPanel(false)}
              />
            </Suspense>
          )}
          {/* Slim toggle tab — shown when the panel is collapsed */}
          {selectedConversation && !showCustomerPanel && (
            <button
              onClick={() => setShowCustomerPanel(true)}
              title="Show customer details (Ctrl+I)"
              aria-label="Show customer details"
              className="w-9 flex-shrink-0 border-l border-hairline bg-surface flex items-start justify-center pt-4 text-ink-faint hover:text-ink hover:bg-surface-subtle transition-colors"
            >
              <PanelRightOpen className="w-4 h-4" />
            </button>
          )}
        </>
      )}

      {/* ===== MOBILE LAYOUT ===== */}
      {isMobile && (
        <>
          {/* Conversation List View - Mobile */}
          {mobileView === 'list' && (
            <div className="flex-1 flex flex-col">
              {/* Mobile Header with hamburger menu */}
              <header className="sticky top-0 z-40 bg-surface border-b border-hairline px-4 h-14 flex items-center gap-3">
                <button
                  onClick={openDrawer}
                  className="p-2 -ml-2 text-ink-muted hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors touch-target"
                  aria-label="Open menu"
                >
                  <Menu className="w-5 h-5" />
                </button>
                <h1 className="flex-1 font-semibold text-ink">Inbox</h1>
              </header>

              <Suspense fallback={<div className="flex-1 bg-white"><LoadingFallback /></div>}>
                <ConversationList />
              </Suspense>

              {/* Floating Action Button for Filters */}
              <button
                onClick={() => setShowFilterSheet(true)}
                className={clsx(
                  'fixed bottom-6 right-6 w-14 h-14 rounded-full shadow-lg',
                  'bg-accent text-white',
                  'flex items-center justify-center',
                  'hover:bg-accent-strong active:scale-95 transition-all',
                  'z-40'
                )}
                aria-label="Open filters"
              >
                <SlidersHorizontal className="w-6 h-6" />
                {activeFilterCount > 0 && (
                  <span className="absolute top-0 right-0 w-4 h-4 bg-status-urgent text-white text-[10px] font-bold rounded-full flex items-center justify-center ring-2 ring-surface">
                    {activeFilterCount}
                  </span>
                )}
              </button>
            </div>
          )}

          {/* Chat View - Mobile */}
          {mobileView === 'chat' && (
            <div className="flex-1 min-h-0 flex flex-col overflow-hidden max-w-full">
              <Suspense fallback={<div className="flex-1 bg-surface-subtle"><LoadingFallback /></div>}>
                <ChatPanel
                  onShowTransferModal={() => setShowTransferModal(true)}
                  onShowCustomerPanel={() => setShowCustomerSheet(true)}
                  onBack={navigateBackToList}
                  composerRef={composerRef}
                  pendingQuickReply={pendingQuickReply}
                  onQuickReplyApplied={() => setPendingQuickReply(null)}
                />
              </Suspense>
            </div>
          )}

          {/* Filter Sidebar - Mobile Bottom Sheet */}
          <BottomSheet
            open={showFilterSheet}
            onClose={() => setShowFilterSheet(false)}
            title="Filters"
            maxHeight={85}
          >
            <Suspense fallback={<LoadingFallback />}>
              <FilterSidebar onFilterSelect={() => setShowFilterSheet(false)} />
            </Suspense>
          </BottomSheet>

          {/* Customer Panel - Mobile Bottom Sheet */}
          <BottomSheet
            open={showCustomerSheet}
            onClose={() => setShowCustomerSheet(false)}
            title="Customer Details"
            maxHeight={85}
          >
            <Suspense fallback={<LoadingFallback />}>
              <CustomerPanel
                onCreateOrder={() => {
                  setShowCustomerSheet(false);
                  setShowCreateOrderModal(true);
                }}
                onSelectQuickReply={(text) => {
                  setPendingQuickReply(text);
                  setShowCustomerSheet(false);
                }}
              />
            </Suspense>
          </BottomSheet>
        </>
      )}

      {/* ===== MODALS (Shared) ===== */}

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

      {/* Command Palette (Ctrl/Cmd+K) */}
      <CommandPalette
        open={showCommandPalette}
        onClose={() => setShowCommandPalette(false)}
        conversations={allConversations}
        commands={commands}
        onJumpToConversation={(id) => navigateToChat(id)}
      />
    </div>
  );
}

// Main export with Provider wrapper
export default function Inbox() {
  // When the route is /inbox/:brandSlug, lock the whole view to that brand.
  const { brandSlug } = useParams<{ brandSlug?: string }>();
  return (
    <InboxProvider lockedBrandSlug={brandSlug}>
      <InboxContent />
    </InboxProvider>
  );
}
