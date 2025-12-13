/**
 * CarbonCraft Inbox Context
 *
 * Provides shared state management for all Inbox components.
 * Centralizes filters, selections, and actions.
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useMemo,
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
  useAllConversations,
  useAllMyConversations,
  useAllUnassignedConversations,
  useAgents,
} from '../../../hooks/useApi';
import { useAuth } from '../../../contexts/AuthContext';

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

  // Actions
  setSearchQuery: (query: string) => void;
  setSelectedFilter: (filter: StatusFilter) => void;
  setAssignmentFilter: (filter: AssignmentFilter) => void;
  setSelectedTag: (tag: string | null) => void;
  setSelectedConversationId: (id: string | null) => void;
  toggleSection: (section: keyof ExpandedSections) => void;
  clearFilters: () => void;
}

const InboxContext = createContext<InboxContextState | undefined>(undefined);

interface InboxProviderProps {
  children: ReactNode;
}

export function InboxProvider({ children }: InboxProviderProps) {
  const { agent, isAdmin } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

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

  // Fetch ALL conversations (properly paginated to get all items)
  const { data: allConvsData, isLoading: allLoading, error: allError } = useAllConversations();
  const { data: myConvsData, isLoading: myLoading } = useAllMyConversations();
  const { data: unassignedData, isLoading: unassignedLoading } = useAllUnassignedConversations();
  const { data: agentsData } = useAgents();

  // All conversations (always fetched for counts)
  const allConversations = useMemo(
    () => (allConvsData?.items || []) as Conversation[],
    [allConvsData]
  );

  // Get conversations based on assignment filter
  const conversations = useMemo(() => {
    if (assignmentFilter === 'my') return (myConvsData?.items || []) as Conversation[];
    if (assignmentFilter === 'unassigned') return (unassignedData?.items || []) as Conversation[];
    return allConversations;
  }, [assignmentFilter, myConvsData, unassignedData, allConversations]);

  // Calculate counts
  const counts = useMemo(() => {
    const tagCounts: Record<string, number> = {};
    TAG_DEFINITIONS.forEach((tag) => {
      tagCounts[tag.id] = allConversations.filter((c) =>
        (c.tags || []).includes(tag.id)
      ).length;
    });

    return {
      all: allConvsData?.total || 0,
      my: myConvsData?.total || 0,
      unassigned: unassignedData?.total || 0,
      active: allConversations.filter((c) => c.status === 'active').length,
      waiting: allConversations.filter((c) => c.status === 'waiting' || c.needs_attention).length,
      aiHandling: allConversations.filter((c) => c.ai_enabled).length,
      unread: allConversations.filter((c) => c.status === 'unread' || (c.unread || 0) > 0).length,
      tagCounts,
    };
  }, [allConversations, allConvsData, myConvsData, unassignedData]);

  // Filter conversations
  const filteredConversations = useMemo(() => {
    return conversations.filter((conv) => {
      // Apply search filter first
      if (searchQuery.trim()) {
        const query = searchQuery.toLowerCase();
        const customerName = (conv.customer?.name || '').toLowerCase();
        const customerPhone = (conv.customer?.phone || '').toLowerCase();
        const lastMessage = (conv.last_message || '').toLowerCase();
        if (
          !customerName.includes(query) &&
          !customerPhone.includes(query) &&
          !lastMessage.includes(query)
        ) {
          return false;
        }
      }

      // Filter by selected tag
      if (selectedTag) {
        return (conv.tags || []).includes(selectedTag);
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
  }, [conversations, searchQuery, selectedTag, selectedFilter]);

  // Selected conversation object
  const selectedConversation = useMemo(
    () => conversations.find((c) => c.id === selectedConversationId) || null,
    [conversations, selectedConversationId]
  );

  // Loading state
  const isLoading = useMemo(() => {
    if (assignmentFilter === 'my') return myLoading;
    if (assignmentFilter === 'unassigned') return unassignedLoading;
    return allLoading;
  }, [assignmentFilter, myLoading, unassignedLoading, allLoading]);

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
      error: allError as Error | null,
      counts,
      setSearchQuery: handleSetSearchQuery,
      setSelectedFilter: handleSetSelectedFilter,
      setAssignmentFilter: handleSetAssignmentFilter,
      setSelectedTag: handleSetSelectedTag,
      setSelectedConversationId: handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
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
      allError,
      counts,
      handleSetSearchQuery,
      handleSetSelectedFilter,
      handleSetAssignmentFilter,
      handleSetSelectedTag,
      handleSetSelectedConversationId,
      toggleSection,
      clearFilters,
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
