import { useState, useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Search,
  MoreVertical,
  Send,
  Bot,
  Phone,
  Sparkles,
  Users,
  User,
  Inbox as InboxIcon,
  Flame,
  DollarSign,
  Package,
  CheckCircle,
  MessageSquare,
  Instagram,
  ChevronDown,
  ChevronRight,
  Paperclip,
  Smile,
  Star,
  Loader2,
  AlertCircle,
  UserPlus,
  UserMinus,
  ArrowRightLeft,
  Tag,
  X,
  Plus,
} from 'lucide-react';
import clsx from 'clsx';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import Badge from '../components/ui/Badge';

// Common emojis for quick access
const QUICK_EMOJIS = [
  // Smileys
  '😊', '😃', '😄', '😁', '😆', '😅', '🤣', '😂',
  '🙂', '😉', '😍', '🥰', '😘', '😗', '😙', '😚',
  // Gestures
  '👍', '👎', '👌', '✌️', '🤞', '🤟', '🤘', '👏',
  '🙌', '👐', '🤲', '🤝', '🙏', '💪', '✨', '💯',
  // Hearts
  '❤️', '🧡', '💛', '💚', '💙', '💜', '🖤', '🤍',
  // Objects
  '🎉', '🎊', '🎁', '📦', '💰', '💵', '📱', '💳',
];
import {
  useConversations,
  useConversationMessages,
  useSendMessage,
  useUploadFile,
  useMyConversations,
  useUnassignedConversations,
  useAssignConversation,
  useUnassignConversation,
  useTransferConversation,
  useAgents,
  useToggleConversationAI,
  useAISuggestions,
  useUpdateConversation,
  useUpdateCustomer,
  useTagOptions,
  useUpdateConversationTags,
} from '../hooks/useApi';
import { useAuth } from '../contexts/AuthContext';
import TransferModal from '../components/TransferModal';
import CreateOrderModal from '../components/orders/CreateOrderModal';

// Tag definitions with emoji icons for the sidebar filter
const tagDefinitions: { id: string; label: string; emoji: string; color: string }[] = [
  { id: 'hot_lead', label: 'Hot Lead', emoji: '🔥', color: 'orange' },
  { id: 'cold_lead', label: 'Cold Lead', emoji: '❄️', color: 'blue' },
  { id: 'converted', label: 'Converted', emoji: '✅', color: 'green' },
  { id: 'lost', label: 'Lost', emoji: '❌', color: 'red' },
  { id: 'follow_up', label: 'Follow Up', emoji: '📞', color: 'purple' },
  { id: 'objection_price', label: 'Price Objection', emoji: '💰', color: 'yellow' },
  { id: 'objection_trust', label: 'Trust Objection', emoji: '🤔', color: 'gray' },
  { id: 'objection_nfc', label: 'NFC Objection', emoji: '📱', color: 'cyan' },
  { id: 'needs_escalation', label: 'Needs Escalation', emoji: '🚨', color: 'red' },
  { id: 'bulk_order', label: 'Bulk Order', emoji: '📦', color: 'indigo' },
  { id: 'custom_design', label: 'Custom Design', emoji: '🎨', color: 'pink' },
  { id: 'returning_customer', label: 'Returning', emoji: '🔄', color: 'teal' },
  { id: 'vip', label: 'VIP', emoji: '⭐', color: 'gold' },
];

const teamMembers = [
  { id: '1', name: 'Rohit', avatar: 'R', count: 5 },
  { id: '2', name: 'Anita', avatar: 'A', count: 3 },
  { id: '3', name: 'Karan', avatar: 'K', count: 7 },
];

