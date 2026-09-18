/**
 * CarbonCraft Inbox Context
 *
 * Provides shared state management for all Inbox components.
 * Centralizes filters, selections, and actions.
 * Includes mobile view state management for responsive design.
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useMemo,
  useEffect,
  useRef,
} from 'react';
import type { ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { getConversation } from '../../../services/api';
import type {
  InboxFolder,
  QuickChip,
  ExpandedSections,
  Conversation,
  Agent,
  Brand,
  SourceFilter,
} from '../types';
import type { AdSlugCount } from '../../../services/api';
import { TAG_DEFINITIONS } from '../types';
import {
  useInfiniteConversations,
  useAgents,
  useConversationCounts,
  useResolvedCount,
  useBrands,
} from '../../../hooks/useApi';
import { useAuth } from '../../../contexts/AuthContext';
import { useIsMobile } from '../../../hooks/useMediaQuery';

// Debounce hook for search
function useDebounce<T>(value: T, delay: number): T {
  const [debouncedValue, setDebouncedValue] = useState<T>(value);
  useEffect(() => {
    const handler = setTimeout(() => setDebouncedValue(value), delay);
    return () => clearTimeout(handler);
  }, [value, delay]);
  return debouncedValue;
}

// --- Quick-chip predicates (client-side narrowing of the current folder) ---
function lastReplyTime(conv: Conversation): number {
  const a = conv.last_agent_reply_at ? new Date(conv.last_agent_reply_at).getTime() : 0;
  const b = conv.last_ai_reply_at ? new Date(conv.last_ai_reply_at).getTime() : 0;
  return Math.max(a, b);
}
function isUnreplied(conv: Conversation): boolean {
  if (!conv.last_customer_message_at) return false;
  return new Date(conv.last_customer_message_at).getTime() > lastReplyTime(conv);
}
function isExpiring(conv: Conversation): boolean {
  if (!isUnreplied(conv)) return false;
  const remaining =
    new Date(conv.last_customer_message_at as string).getTime() + 24 * 60 * 60 * 1000 - Date.now();
  return remaining <= 2 * 60 * 60 * 1000; // within 2h of close (includes closed)
}

// Stable empty list: keeps `counts.adSlugs` referentially stable between
// renders while the counts endpoint has no ad breakdown yet.
const EMPTY_AD_SLUGS: AdSlugCount[] = [];

// Mobile view types for navigation between panels
export type MobileView = 'list' | 'chat';

// Context State Interface
interface InboxContextState {
  // Auth
  agent: Agent | null;
  isAdmin: boolean;

  // Filter State
  searchQuery: string;
  folder: InboxFolder;
  activeChips: Set<QuickChip>;
  selectedTag: string | null;
  selectedBrand: string | null;
  selectedChannel: string | null;
  selectedSource: SourceFilter | null; // acquisition scope — SERVER-SIDE filter
  selectedAdSlug: string | null; // one creative inside the ads scope — SERVER-SIDE
  lockedBrand: Brand | null; // non-null when the view is a per-brand inbox route
  expandedSections: ExpandedSections;

  // Selection State
  selectedConversationId: string | null;
  selectedConversation: Conversation | null;

  // Data
  conversations: Conversation[];
  allConversations: Conversation[];
  filteredConversations: Conversation[];
  agents: Agent[];
  isListLoading: boolean;
  listError: Error | null;
  retryList: () => void;
  isChatLoading: boolean;
  chatError: Error | null;
  retryChat: () => void;

  // Infinite Scroll
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => void;
  totalConversations: number;

  // Counts
  counts: {
    all: number;
    my: number;
    unassigned: number;
    resolved: number;
    unreplied: number;
    expiring: number;
    tagCounts: Record<string, number>;
    /** Conversations attributable to an ad (first_ad_at IS NOT NULL). */
    ads: number;
    /** ...of which nobody has picked up yet. */
    adsUnassigned: number;
    /** Per-creative breakdown that drives the sidebar's creative list. */
    adSlugs: AdSlugCount[];
  };

  // Mobile State
  isMobile: boolean;
  mobileView: MobileView;
  showCustomerSheet: boolean;
  showFilterSheet: boolean;

  // Actions
  setSearchQuery: (query: string) => void;
  setFolder: (folder: InboxFolder) => void;
  toggleChip: (chip: QuickChip) => void;
  setChips: (chips: QuickChip[]) => void;
  setSelectedTag: (tag: string | null) => void;
  setSelectedBrand: (brandId: string | null) => void;
  setSelectedChannel: (channel: string | null) => void;
  setSelectedSource: (source: SourceFilter | null) => void;
  setSelectedAdSlug: (slug: string | null) => void;
  setSelectedConversationId: (id: string | null) => void;
  toggleSection: (section: keyof ExpandedSections) => void;
  clearFilters: () => void;

  // Mobile Actions
  setMobileView: (view: MobileView) => void;
  navigateToChat: (conversationId: string) => void;
  navigateBackToList: () => void;
  setShowCustomerSheet: (show: boolean) => void;
  setShowFilterSheet: (show: boolean) => void;

  // Mobile back-stack (history-integrated overlay dismissal) — see useBackDismiss
  pushBack: (close: () => void) => number;
  popBack: (id: number) => void;
  /** Conversation-list scrollTop, preserved across chat<->list on mobile. */
  listScrollTopRef: { current: number };
}

