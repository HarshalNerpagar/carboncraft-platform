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
import type {
  StatusFilter,
  AssignmentFilter,
  ExpandedSections,
  Conversation,
  Agent,
} from '../types';
import { TAG_DEFINITIONS } from '../types';
import {
  useInfiniteConversations,
  useAgents,
  useConversationCounts,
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

// Mobile view types for navigation between panels
export type MobileView = 'list' | 'chat';

// Context State Interface
interface InboxContextState {
  // Auth
  agent: Agent | null;
  isAdmin: boolean;

  // Filter State
  searchQuery: string;
  selectedFilter: StatusFilter;
  assignmentFilter: AssignmentFilter;
  selectedTag: string | null;
  expandedSections: ExpandedSections;

  // Selection State
  selectedConversationId: string | null;
  selectedConversation: Conversation | null;

  // Data
  conversations: Conversation[];
  allConversations: Conversation[];
  filteredConversations: Conversation[];
  agents: Agent[];
  isLoading: boolean;
  error: Error | null;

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
    active: number;
    waiting: number;
    aiHandling: number;
    unread: number;
    tagCounts: Record<string, number>;
  };

  // Mobile State
  isMobile: boolean;
  mobileView: MobileView;
  showCustomerSheet: boolean;
  showFilterSheet: boolean;

  // Actions
  setSearchQuery: (query: string) => void;
  setSelectedFilter: (filter: StatusFilter) => void;
  setAssignmentFilter: (filter: AssignmentFilter) => void;
  setSelectedTag: (tag: string | null) => void;
  setSelectedConversationId: (id: string | null) => void;
  toggleSection: (section: keyof ExpandedSections) => void;
  clearFilters: () => void;

  // Mobile Actions
  setMobileView: (view: MobileView) => void;
  navigateToChat: (conversationId: string) => void;
  navigateBackToList: () => void;
  setShowCustomerSheet: (show: boolean) => void;
  setShowFilterSheet: (show: boolean) => void;
}

const InboxContext = createContext<InboxContextState | undefined>(undefined);

interface InboxProviderProps {
  children: ReactNode;
}

export function InboxProvider({ children }: InboxProviderProps) {
  const { agent, isAdmin } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  // Responsive detection
  const isMobile = useIsMobile();

  // Filter State
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedFilter, setSelectedFilter] = useState<StatusFilter>('all');
  const [assignmentFilter, setAssignmentFilter] = useState<AssignmentFilter>('all');
  const [selectedTag, setSelectedTag] = useState<string | null>(null);
  const [expandedSections, setExpandedSections] = useState<ExpandedSections>({
    inbox: true,
    assignment: true,
    tags: false,
    team: false,
  });

  // Selection State
  const [selectedConversationId, setSelectedConversationId] = useState<string | null>(null);

  // Mobile View State
  const [mobileView, setMobileView] = useState<MobileView>('list');
  const [showCustomerSheet, setShowCustomerSheet] = useState(false);
  const [showFilterSheet, setShowFilterSheet] = useState(false);

  // Reset mobile view when switching between mobile/desktop
  useEffect(() => {
    if (!isMobile) {
      setMobileView('list');
      setShowCustomerSheet(false);
      setShowFilterSheet(false);
    }
  }, [isMobile]);

  // Debounce search query for server-side search (300ms delay)
  const debouncedSearchQuery = useDebounce(searchQuery, 300);

  // Map assignment filter to API parameter
  const assignedToParam = useMemo(() => {
    if (assignmentFilter === 'my') return 'me';
    if (assignmentFilter === 'unassigned') return 'unassigned';
    return undefined;
  }, [assignmentFilter]);

  // PERFORMANCE: Fetch counts from server (single query)
  const { data: serverCounts } = useConversationCounts();

  // Use infinite scroll for conversations with server-side search
  const {
    data: infiniteData,
    isLoading: conversationsLoading,
    error: conversationsError,
    hasNextPage: hasNextPageRaw,
    isFetchingNextPage,
    fetchNextPage: fetchNextPageRaw,
  } = useInfiniteConversations(
    debouncedSearchQuery || undefined,
    assignedToParam,
    undefined, // status filter handled client-side for now
    50 // page size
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
      active: serverCounts?.active ?? 0,
      waiting: serverCounts?.waiting ?? 0,
      aiHandling: serverCounts?.ai_handling ?? 0,
      unread: serverCounts?.unread ?? 0,
      tagCounts,
    };
  }, [serverCounts, totalConversations, allConversations]);

  // Client-side filter for status and tags (server-side search already applied)
  const filteredConversations = useMemo(() => {
    return allConversations.filter((conv) => {
      // Filter by selected tag
      if (selectedTag) {
        if (!(conv.tags || []).includes(selectedTag)) return false;
      }

      // Filter by status
      if (selectedFilter === 'unread') {
        return conv.status === 'unread' || (conv.unread || 0) > 0;
      }
      if (selectedFilter === 'waiting') {
        return conv.status === 'waiting' || conv.needs_attention;
      }
      if (selectedFilter === 'ai_handling') {
        return conv.ai_enabled;
      }
      if (selectedFilter !== 'all') {
        return conv.status === selectedFilter;
      }

      return true;
    });
  }, [allConversations, selectedTag, selectedFilter]);

  // Selected conversation object
  const selectedConversation = useMemo(
    () => conversations.find((c) => c.id === selectedConversationId) || null,
    [conversations, selectedConversationId]
  );

  // Loading and error state
  const isLoading = conversationsLoading;
  const error = conversationsError as Error | null;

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

  const handleSetSelectedFilter = useCallback((filter: StatusFilter) => {
    setSelectedFilter(filter);
    setSelectedTag(null);
  }, []);

  const handleSetAssignmentFilter = useCallback((filter: AssignmentFilter) => {
    setAssignmentFilter(filter);
    setSelectedFilter('all');
    setSelectedTag(null);
    setSelectedConversationId(null);
  }, []);

  const handleSetSelectedTag = useCallback((tag: string | null) => {
    setSelectedTag(tag);
    setSelectedFilter('all');
    setAssignmentFilter('all');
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
    setSelectedFilter('all');
    setAssignmentFilter('all');
    setSelectedTag(null);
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

  const value = useMemo<InboxContextState>(
    () => ({
      agent: agent as Agent | null,
      isAdmin,
      searchQuery,
      selectedFilter,
      assignmentFilter,
      selectedTag,
      expandedSections,
      selectedConversationId,
      selectedConversation,
      conversations,
      allConversations,
      filteredConversations,
      agents,
      isLoading,
      error,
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
      setSelectedFilter: handleSetSelectedFilter,
      setAssignmentFilter: handleSetAssignmentFilter,
      setSelectedTag: handleSetSelectedTag,
      setSelectedConversationId: handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
      // Mobile actions
      setMobileView,
      navigateToChat,
      navigateBackToList,
      setShowCustomerSheet,
      setShowFilterSheet,
    }),
    [
      agent,
      isAdmin,
      searchQuery,
      selectedFilter,
      assignmentFilter,
      selectedTag,
      expandedSections,
      selectedConversationId,
      selectedConversation,
      conversations,
      allConversations,
      filteredConversations,
      agents,
      isLoading,
      error,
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
      handleSetSelectedFilter,
      handleSetAssignmentFilter,
      handleSetSelectedTag,
      handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
      navigateToChat,
      navigateBackToList,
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

export default InboxContext;