export default function Inbox() {
  const { agent, isAdmin } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [selectedConversationId, setSelectedConversationId] = useState<string | null>(null);
  const [messageInput, setMessageInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedFilter, setSelectedFilter] = useState('all');
  const [assignmentFilter, setAssignmentFilter] = useState<'all' | 'my' | 'unassigned'>('all');
  const [selectedTag, setSelectedTag] = useState<string | null>(null);
  const [expandedSections, setExpandedSections] = useState({
    inbox: true,
    assignment: true,
    tags: false,  // Closed by default
    team: false,
  });
  const [showTransferModal, setShowTransferModal] = useState(false);
  const [showCreateOrderModal, setShowCreateOrderModal] = useState(false);
  const [aiSuggestions, setAISuggestions] = useState<string[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);

  // Fetch conversations based on assignment filter
  const { data: allConvsData, isLoading: allLoading, error: allError } = useConversations(1);
  const { data: myConvsData, isLoading: myLoading } = useMyConversations(1);
  const { data: unassignedData, isLoading: unassignedLoading } = useUnassignedConversations(1);
  const { data: agentsData } = useAgents();

  // Assignment mutations
  const assignMutation = useAssignConversation();
  const unassignMutation = useUnassignConversation();
  const transferMutation = useTransferConversation();
  const toggleAIMutation = useToggleConversationAI();
  const aiSuggestionsMutation = useAISuggestions();
  const updateConversationMutation = useUpdateConversation();
  const updateCustomerMutation = useUpdateCustomer();
  const { data: tagOptionsData } = useTagOptions();
  const updateTagsMutation = useUpdateConversationTags();

  // All conversations (always fetched for counts)
  const allConversations = allConvsData?.items || [];

  // Calculate tag counts from all conversations
  const getTagCounts = () => {
    const counts: Record<string, number> = {};
    tagDefinitions.forEach(tag => {
      counts[tag.id] = allConversations.filter((c: any) =>
        (c.tags || []).includes(tag.id)
      ).length;
    });
    return counts;
  };
  const tagCounts = getTagCounts();

  // Get conversations to display based on assignment filter
  const getDisplayConversations = () => {
    if (assignmentFilter === 'my') return myConvsData?.items || [];
    if (assignmentFilter === 'unassigned') return unassignedData?.items || [];
    return allConversations;
  };

  const conversations = getDisplayConversations();
  const convsLoading = assignmentFilter === 'my' ? myLoading : assignmentFilter === 'unassigned' ? unassignedLoading : allLoading;
  const convsError = allError;

  // Get counts for badges - always use allConversations for inbox section counts
  const myChatsCount = myConvsData?.total || 0;
  const unassignedCount = unassignedData?.total || 0;
  const allChatsCount = allConvsData?.total || 0;

  // Counts for INBOX section - always based on all conversations
  const activeCount = allConversations.filter((c: any) => c.status === 'active').length;
  const waitingCount = allConversations.filter((c: any) => c.status === 'waiting' || c.needs_attention).length;
  // AI Handling: any conversation with AI enabled (regardless of status)
  const aiHandlingCount = allConversations.filter((c: any) => c.ai_enabled).length;
  const unreadCount = allConversations.filter((c: any) => c.status === 'unread' || (c.unread || 0) > 0).length;

  // Get agents list for assignment
  const agents = agentsData?.agents || [];

  // Helper function to clear search when user clicks on filters
  const clearSearch = () => {
    setSearchQuery('');
    // Clear URL params
    if (searchParams.has('search') || searchParams.has('conversation')) {
      setSearchParams({});
    }
  };

  // Read URL search params on mount and apply them
  useEffect(() => {
    const searchParam = searchParams.get('search');
    const conversationParam = searchParams.get('conversation');

    if (searchParam) {
      // Set the search query from URL
      setSearchQuery(searchParam);
      // Reset filters to show all conversations when searching
      setSelectedFilter('all');
      setAssignmentFilter('all');
      setSelectedTag(null);
    }

    if (conversationParam) {
      // Select the specific conversation
      setSelectedConversationId(conversationParam);
    }
  }, [searchParams]);

  // Select first conversation by default (only if no URL params)
  useEffect(() => {
    if (conversations.length > 0 && !selectedConversationId && !searchParams.get('search')) {
      setSelectedConversationId(conversations[0].id);
    }
  }, [conversations, selectedConversationId, searchParams]);

  const selectedConversation = conversations.find((c: any) => c.id === selectedConversationId);

  // Fetch messages for selected conversation with polling
  const { data: messagesData, isLoading: msgsLoading } = useConversationMessages(
    selectedConversationId || '',
    1
  );
  const messages = messagesData?.items || [];

  // Send message mutation
  const sendMessageMutation = useSendMessage();

  // Upload file mutation
  const uploadFileMutation = useUploadFile();

  // Ref for messages container to auto-scroll
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Ref for file input
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Auto-scroll to bottom when messages change or conversation changes
  useEffect(() => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, selectedConversationId]);

  const handleSendMessage = async () => {
    if (!messageInput.trim() || !selectedConversationId) return;

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: selectedConversationId,
        content: messageInput,
      });
      setMessageInput('');
    } catch (error) {
      console.error('Failed to send message:', error);
    }
  };

  // Handle file upload
  const handleFileSelect = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || !selectedConversationId) return;

    console.log('File selected:', {
      name: file.name,
      type: file.type,
      size: file.size,
      conversationId: selectedConversationId,
    });

    // Validate file size (16MB max)
    if (file.size > 16 * 1024 * 1024) {
      alert('File too large. Maximum size is 16MB.');
      return;
    }

    try {
      console.log('Starting upload...');
      const result = await uploadFileMutation.mutateAsync({
        conversationId: selectedConversationId,
        file,
      });
      console.log('Upload successful:', result);
    } catch (error: any) {
      console.error('Failed to upload file:', error);
      console.error('Error response:', error.response?.data);
      console.error('Error status:', error.response?.status);
      alert('Failed to upload file. Please try again.');
    }

    // Reset input
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const toggleSection = (section: 'inbox' | 'assignment' | 'tags' | 'team') => {
    setExpandedSections((prev) => ({ ...prev, [section]: !prev[section] }));
  };

  // Handle assign to me
  const handleAssignToMe = async (conversationId: string) => {
    if (!agent?.id) return;
    try {
      await assignMutation.mutateAsync({ conversationId, agentId: agent.id });
    } catch (error) {
      console.error('Failed to assign conversation:', error);
    }
  };

  // Handle unassign
  const handleUnassign = async (conversationId: string) => {
    try {
      await unassignMutation.mutateAsync(conversationId);
    } catch (error) {
      console.error('Failed to unassign conversation:', error);
    }
  };

  // Handle toggle AI auto-reply
  const handleToggleAI = async (conversationId: string, currentState: boolean) => {
    try {
      await toggleAIMutation.mutateAsync({ id: conversationId, aiEnabled: !currentState });
    } catch (error) {
      console.error('Failed to toggle AI:', error);
    }
  };

  // Handle transfer conversation
  const handleTransfer = async (toAgentId: string, note?: string) => {
    if (!selectedConversationId) return;
    await transferMutation.mutateAsync({
      conversationId: selectedConversationId,
      toAgentId,
      note,
    });
  };

  // Handle AI suggestions
  const handleGetAISuggestions = async () => {
    if (!selectedConversationId) return;

    try {
      const result = await aiSuggestionsMutation.mutateAsync(selectedConversationId);
      setAISuggestions(result.suggestions);
      setShowSuggestions(true);
    } catch (error) {
      console.error('Failed to get AI suggestions:', error);
    }
  };

  // Handle selecting an AI suggestion
  const handleSelectSuggestion = (suggestion: string) => {
    setMessageInput(suggestion);
    setShowSuggestions(false);
    setAISuggestions([]);
  };

  // Quick Actions handlers
  const handleSendPriceList = async () => {
    if (!selectedConversationId) return;

    const priceListMessage = `🏆 *CarbonCraft Metal Card Price List*

💳 *Standard Cards*
• Matte Black Metal Card: ₹2,999
• Glossy Finish Metal Card: ₹3,499
• Gold Metal Card: ₹4,999
• Rose Gold Metal Card: ₹5,999

🎨 *Custom Design Cards*
• Basic Custom: ₹2,999 - ₹4,999
• Premium Custom: ₹4,999 - ₹7,999
• Complex Designs: +₹200-500 extra

✅ *What's Included*
• Free PAN India Delivery (5-7 days)
• Premium Metal Build
• Laser Engraved Details
• UV Printed Design
• 1 Week Warranty

💰 *Payment: ₹1,000 advance, balance on delivery*

Kya jaanna chahte ho? 😊`;

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: selectedConversationId,
        content: priceListMessage,
      });
    } catch (error) {
      console.error('Failed to send price list:', error);
    }
  };

  const handleMarkAsHotLead = async () => {
    if (!selectedConversation?.customer?.id) return;

    try {
      await updateCustomerMutation.mutateAsync({
        id: selectedConversation.customer.id,
        updates: { lead_status: 'hot_lead' },
      });
    } catch (error) {
      console.error('Failed to mark as hot lead:', error);
    }
  };

  const handleMarkAsResolved = async () => {
    if (!selectedConversationId) return;

    try {
      await updateConversationMutation.mutateAsync({
        id: selectedConversationId,
        status: 'resolved',
      });
    } catch (error) {
      console.error('Failed to mark as resolved:', error);
    }
  };

  const handleCreateOrder = () => {
    setShowCreateOrderModal(true);
  };

  // Filter conversations
  const filteredConversations = conversations.filter((conv: any) => {
    // Apply search filter first
    if (searchQuery.trim()) {
      const query = searchQuery.toLowerCase();
      const customerName = (conv.customer?.name || '').toLowerCase();
      const customerPhone = (conv.customer?.phone || '').toLowerCase();
      const lastMessage = (conv.last_message || '').toLowerCase();
      if (!customerName.includes(query) && !customerPhone.includes(query) && !lastMessage.includes(query)) {
        return false;
      }
    }

    // Filter by selected tag
    if (selectedTag) {
      return (conv.tags || []).includes(selectedTag);
    }
    if (selectedFilter === 'unread') {
      return conv.status === 'unread' || (conv.unread || 0) > 0;
    }
    if (selectedFilter === 'waiting') {
      return conv.status === 'waiting' || conv.needs_attention;
    }
    if (selectedFilter === 'ai_handling') {
      // Show all conversations where AI is enabled
      return conv.ai_enabled;
    }
    if (selectedFilter !== 'all') {
      return conv.status === selectedFilter;
    }
    return true;
  });

  // Auto-select first matching conversation when search is applied from URL
  useEffect(() => {
    if (searchQuery && filteredConversations.length > 0 && searchParams.get('search')) {
      // Select the first filtered conversation
      setSelectedConversationId(filteredConversations[0].id);
    }
  }, [filteredConversations.length, searchQuery]);

  if (convsError) {
    return (
      <div className="h-screen flex items-center justify-center">
        <div className="text-center">
          <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <p className="text-gray-600">Failed to load conversations</p>
          <p className="text-sm text-gray-400 mt-1">Make sure the backend server is running</p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex">
      {/* Left Filter Sidebar */}
      <div className="w-56 border-r border-gray-200 bg-white flex flex-col">
        <div className="p-4 border-b border-gray-100">
          <h2 className="font-semibold text-gray-900">Inbox</h2>
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {/* Main Inbox Section */}
          <div className="mb-4">
            <button
              onClick={() => toggleSection('inbox')}
              className="flex items-center gap-2 w-full px-2 py-1 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 rounded"
            >
              {expandedSections.inbox ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
              Inbox
            </button>
            {expandedSections.inbox && (
              <div className="mt-1 space-y-0.5">
                <button
                  onClick={() => { clearSearch(); setSelectedFilter('all'); setSelectedTag(null); setAssignmentFilter('all'); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    selectedFilter === 'all' && !selectedTag && assignmentFilter === 'all' && !searchQuery
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <InboxIcon className="w-4 h-4" />
                  All Conversations
                  <span className="ml-auto text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">
                    {allChatsCount}
                  </span>
                </button>
                <button
                  onClick={() => { clearSearch(); setSelectedFilter('active'); setSelectedTag(null); setAssignmentFilter('all'); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    selectedFilter === 'active' && assignmentFilter === 'all'
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <User className="w-4 h-4" />
                  Active
                  <span className="ml-auto text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">
                    {activeCount}
                  </span>
                </button>
                <button
                  onClick={() => { clearSearch(); setSelectedFilter('ai_handling'); setSelectedTag(null); setAssignmentFilter('all'); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    selectedFilter === 'ai_handling' && assignmentFilter === 'all'
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <Bot className="w-4 h-4" />
                  AI Handling
                  <span className={clsx(
                    'ml-auto text-xs px-2 py-0.5 rounded-full',
                    aiHandlingCount > 0 ? 'bg-cyan-100 text-cyan-700 font-medium' : 'bg-gray-100 text-gray-600'
                  )}>
                    {aiHandlingCount}
                  </span>
                </button>
                <button
                  onClick={() => { clearSearch(); setSelectedFilter('waiting'); setSelectedTag(null); setAssignmentFilter('all'); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    selectedFilter === 'waiting' && assignmentFilter === 'all'
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <Users className="w-4 h-4" />
                  Waiting
                  <span className={clsx(
                    'ml-auto text-xs px-2 py-0.5 rounded-full',
                    waitingCount > 0 ? 'bg-orange-100 text-orange-700 font-medium' : 'bg-gray-100 text-gray-600'
                  )}>
                    {waitingCount}
                  </span>
                </button>
                <button
                  onClick={() => { clearSearch(); setSelectedFilter('unread'); setSelectedTag(null); setAssignmentFilter('all'); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    selectedFilter === 'unread' && assignmentFilter === 'all'
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <Star className="w-4 h-4" />
                  Unread
                  <span className={clsx(
                    'ml-auto text-xs px-2 py-0.5 rounded-full',
                    unreadCount > 0 ? 'bg-red-100 text-red-700 font-medium' : 'bg-gray-100 text-gray-600'
                  )}>
                    {unreadCount}
                  </span>
                </button>
              </div>
            )}
          </div>

          {/* Assignment Section */}
          <div className="mb-4">
            <button
              onClick={() => toggleSection('assignment')}
              className="flex items-center gap-2 w-full px-2 py-1 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 rounded"
            >
              {expandedSections.assignment ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
              Assignment
            </button>
            {expandedSections.assignment && (
              <div className="mt-1 space-y-0.5">
                <button
                  onClick={() => { clearSearch(); setAssignmentFilter('my'); setSelectedTag(null); setSelectedFilter('all'); setSelectedConversationId(null); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    assignmentFilter === 'my'
                      ? 'bg-primary-50 text-primary-700 ring-1 ring-primary-200'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <User className="w-4 h-4" />
                  My Chats
                  <span className={clsx(
                    'ml-auto text-xs px-2 py-0.5 rounded-full',
                    myChatsCount > 0 ? 'bg-primary-100 text-primary-700 font-medium' : 'bg-gray-100 text-gray-600'
                  )}>
                    {myChatsCount}
                  </span>
                </button>
                <button
                  onClick={() => { clearSearch(); setAssignmentFilter('unassigned'); setSelectedTag(null); setSelectedFilter('all'); setSelectedConversationId(null); }}
                  className={clsx(
                    'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                    assignmentFilter === 'unassigned'
                      ? 'bg-primary-50 text-primary-700 ring-1 ring-primary-200'
                      : 'text-gray-700 hover:bg-gray-50'
                  )}
                >
                  <InboxIcon className="w-4 h-4" />
                  Unassigned
                  <span className={clsx(
                    'ml-auto text-xs px-2 py-0.5 rounded-full',
                    unassignedCount > 0 ? 'bg-orange-100 text-orange-700 font-medium' : 'bg-gray-100 text-gray-600'
                  )}>
                    {unassignedCount}
                  </span>
                </button>
              </div>
            )}
          </div>

          {/* AI Agents Section */}
          <div className="mb-4">
            <div className="flex items-center gap-2 px-2 py-1 text-xs font-medium text-gray-500 uppercase tracking-wider">
              <Bot className="w-3 h-3" />
              AI Agents
            </div>
            <div className="mt-1 space-y-0.5">
              <button className="flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg text-gray-700 hover:bg-gray-50">
                <div className="w-2 h-2 bg-green-500 rounded-full" />
                Sales Assistant
                <span className="ml-auto text-xs text-green-600">Active</span>
              </button>
            </div>
          </div>

          {/* Tag Filters Section */}
          <div className="mb-4">
            <button
              onClick={() => toggleSection('tags')}
              className="flex items-center gap-2 w-full px-2 py-1 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 rounded"
            >
              {expandedSections.tags ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
              <Tag className="w-3 h-3" />
              Tag Filters
            </button>
            {expandedSections.tags && (
              <div className="mt-1 space-y-0.5">
                {tagDefinitions.map((tag) => (
                  <button
                    key={tag.id}
                    onClick={() => {
                      clearSearch();
                      setSelectedTag(selectedTag === tag.id ? null : tag.id);
                      setSelectedFilter('all');
                      setAssignmentFilter('all');
                    }}
                    className={clsx(
                      'flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg transition-colors',
                      selectedTag === tag.id
                        ? 'bg-primary-50 text-primary-700'
                        : 'text-gray-700 hover:bg-gray-50'
                    )}
                  >
                    <span>{tag.emoji}</span>
                    <span className="truncate">{tag.label}</span>
                    <span className={clsx(
                      'ml-auto text-xs px-2 py-0.5 rounded-full',
                      tagCounts[tag.id] > 0 ? 'bg-primary-100 text-primary-700 font-medium' : 'bg-gray-100 text-gray-600'
                    )}>
                      {tagCounts[tag.id] || 0}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Team Inbox Section */}
          <div className="mb-4">
            <button
              onClick={() => toggleSection('team')}
              className="flex items-center gap-2 w-full px-2 py-1 text-xs font-medium text-gray-500 uppercase tracking-wider hover:bg-gray-50 rounded"
            >
              {expandedSections.team ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
              Team Inbox
            </button>
            {expandedSections.team && (
              <div className="mt-1 space-y-0.5">
                {teamMembers.map((member) => (
                  <button
                    key={member.id}
                    className="flex items-center gap-2 w-full px-3 py-2 text-sm rounded-lg text-gray-700 hover:bg-gray-50"
                  >
                    <div className="w-6 h-6 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 text-xs font-medium">
                      {member.avatar}
                    </div>
                    <span>{member.name}</span>
                    <span className="ml-auto text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">
                      {member.count}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Conversation List */}
      <div className="w-80 border-r border-gray-200 bg-white flex flex-col">
        {/* Search Header */}
        <div className="p-3 border-b border-gray-200">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by name, phone, or message..."
              className="w-full pl-9 pr-4 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent bg-gray-50"
            />
          </div>
        </div>

        {/* Conversation List */}
        <div className="flex-1 overflow-y-auto">
          {convsLoading ? (
            <div className="flex items-center justify-center h-48">
              <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
            </div>
          ) : filteredConversations.length === 0 ? (
            <div className="p-8 text-center text-gray-500">
              No conversations found
            </div>
          ) : (
            filteredConversations.map((conv: any) => (
              <div
                key={conv.id}
                onClick={() => setSelectedConversationId(conv.id)}
                className={clsx(
                  'p-3 border-b border-gray-100 cursor-pointer transition-colors',
                  selectedConversationId === conv.id ? 'bg-primary-50 border-l-2 border-l-primary-500' : 'hover:bg-gray-50'
                )}
              >
                <div className="flex items-start gap-3">
                  <div className="relative flex-shrink-0">
                    <div className="w-11 h-11 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white font-semibold text-base">
                      {conv.customer?.name?.charAt(0)?.toUpperCase() || '?'}
                    </div>
                    {/* Platform Icon */}
                    <div className="absolute -bottom-0.5 -right-0.5 w-5 h-5 bg-white rounded-full flex items-center justify-center shadow-sm border border-gray-100">
                      {conv.channel === 'instagram' ? (
                        <Instagram className="w-3 h-3 text-pink-500" />
                      ) : (
                        <MessageSquare className="w-3 h-3 text-green-500" />
                      )}
                    </div>
                  </div>
                  <div className="flex-1 min-w-0">
                    {/* Customer name - full width, no truncation issues */}
                    <h4 className="text-sm font-semibold text-gray-900 mb-1">
                      {conv.customer?.name || 'Unknown'}
                    </h4>
                    {/* Last message preview */}
                    <p className="text-xs text-gray-500 truncate leading-relaxed">
                      {conv.last_message?.startsWith('[IMAGE]')
                        ? '📷 Image'
                        : conv.last_message?.startsWith('[Video')
                        ? '🎥 Video'
                        : conv.last_message?.startsWith('[Audio')
                        ? '🎵 Audio'
                        : conv.last_message || 'No messages yet'}
                    </p>
                    {/* Status badges row - minimal design */}
                    <div className="flex items-center gap-1.5 mt-2 flex-wrap">
                      {/* AI enabled badge - primary indicator */}
                      {conv.ai_enabled && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded font-medium bg-cyan-100 text-cyan-700 flex items-center gap-0.5">
                          <Bot className="w-2.5 h-2.5" />
                          AI On
                        </span>
                      )}
                      {/* Assignment badge */}
                      {conv.assigned_to_id && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 flex items-center gap-0.5 font-medium">
                          <User className="w-2.5 h-2.5" />
                          {conv.assigned_to_id === agent?.id
                            ? 'You'
                            : agents.find((a: any) => a.id === conv.assigned_to_id)?.name?.split(' ')[0] || 'Agent'}
                        </span>
                      )}
                      {/* Blue unread dot - WhatsApp style indicator for needs_attention or unread */}
                      {(conv.needs_attention || (conv.unread || 0) > 0) && (
                        <span className="ml-auto w-2.5 h-2.5 bg-blue-500 rounded-full flex-shrink-0" />
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Chat Panel */}
      <div className="flex-1 flex flex-col bg-gray-50">
        {selectedConversation ? (
          <>
            {/* Chat Header */}
            <div className="px-4 py-3 bg-white border-b border-gray-200">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-gradient-to-br from-primary-400 to-primary-600 rounded-full flex items-center justify-center text-white font-medium">
                    {selectedConversation.customer?.name?.charAt(0) || '?'}
                  </div>
                  <div>
                    <p className="font-medium text-gray-900">
                      {selectedConversation.customer?.name || 'Unknown'}
                    </p>
                    <p className="text-sm text-gray-500 flex items-center gap-1">
                      <Phone className="w-3 h-3" />
                      {selectedConversation.customer?.phone || 'No phone'}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={selectedConversation.ai_enabled ? 'info' : 'default'}>
                    <Bot className="w-3 h-3 mr-1" />
                    {selectedConversation.ai_enabled ? 'AI Active' : 'Manual'}
                  </Badge>
                  <button className="p-2 hover:bg-gray-100 rounded-lg transition-colors">
                    <MoreVertical className="w-5 h-5 text-gray-500" />
                  </button>
                </div>
              </div>

              {/* Assignment Bar */}
              <div className="flex items-center justify-between mt-2 pt-2 border-t border-gray-100">
                <div className="flex items-center gap-2 text-sm">
                  {selectedConversation.assigned_to_id ? (
                    <>
                      <span className="text-gray-500">Assigned to:</span>
                      <span className="font-medium text-gray-900">
                        {selectedConversation.assigned_to_id === agent?.id
                          ? 'You'
                          : agents.find((a: any) => a.id === selectedConversation.assigned_to_id)?.name || 'Agent'}
                      </span>
                    </>
                  ) : (
                    <span className="text-orange-600 font-medium flex items-center gap-1">
                      <InboxIcon className="w-4 h-4" />
                      Unassigned
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {!selectedConversation.assigned_to_id ? (
                    <button
                      onClick={() => handleAssignToMe(selectedConversation.id)}
                      disabled={assignMutation.isPending}
                      className="flex items-center gap-1 px-3 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
                    >
                      <UserPlus className="w-4 h-4" />
                      Assign to Me
                    </button>
                  ) : (
                    <>
                      {selectedConversation.assigned_to_id === agent?.id && (
                        <button
                          onClick={() => handleUnassign(selectedConversation.id)}
                          disabled={unassignMutation.isPending}
                          className="flex items-center gap-1 px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors disabled:opacity-50"
                        >
                          <UserMinus className="w-4 h-4" />
                          Unassign
                        </button>
                      )}
                      {isAdmin && agents.length > 1 && (
                        <button
                          onClick={() => setShowTransferModal(true)}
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

            {/* Messages */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4 relative">
              {/* Upload Progress Overlay */}
              {uploadFileMutation.isPending && (
                <div className="absolute inset-0 bg-white/80 backdrop-blur-sm z-10 flex items-center justify-center">
                  <div className="flex flex-col items-center gap-3 p-6 bg-white rounded-xl shadow-lg border border-gray-100">
                    <div className="w-12 h-12 rounded-full bg-primary-100 flex items-center justify-center">
                      <Loader2 className="w-6 h-6 text-primary-600 animate-spin" />
                    </div>
                    <div className="text-center">
                      <p className="font-medium text-gray-900">Uploading file...</p>
                      <p className="text-sm text-gray-500 mt-1">Please wait while we send your file</p>
                    </div>
                  </div>
                </div>
              )}

              {msgsLoading ? (
                <div className="flex items-center justify-center h-full">
                  <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
                </div>
              ) : messages.length === 0 ? (
                <div className="flex items-center justify-center h-full text-gray-500">
                  No messages yet
                </div>
              ) : (
                messages.map((msg: any) => (
                  <div
                    key={msg.id}
                    className={clsx(
                      'flex',
                      msg.direction === 'outbound' ? 'justify-end' : 'justify-start'
                    )}
                  >
                    <div
                      className={clsx(
                        'max-w-md rounded-2xl overflow-hidden',
                        msg.direction === 'outbound'
                          ? 'bg-primary-600 text-white rounded-br-md'
                          : 'bg-white text-gray-900 rounded-bl-md shadow-sm border border-gray-100',
                        !['image', 'video', 'audio'].includes(msg.message_type) && 'px-4 py-2.5'
                      )}
                    >
                      {msg.message_type === 'image' && msg.media_url ? (
                        <div className="p-1.5">
                          <img
                            src={`http://localhost:8000/admin/conversations/media/${msg.id}`}
                            alt="Image"
                            className="w-56 h-auto max-h-72 object-cover rounded-xl cursor-pointer hover:opacity-90 transition-opacity shadow-sm"
                            onClick={() => window.open(`http://localhost:8000/admin/conversations/media/${msg.id}`, '_blank')}
                            loading="lazy"
                          />
                          {/* Only show caption if it's a real caption, not the auto-generated filename */}
                          {msg.content &&
                           !msg.content.startsWith('[IMAGE]') &&
                           !msg.content.startsWith('[Image]') &&
                           msg.content !== '[Image]' && (
                            <p className="text-sm leading-relaxed px-2 py-1.5 mt-1">{msg.content}</p>
                          )}
                        </div>
                      ) : msg.message_type === 'video' && msg.media_url ? (
                        <div className="p-1">
                          <video
                            src={`http://localhost:8000/admin/conversations/media/${msg.id}`}
                            controls
                            className="w-64 max-h-72 rounded-lg"
                            preload="metadata"
                          >
                            Your browser does not support video playback.
                          </video>
                          {msg.content && msg.content !== '[Video message]' && (
                            <p className="text-sm leading-relaxed px-2 py-1">{msg.content}</p>
                          )}
                        </div>
                      ) : msg.message_type === 'audio' && msg.media_url ? (
                        <div className="p-2">
                          <audio
                            src={`http://localhost:8000/admin/conversations/media/${msg.id}`}
                            controls
                            className="w-48"
                            preload="metadata"
                          >
                            Your browser does not support audio playback.
                          </audio>
                        </div>
                      ) : (
                        <p className="text-sm leading-relaxed">{msg.content}</p>
                      )}
                      <div
                        className={clsx(
                          'flex items-center gap-1.5 mt-1.5',
                          msg.direction === 'outbound' ? 'justify-end' : 'justify-start',
                          ['image', 'video', 'audio'].includes(msg.message_type) && 'px-4 pb-2'
                        )}
                      >
                        {msg.is_ai_generated && msg.direction === 'outbound' && (
                          <Bot className="w-3 h-3 opacity-70" />
                        )}
                        <span
                          className={clsx(
                            'text-xs',
                            msg.direction === 'outbound' ? 'text-primary-200' : 'text-gray-400'
                          )}
                        >
                          {msg.created_at ? new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
                        </span>
                      </div>
                    </div>
                  </div>
                ))
              )}
              {/* Scroll anchor for auto-scroll to bottom */}
              <div ref={messagesEndRef} />
            </div>

            {/* Message Input */}
            <div className="p-4 bg-white border-t border-gray-200">
              {/* Hidden file input */}
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileSelect}
                className="hidden"
                accept="image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.mp3,.ogg,.aac,.mp4,.3gp"
              />
              <div className="flex items-center gap-2">
                <button
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploadFileMutation.isPending}
                  className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-lg transition-colors disabled:opacity-50"
                  title="Attach file"
                >
                  {uploadFileMutation.isPending ? (
                    <Loader2 className="w-5 h-5 animate-spin" />
                  ) : (
                    <Paperclip className="w-5 h-5" />
                  )}
                </button>
                <div className="flex-1 relative">
                  <input
                    type="text"
                    value={messageInput}
                    onChange={(e) => setMessageInput(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
                    placeholder="Type a message..."
                    className="w-full px-4 py-2.5 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent pr-24"
                  />
                  <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center gap-1">
                    <Popover className="relative">
                      <PopoverButton className="p-1.5 text-gray-400 hover:text-gray-600 transition-colors focus:outline-none">
                        <Smile className="w-5 h-5" />
                      </PopoverButton>
                      <PopoverPanel
                        anchor="top end"
                        className="z-50 bg-white rounded-lg shadow-lg border border-gray-200 p-3 w-72"
                      >
                        <div className="grid grid-cols-8 gap-1">
                          {QUICK_EMOJIS.map((emoji) => (
                            <button
                              key={emoji}
                              onClick={() => setMessageInput((prev) => prev + emoji)}
                              className="w-8 h-8 flex items-center justify-center text-xl hover:bg-gray-100 rounded transition-colors"
                            >
                              {emoji}
                            </button>
                          ))}
                        </div>
                      </PopoverPanel>
                    </Popover>
                    <Popover className="relative">
                      <PopoverButton
                        onClick={handleGetAISuggestions}
                        disabled={aiSuggestionsMutation.isPending}
                        className="p-1.5 text-cyan-500 hover:text-cyan-600 transition-colors focus:outline-none disabled:opacity-50"
                        title="AI Suggest"
                      >
                        {aiSuggestionsMutation.isPending ? (
                          <Loader2 className="w-5 h-5 animate-spin" />
                        ) : (
                          <Sparkles className="w-5 h-5" />
                        )}
                      </PopoverButton>
                      {showSuggestions && aiSuggestions.length > 0 && (
                        <PopoverPanel
                          static
                          anchor="top end"
                          className="z-50 bg-white rounded-lg shadow-xl border border-gray-200 p-2 w-80 mb-2"
                        >
                          <div className="mb-2 px-2">
                            <p className="text-xs font-medium text-gray-500 flex items-center gap-1">
                              <Sparkles className="w-3 h-3" />
                              AI Suggestions
                            </p>
                          </div>
                          <div className="space-y-1">
                            {aiSuggestions.map((suggestion, index) => (
                              <button
                                key={index}
                                onClick={() => handleSelectSuggestion(suggestion)}
                                className="w-full text-left px-3 py-2 text-sm text-gray-700 hover:bg-cyan-50 hover:text-cyan-700 rounded-lg transition-colors border border-transparent hover:border-cyan-200"
                              >
                                {suggestion}
                              </button>
                            ))}
                          </div>
                          <div className="mt-2 pt-2 border-t border-gray-100">
                            <button
                              onClick={() => { setShowSuggestions(false); setAISuggestions([]); }}
                              className="w-full text-xs text-gray-400 hover:text-gray-600 py-1"
                            >
                              Dismiss
                            </button>
                          </div>
                        </PopoverPanel>
                      )}
                    </Popover>
                  </div>
                </div>
                <button
                  onClick={handleSendMessage}
                  disabled={sendMessageMutation.isPending || !messageInput.trim()}
                  className="p-2.5 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
                >
                  {sendMessageMutation.isPending ? (
                    <Loader2 className="w-5 h-5 animate-spin" />
                  ) : (
                    <Send className="w-5 h-5" />
                  )}
                </button>
              </div>
              <div className="flex items-center justify-between mt-2">
                <p className="text-xs text-gray-400 flex items-center gap-1">
                  <Bot className="w-3 h-3" />
                  AI will respond automatically. Type to override.
                </p>
                <div className="flex items-center gap-1 text-xs">
                  <span className="text-gray-400">Channel:</span>
                  <button className="flex items-center gap-1 px-2 py-1 bg-green-50 text-green-700 rounded hover:bg-green-100 transition-colors">
                    <MessageSquare className="w-3 h-3" />
                    WhatsApp
                  </button>
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="flex items-center justify-center h-full text-gray-500">
            Select a conversation to start chatting
          </div>
        )}
      </div>

      {/* Customer Details Panel */}
      {selectedConversation && (
        <div className="w-72 border-l border-gray-200 bg-white p-4 overflow-y-auto">
          <h3 className="font-semibold text-gray-900 mb-4">Customer Details</h3>

          <div className="space-y-4">
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Name</label>
              <p className="text-sm text-gray-900 mt-1 font-medium">
                {selectedConversation.customer?.name || 'Unknown'}
              </p>
            </div>

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Phone</label>
              <p className="text-sm text-gray-900 mt-1">
                {selectedConversation.customer?.phone || 'No phone'}
              </p>
            </div>

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Lead Status</label>
              <div className="mt-1">
                <span className={clsx(
                  'inline-flex items-center gap-1 px-2 py-1 rounded text-sm',
                  selectedConversation.customer?.lead_status === 'qualified' ? 'bg-green-50 text-green-700' :
                  selectedConversation.customer?.lead_status === 'engaged' ? 'bg-yellow-50 text-yellow-700' :
                  'bg-blue-50 text-blue-700'
                )}>
                  {selectedConversation.customer?.lead_status || 'new'}
                </span>
              </div>
            </div>

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Lead Score</label>
              <div className="flex items-center gap-2 mt-1">
                <div className="flex-1 h-2 bg-gray-200 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-green-500 rounded-full"
                    style={{ width: `${selectedConversation.customer?.lead_score || 0}%` }}
                  />
                </div>
                <span className="text-sm font-medium text-gray-900">
                  {selectedConversation.customer?.lead_score || 0}
                </span>
              </div>
            </div>

            <hr className="border-gray-200" />

            {/* Tags Section */}
            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">Tags</label>
              {/* Current Tags */}
              <div className="flex flex-wrap gap-1.5 mb-2">
                {(selectedConversation.tags || []).length > 0 ? (
                  (selectedConversation.tags || []).map((tag: string) => (
                    <span
                      key={tag}
                      className="inline-flex items-center gap-1 px-2 py-1 bg-primary-50 text-primary-700 rounded-full text-xs font-medium"
                    >
                      <Tag className="w-3 h-3" />
                      {tag.replace(/_/g, ' ')}
                      <button
                        onClick={() => {
                          const newTags = (selectedConversation.tags || []).filter((t: string) => t !== tag);
                          updateTagsMutation.mutate({
                            conversationId: selectedConversation.id,
                            tags: newTags,
                          });
                        }}
                        disabled={updateTagsMutation.isPending}
                        className="ml-0.5 hover:text-primary-900 transition-colors"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-400 italic">No tags assigned</span>
                )}
              </div>
              {/* Add Tag Dropdown */}
              <Popover className="relative">
                <PopoverButton className="flex items-center gap-1 px-2 py-1.5 text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 rounded-lg transition-colors">
                  <Plus className="w-3 h-3" />
                  Add Tag
                </PopoverButton>
                <PopoverPanel
                  anchor="bottom start"
                  className="z-50 bg-white rounded-lg shadow-xl border border-gray-200 p-2 w-48 mt-1"
                >
                  {({ close }) => (
                    <div className="space-y-1 max-h-64 overflow-y-auto">
                      {(tagOptionsData?.tags || [])
                        .filter((tag: string) => !(selectedConversation.tags || []).includes(tag))
                        .map((tag: string) => (
                          <button
                            key={tag}
                            onClick={() => {
                              const newTags = [...(selectedConversation.tags || []), tag];
                              updateTagsMutation.mutate({
                                conversationId: selectedConversation.id,
                                tags: newTags,
                              });
                              close();
                            }}
                            disabled={updateTagsMutation.isPending}
                            className="w-full text-left px-3 py-2 text-sm text-gray-700 hover:bg-primary-50 hover:text-primary-700 rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50"
                          >
                            <Tag className="w-3 h-3" />
                            {tag.replace(/_/g, ' ')}
                          </button>
                        ))}
                      {(tagOptionsData?.tags || []).filter((tag: string) => !(selectedConversation.tags || []).includes(tag)).length === 0 && (
                        <p className="text-xs text-gray-400 text-center py-2">All tags assigned</p>
                      )}
                    </div>
                  )}
                </PopoverPanel>
              </Popover>
            </div>

            <hr className="border-gray-200" />

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Message Count</label>
              <p className="text-sm text-gray-900 mt-1">{selectedConversation.message_count || 0} messages</p>
            </div>

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide">Channel</label>
              <p className="text-sm text-gray-900 mt-1 capitalize">{selectedConversation.channel || 'whatsapp'}</p>
            </div>

            <hr className="border-gray-200" />

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">Quick Actions</label>
              <div className="space-y-2">
                <button
                  onClick={handleCreateOrder}
                  className="w-full px-3 py-2 text-sm text-left bg-primary-50 text-primary-700 hover:bg-primary-100 rounded-lg transition-colors flex items-center gap-2"
                >
                  <Package className="w-4 h-4" />
                  Create Order
                </button>
                <button
                  onClick={handleSendPriceList}
                  disabled={sendMessageMutation.isPending}
                  className="w-full px-3 py-2 text-sm text-left bg-gray-50 hover:bg-gray-100 rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50"
                >
                  {sendMessageMutation.isPending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <DollarSign className="w-4 h-4" />
                  )}
                  Send Price List
                </button>
                <button
                  onClick={handleMarkAsHotLead}
                  disabled={updateCustomerMutation.isPending || selectedConversation?.customer?.lead_status === 'hot_lead'}
                  className={clsx(
                    'w-full px-3 py-2 text-sm text-left rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50',
                    selectedConversation?.customer?.lead_status === 'hot_lead'
                      ? 'bg-orange-100 text-orange-700'
                      : 'bg-gray-50 hover:bg-gray-100'
                  )}
                >
                  {updateCustomerMutation.isPending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Flame className="w-4 h-4" />
                  )}
                  {selectedConversation?.customer?.lead_status === 'hot_lead' ? '🔥 Hot Lead' : 'Mark as Hot Lead'}
                </button>
                <button
                  onClick={handleMarkAsResolved}
                  disabled={updateConversationMutation.isPending || selectedConversation?.status === 'resolved'}
                  className={clsx(
                    'w-full px-3 py-2 text-sm text-left rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50',
                    selectedConversation?.status === 'resolved'
                      ? 'bg-green-100 text-green-700'
                      : 'bg-gray-50 hover:bg-gray-100'
                  )}
                >
                  {updateConversationMutation.isPending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <CheckCircle className="w-4 h-4" />
                  )}
                  {selectedConversation?.status === 'resolved' ? '✓ Resolved' : 'Mark as Resolved'}
                </button>
              </div>
            </div>

            <hr className="border-gray-200" />

            <div>
              <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">AI Settings</label>
              <div className="flex items-center justify-between">
                <span className="text-sm text-gray-700">AI Auto-Reply</span>
                <button
                  onClick={() => handleToggleAI(selectedConversation.id, selectedConversation.ai_enabled)}
                  disabled={toggleAIMutation.isPending}
                  className={clsx(
                    'relative w-10 h-5 rounded-full transition-colors disabled:opacity-50',
                    selectedConversation.ai_enabled ? 'bg-primary-600' : 'bg-gray-300'
                  )}
                >
                  <span
                    className={clsx(
                      'absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full transition-transform',
                      selectedConversation.ai_enabled ? 'translate-x-5' : ''
                    )}
                  />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Transfer Modal */}
      <TransferModal
        isOpen={showTransferModal}
        onClose={() => setShowTransferModal(false)}
        onTransfer={handleTransfer}
        agents={agents}
        currentAgentId={selectedConversation?.assigned_to_id || null}
        conversationCustomerName={selectedConversation?.customer?.name || 'Unknown'}
        isTransferring={transferMutation.isPending}
      />

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={showCreateOrderModal}
        onClose={() => setShowCreateOrderModal(false)}
        preselectedCustomerId={selectedConversation?.customer?.id}
      />
    </div>
  );
}