const InboxContext = createContext<InboxContextState | undefined>(undefined);

interface InboxProviderProps {
  children: ReactNode;
  /** When set (from the /inbox/:brandSlug route), the whole view is locked to this brand. */
  lockedBrandSlug?: string;
}

export function InboxProvider({ children, lockedBrandSlug }: InboxProviderProps) {
  const { agent, isAdmin } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  // Responsive detection
  const isMobile = useIsMobile();

  // Filter State
  const [searchQuery, setSearchQuery] = useState('');
  const [folder, setFolderState] = useState<InboxFolder>('all');
  const [activeChips, setActiveChips] = useState<Set<QuickChip>>(() => new Set());
  const [selectedTag, setSelectedTag] = useState<string | null>(null);
  const [selectedBrand, setSelectedBrand] = useState<string | null>(null);
  const [selectedChannel, setSelectedChannel] = useState<string | null>('whatsapp');
  // Acquisition scope. Unlike the tag + quick chips (which narrow the already
  // fetched page, below), these are sent to the server: `first_ad_at IS NOT NULL`
  // cannot be evaluated client-side, and narrowing a page would show a wrong,
  // page-dependent subset the moment the list paginates.
  const [selectedSource, setSelectedSourceState] = useState<SourceFilter | null>(null);
  const [selectedAdSlug, setSelectedAdSlugState] = useState<string | null>(null);
  const [expandedSections, setExpandedSections] = useState<ExpandedSections>({
    tags: false,
  });

  // Selection State
  const [selectedConversationId, setSelectedConversationId] = useState<string | null>(null);

  // Mobile View State
  const [mobileView, setMobileView] = useState<MobileView>('list');
  const [showCustomerSheet, setShowCustomerSheet] = useState(false);
  const [showFilterSheet, setShowFilterSheet] = useState(false);

  // Mobile back-stack: one browser-history entry per open overlay/view so the
  // OS back button / iOS edge-swipe dismisses overlays instead of leaving the
  // inbox. A single popstate listener (below) keeps it in sync.
  const backStackRef = useRef<Array<{ id: number; close: () => void; path: string }>>([]);
  const backIdRef = useRef(0);
  // Conversation-list scroll position, preserved across chat<->list on mobile.
  const listScrollTopRef = useRef(0);

  // Reset mobile view when switching between mobile/desktop
  useEffect(() => {
    if (!isMobile) {
      setMobileView('list');
      setShowCustomerSheet(false);
      setShowFilterSheet(false);
      backStackRef.current = [];
    }
  }, [isMobile]);

  // Debounce search query for server-side search (300ms delay)
  const debouncedSearchQuery = useDebounce(searchQuery, 300);

  // Map the active folder to server query params (assignment + status).
  // NOTE: the list endpoint filters resolved conversations by the enum value
  // "closed" (it silently ignores "resolved"); the resolve *write* still uses
  // "resolved". Keep this asymmetry.
  const folderParams = useMemo<{ assignedTo?: 'me' | 'unassigned'; status?: string }>(() => {
    switch (folder) {
      case 'unassigned':
        return { assignedTo: 'unassigned', status: undefined };
      case 'mine':
        return { assignedTo: 'me', status: undefined };
      case 'resolved':
        return { assignedTo: undefined, status: 'closed' };
      case 'all':
      default:
        return { assignedTo: undefined, status: undefined };
    }
  }, [folder]);

  // Resolve the route-locked brand (from /inbox/:brandSlug) to a Brand object.
  const { data: brandsData } = useBrands();
  const lockedBrand = useMemo<Brand | null>(() => {
    if (!lockedBrandSlug) return null;
    return brandsData?.brands.find((b) => b.slug === lockedBrandSlug) ?? null;
  }, [lockedBrandSlug, brandsData]);

  // The effective brand scope: a route-locked brand overrides the sidebar filter.
  const effectiveBrandId = lockedBrand?.id ?? (selectedBrand || undefined);

  // Channel filter (whatsapp / instagram), composes with the brand scope.
  const effectiveChannel = selectedChannel || undefined;

  // Acquisition scope, composes with brand + channel. A creative only narrows
  // anything inside "From ads", so it is dropped with the source.
  const effectiveSource = selectedSource || undefined;
  const effectiveAdSlug = selectedSource === 'ads' ? (selectedAdSlug || undefined) : undefined;

  // PERFORMANCE: Fetch counts from server (single query), scoped to brand + channel.
  // The acquisition scope rides along so the folder badges can follow the active
  // filter; today the endpoint ignores it and keeps every count brand+channel
  // scoped, which is what the source picker needs (`ads` / `ad_slugs` are its own
  // numbers — narrowing them by the active source would empty the picker).
  const { data: serverCounts } = useConversationCounts(
    effectiveBrandId, effectiveChannel, effectiveSource, effectiveAdSlug
  );
  const { data: resolvedCount } = useResolvedCount(
    effectiveBrandId, effectiveChannel, effectiveSource, effectiveAdSlug
  );

  // Use infinite scroll for conversations with server-side search
  const {
    data: infiniteData,
    isLoading: conversationsLoading,
    error: conversationsError,
    refetch: retryList,
    hasNextPage: hasNextPageRaw,
    isFetchingNextPage,
    fetchNextPage: fetchNextPageRaw,
  } = useInfiniteConversations(
    debouncedSearchQuery || undefined,
    folderParams.assignedTo,
    folderParams.status, // status applied server-side ("closed" for the Resolved folder)
    100, // page size: loads 100 conversations per page
    effectiveBrandId, // brand scope applied server-side (correct with pagination)
    effectiveChannel, // channel scope (whatsapp/instagram) applied server-side
    effectiveSource, // ads / organic applied server-side (?source=)
    effectiveAdSlug // one creative applied server-side (?ad_slug=)
  );

  const { data: agentsData } = useAgents();

  // Flatten infinite scroll pages into single array
  const allConversations = useMemo(() => {
    if (!infiniteData?.pages) return [] as Conversation[];
    return infiniteData.pages.flatMap((page) => page.items) as Conversation[];
  }, [infiniteData]);

  // Total from first page
  const totalConversations = infiniteData?.pages?.[0]?.total ?? 0;

  // Alias for compatibility
  const conversations = allConversations;

  // Use server-side counts for sidebar badges
  const counts = useMemo(() => {
    // Calculate tag counts from loaded conversations (partial count)
    const tagCounts: Record<string, number> = {};
    TAG_DEFINITIONS.forEach((tag) => {
      tagCounts[tag.id] = allConversations.filter((c) =>
        (c.tags || []).includes(tag.id)
      ).length;
    });

    return {
      all: serverCounts?.all ?? totalConversations,
      my: serverCounts?.my ?? 0,
      unassigned: serverCounts?.unassigned ?? 0,
      resolved: resolvedCount ?? 0,
      unreplied: serverCounts?.window_active ?? 0,
      expiring: serverCounts?.window_expiring ?? 0,
      tagCounts,
      ads: serverCounts?.ads ?? 0,
      adsUnassigned: serverCounts?.ads_unassigned ?? 0,
      adSlugs: serverCounts?.ad_slugs ?? EMPTY_AD_SLUGS,
    };
  }, [serverCounts, resolvedCount, totalConversations, allConversations]);

  // Client-side narrowing: tag + quick chips (server already applied folder/search).
  const filteredConversations = useMemo(() => {
    return allConversations.filter((conv) => {
      if (selectedTag && !(conv.tags || []).includes(selectedTag)) return false;
      if (activeChips.has('unreplied') && !isUnreplied(conv)) return false;
      if (activeChips.has('expiring') && !isExpiring(conv)) return false;
      return true;
    });
  }, [allConversations, selectedTag, activeChips]);

  // Load the exact conversation independently of the currently loaded list page.
  // Only the open chat refreshes in the background; no polling of the full inbox.
  const { data: selectedDetail, error: selectedError, isLoading: selectedLoading, refetch: retryChat } = useQuery({
    queryKey: ['conversation', selectedConversationId],
    queryFn: () => getConversation(selectedConversationId!),
    enabled: !!selectedConversationId,
    staleTime: 15000,
    refetchInterval: 60000,
  });
  const selectedConversation = useMemo(() => {
    const candidate = selectedDetail || allConversations.find((c) => c.id === selectedConversationId);
    if (!candidate || candidate.id !== selectedConversationId) return null;
    // A deep link cannot bypass the explicit brand scope in the inbox route.
    if (lockedBrandSlug && candidate.brand?.slug !== lockedBrandSlug) return null;
    return candidate as Conversation;
  }, [selectedDetail, allConversations, selectedConversationId, lockedBrandSlug]);

  // Loading a chat must never collapse the list's scrollable content. Each
  // independently fetched resource owns its loading and error presentation.
  const isListLoading = conversationsLoading;
  const listError = conversationsError as Error | null;
  const isChatLoading = !!selectedConversationId && selectedLoading;
  const chatError = selectedError as Error | null;

  // Infinite scroll helpers
  const hasNextPage = hasNextPageRaw ?? false;
  const fetchNextPage = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) {
      fetchNextPageRaw();
    }
  }, [hasNextPage, isFetchingNextPage, fetchNextPageRaw]);

  // Agents list
  const agents = useMemo(
    () => (agentsData?.agents || []) as Agent[],
    [agentsData]
  );

  // Actions
  const handleSetSearchQuery = useCallback((query: string) => {
    setSearchQuery(query);
  }, []);

  // Switching folder is a context switch — drop the open conversation so the chat
  // shows the new folder's first item (handled by the default-select effect).
  const setFolder = useCallback((next: InboxFolder) => {
    setFolderState(next);
    setSelectedConversationId(null);
  }, []);

  const toggleChip = useCallback((chip: QuickChip) => {
    setActiveChips((prev) => {
      const next = new Set(prev);
      if (next.has(chip)) next.delete(chip);
      else next.add(chip);
      return next;
    });
  }, []);

  const setChips = useCallback((chips: QuickChip[]) => {
    setActiveChips(new Set(chips));
  }, []);

  // Tags compose with the current folder; they no longer reset it.
  const handleSetSelectedTag = useCallback((tag: string | null) => {
    setSelectedTag(tag);
  }, []);

  const handleSetSelectedBrand = useCallback((brandId: string | null) => {
    setSelectedBrand(brandId);
    // Brand narrows whichever other filters are active; clear the open conversation
    // so the chat doesn't show a thread from a now-hidden brand.
    setSelectedConversationId(null);
  }, []);

  const handleSetSelectedChannel = useCallback((channel: string | null) => {
    setSelectedChannel(channel);
    setSelectedConversationId(null);
  }, []);

  const handleSetSelectedSource = useCallback((source: SourceFilter | null) => {
    setSelectedSourceState(source);
    // A creative only exists inside the ads scope.
    if (source !== 'ads') setSelectedAdSlugState(null);
    // Same convention as brand/channel: drop the open thread so the chat panel
    // never shows a conversation the new scope hides.
    setSelectedConversationId(null);
  }, []);

  const handleSetSelectedAdSlug = useCallback((slug: string | null) => {
    setSelectedAdSlugState(slug);
    // Picking a creative implies the ads scope (keeps the sent params coherent
    // for any caller, not just the sidebar).
    if (slug) setSelectedSourceState((prev) => (prev === 'ads' ? prev : 'ads'));
    setSelectedConversationId(null);
  }, []);

  const handleSetSelectedConversationId = useCallback((id: string | null) => {
    setSelectedConversationId(id);
  }, []);

  const toggleSection = useCallback((section: keyof ExpandedSections) => {
    setExpandedSections((prev) => ({
      ...prev,
      [section]: !prev[section],
    }));
  }, []);

  const clearFilters = useCallback(() => {
    setSearchQuery('');
    setFolderState('all');
    setActiveChips(new Set());
    setSelectedTag(null);
    setSelectedBrand(null);
    setSelectedChannel(null);
    setSelectedSourceState(null);
    setSelectedAdSlugState(null);
    if (searchParams.has('search') || searchParams.has('conversation')) {
      setSearchParams({});
    }
  }, [searchParams, setSearchParams]);

  // Mobile Navigation Actions
  const navigateToChat = useCallback((conversationId: string) => {
    setSelectedConversationId(conversationId);
    if (isMobile) {
      setMobileView('chat');
    }
  }, [isMobile]);

  const navigateBackToList = useCallback(() => {
    setMobileView('list');
    // Optionally clear selection on mobile when going back
    // setSelectedConversationId(null);
  }, []);

  // --- Mobile back-stack primitives ---
  // Push one history entry tied to an overlay's close(); returns its id. We record
  // the path so popBack can tell a same-page UI close apart from a route change.
  const pushBack = useCallback((close: () => void): number => {
    const id = ++backIdRef.current;
    backStackRef.current.push({ id, close, path: window.location.pathname });
    window.history.pushState({ inboxBack: id }, '');
    return id;
  }, []);

  // Called when an overlay closes via the UI (or its component unmounts). If it's
  // on top AND we're still on the same route, history.back() consumes our entry
  // (routing through the popstate handler, which runs close() — idempotent). If the
  // route already changed (navigated away while an overlay was open), we must NOT
  // call back() — that would undo the navigation — so we just drop the entry.
  const popBack = useCallback((id: number) => {
    const stack = backStackRef.current;
    const top = stack[stack.length - 1];
    if (top && top.id === id && top.path === window.location.pathname) {
      window.history.back();
    } else {
      const idx = stack.findIndex((e) => e.id === id);
      if (idx !== -1) stack.splice(idx, 1);
    }
  }, []);

  // Single popstate listener (mobile only): OS/browser back dismisses the
  // top-most overlay before the route is allowed to change.
  useEffect(() => {
    if (!isMobile) return;
    const onPop = () => {
      const entry = backStackRef.current.pop();
      if (entry) entry.close();
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [isMobile]);

  // The mobile chat view behaves like an overlay over the list: entering it
  // registers a back entry so the first OS back goes chat -> list (not exit).
  useEffect(() => {
    if (!isMobile || mobileView !== 'chat') return;
    const id = pushBack(() => setMobileView('list'));
    return () => popBack(id);
  }, [isMobile, mobileView, pushBack, popBack]);

  const value = useMemo<InboxContextState>(
    () => ({
      agent: agent as Agent | null,
      isAdmin,
      searchQuery,
      folder,
      activeChips,
      selectedTag,
      selectedBrand,
      selectedChannel,
      selectedSource,
      selectedAdSlug,
      lockedBrand,
      expandedSections,
      selectedConversationId,
      selectedConversation,
      conversations,
      allConversations,
      filteredConversations,
      agents,
      isListLoading,
      listError,
      retryList,
      isChatLoading,
      chatError,
      retryChat,
      // Infinite scroll
      hasNextPage,
      isFetchingNextPage,
      fetchNextPage,
      totalConversations,
      counts,
      // Mobile state
      isMobile,
      mobileView,
      showCustomerSheet,
      showFilterSheet,
      // Actions
      setSearchQuery: handleSetSearchQuery,
      setFolder,
      toggleChip,
      setChips,
      setSelectedTag: handleSetSelectedTag,
      setSelectedBrand: handleSetSelectedBrand,
      setSelectedChannel: handleSetSelectedChannel,
      setSelectedSource: handleSetSelectedSource,
      setSelectedAdSlug: handleSetSelectedAdSlug,
      setSelectedConversationId: handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
      // Mobile actions
      setMobileView,
      navigateToChat,
      navigateBackToList,
      setShowCustomerSheet,
      setShowFilterSheet,
      pushBack,
      popBack,
      listScrollTopRef,
    }),
    [
      agent,
      isAdmin,
      searchQuery,
      folder,
      activeChips,
      selectedTag,
      selectedBrand,
      selectedChannel,
      selectedSource,
      selectedAdSlug,
      lockedBrand,
      expandedSections,
      selectedConversationId,
      selectedConversation,
      conversations,
      allConversations,
      filteredConversations,
      agents,
      isListLoading,
      listError,
      retryList,
      isChatLoading,
      chatError,
      retryChat,
      hasNextPage,
      isFetchingNextPage,
      fetchNextPage,
      totalConversations,
      counts,
      isMobile,
      mobileView,
      showCustomerSheet,
      showFilterSheet,
      handleSetSearchQuery,
      setFolder,
      toggleChip,
      setChips,
      handleSetSelectedTag,
      handleSetSelectedBrand,
      handleSetSelectedChannel,
      handleSetSelectedSource,
      handleSetSelectedAdSlug,
      handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
      navigateToChat,
      navigateBackToList,
      pushBack,
      popBack,
    ]
  );

  return (
    <InboxContext.Provider value={value}>
      {children}
    </InboxContext.Provider>
  );
}

export function useInbox() {
  const context = useContext(InboxContext);
  if (context === undefined) {
    throw new Error('useInbox must be used within an InboxProvider');
  }
  return context;
}

/**
 * Mobile-only: while `active` is true, registers one browser-history entry so the
 * OS back button / iOS edge-swipe dismisses this overlay (running `onClose`)
 * instead of leaving the inbox. No-op on desktop. UI-initiated closes are handled
 * automatically — the entry is consumed when `active` flips false or the component
 * unmounts. Must be used within an InboxProvider.
 */
export function useBackDismiss(active: boolean, onClose: () => void) {
  const { isMobile, pushBack, popBack } = useInbox();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!isMobile || !active) return;
    const id = pushBack(() => closeRef.current());
    return () => popBack(id);
  }, [isMobile, active, pushBack, popBack]);
}

export default InboxContext;
