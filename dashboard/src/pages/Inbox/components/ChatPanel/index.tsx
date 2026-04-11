/**
 * CarbonCraft Inbox - Chat Panel
 *
 * Main chat area component containing:
 * - Chat header with customer info and assignment controls
 * - Message list with virtualization
 * - Message input with emoji and AI suggestions
 */

import { memo, useState, useCallback, useEffect, useRef, useMemo } from 'react';
import type { RefObject } from 'react';
import { useInbox } from '../../contexts/InboxContext';
import { useWebSocketContext } from '../../../../contexts/WebSocketContext';
import {
  useInfiniteConversationMessages,
  useSendMessage,
  useUploadFile,
  useAssignConversation,
  useUnassignConversation,
  useAISuggestions,
  useUpdateConversation,
  useMarkNeedsAttention,
} from '../../../../hooks/useApi';
import ChatHeader from './ChatHeader';
import MessageList from './MessageList';
import MessageInput from './MessageInput';
import type { Message } from '../../types';

interface ChatPanelProps {
  onShowTransferModal: () => void;
  onShowCustomerPanel?: () => void;
  onBack?: () => void;
  composerRef?: RefObject<HTMLTextAreaElement | null>;
  pendingQuickReply?: string | null;
  onQuickReplyApplied?: () => void;
}

function ChatPanel({
  onShowTransferModal,
  onShowCustomerPanel,
  onBack,
  composerRef,
  pendingQuickReply,
  onQuickReplyApplied
}: ChatPanelProps) {
  const {
    selectedConversation,
    selectedConversationId,
    agents,
    agent,
    isAdmin,
  } = useInbox();

  const { subscribe, unsubscribe, isConnected } = useWebSocketContext();
  const previousConversationIdRef = useRef<string | null>(null);

  // Subscribe to WebSocket for real-time message delivery
  useEffect(() => {
    // Unsubscribe from previous conversation
    if (previousConversationIdRef.current && previousConversationIdRef.current !== selectedConversationId) {
      unsubscribe(previousConversationIdRef.current);
    }

    // Subscribe to new conversation
    if (selectedConversationId && isConnected) {
      subscribe(selectedConversationId);
    }

    previousConversationIdRef.current = selectedConversationId || null;

    // Cleanup on unmount
    return () => {
      if (previousConversationIdRef.current) {
        unsubscribe(previousConversationIdRef.current);
      }
    };
  }, [selectedConversationId, isConnected, subscribe, unsubscribe]);

  // Message input state
  const [messageInput, setMessageInput] = useState('');

  // Reply-to-message state
  const [replyToMessage, setReplyToMessage] = useState<Message | null>(null);

  // Apply pending quick reply when it changes
  useEffect(() => {
    if (pendingQuickReply) {
      setMessageInput(pendingQuickReply);
      onQuickReplyApplied?.();
      // Focus the composer
      composerRef?.current?.focus();
    }
  }, [pendingQuickReply, onQuickReplyApplied, composerRef]);
  const [aiSuggestions, setAISuggestions] = useState<string[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);

  // Fetch messages with infinite scroll (newest first, scroll up for older)
  const {
    data: messagesData,
    isLoading: msgsLoading,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteConversationMessages(selectedConversationId || '');

  // Flatten pages into chronological order (oldest first for display)
  const messages = useMemo(() => {
    if (!messagesData?.pages) return [];
    // Pages are in desc order (page 1 = newest, page 2 = older)
    // Each page's items are also in desc order
    // Reverse both to get chronological order for display
    return messagesData.pages
      .slice()
      .reverse()
      .flatMap((page: any) => [...(page.items || [])].reverse());
  }, [messagesData]);

  // Mutations
  const sendMessageMutation = useSendMessage();
  const uploadFileMutation = useUploadFile();
  const assignMutation = useAssignConversation();
  const unassignMutation = useUnassignConversation();
  const aiSuggestionsMutation = useAISuggestions();
  const updateConversationMutation = useUpdateConversation();
  const markNeedsAttentionMutation = useMarkNeedsAttention();

  // Handlers
  const handleSendMessage = useCallback(async () => {
    if (!messageInput.trim() || !selectedConversationId) return;

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: selectedConversationId,
        content: messageInput,
        replyToMessageId: replyToMessage?.id,
      });
      setMessageInput('');
      setReplyToMessage(null); // Clear reply state after sending
    } catch (error) {
      console.error('Failed to send message:', error);
    }
  }, [messageInput, selectedConversationId, sendMessageMutation, replyToMessage]);

  // Handle reply to message
  const handleReplyToMessage = useCallback((message: Message) => {
    setReplyToMessage(message);
    composerRef?.current?.focus();
  }, [composerRef]);

  // Cancel reply
  const handleCancelReply = useCallback(() => {
    setReplyToMessage(null);
  }, []);

  const handleFileSelect = useCallback(
    async (event: React.ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      if (!file || !selectedConversationId) return;

      // Validate file size (16MB max)
      if (file.size > 16 * 1024 * 1024) {
        alert('File too large. Maximum size is 16MB.');
        return;
      }

      try {
        await uploadFileMutation.mutateAsync({
          conversationId: selectedConversationId,
          file,
        });
      } catch (error: any) {
        console.error('Failed to upload file:', error);
        alert('Failed to upload file. Please try again.');
      }

      // Reset input
      event.target.value = '';
    },
    [selectedConversationId, uploadFileMutation]
  );

  const handleAssignToMe = useCallback(async () => {
    if (!agent?.id || !selectedConversationId) return;
    try {
      await assignMutation.mutateAsync({
        conversationId: selectedConversationId,
        agentId: agent.id,
      });
    } catch (error) {
      console.error('Failed to assign conversation:', error);
    }
  }, [agent?.id, selectedConversationId, assignMutation]);

  const handleUnassign = useCallback(async () => {
    if (!selectedConversationId) return;
    try {
      await unassignMutation.mutateAsync(selectedConversationId);
    } catch (error) {
      console.error('Failed to unassign conversation:', error);
    }
  }, [selectedConversationId, unassignMutation]);

  const handleGetAISuggestions = useCallback(async () => {
    if (!selectedConversationId) return;

    try {
      const result = await aiSuggestionsMutation.mutateAsync(selectedConversationId);
      setAISuggestions(result.suggestions);
      setShowSuggestions(true);
    } catch (error) {
      console.error('Failed to get AI suggestions:', error);
    }
  }, [selectedConversationId, aiSuggestionsMutation]);

  const handleSelectSuggestion = useCallback((suggestion: string) => {
    setMessageInput(suggestion);
    setShowSuggestions(false);
    setAISuggestions([]);
  }, []);

  const handleDismissSuggestions = useCallback(() => {
    setShowSuggestions(false);
    setAISuggestions([]);
  }, []);

  const handleMarkResolved = useCallback(async () => {
    if (!selectedConversationId) return;
    if (!window.confirm('Mark this conversation as resolved?')) return;
    try {
      await updateConversationMutation.mutateAsync({
        id: selectedConversationId,
        status: 'resolved',
      });
    } catch (error) {
      console.error('Failed to mark resolved:', error);
    }
  }, [selectedConversationId, updateConversationMutation]);

  const handleReopen = useCallback(async () => {
    if (!selectedConversationId) return;
    try {
      await updateConversationMutation.mutateAsync({
        id: selectedConversationId,
        status: 'active',
      });
    } catch (error) {
      console.error('Failed to reopen:', error);
    }
  }, [selectedConversationId, updateConversationMutation]);

  const handleMarkUnread = useCallback(async () => {
    if (!selectedConversationId) return;
    try {
      await markNeedsAttentionMutation.mutateAsync({
        id: selectedConversationId,
        needsAttention: true,
      });
    } catch (error) {
      console.error('Failed to mark unread:', error);
    }
  }, [selectedConversationId, markNeedsAttentionMutation]);

  // Empty state
  if (!selectedConversation) {
    return (
      <div className="flex-1 flex flex-col bg-gray-50 overscroll-contain">
        <div className="flex items-center justify-center h-full text-gray-500">
          Select a conversation to start chatting
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 min-h-0 min-w-0 flex flex-col bg-gray-50 overscroll-contain overflow-hidden">
      {/* Chat Header */}
      <ChatHeader
        conversation={selectedConversation}
        agents={agents}
        currentAgentId={agent?.id}
        isAdmin={isAdmin}
        onAssignToMe={handleAssignToMe}
        onUnassign={handleUnassign}
        onTransfer={onShowTransferModal}
        onShowCustomerPanel={onShowCustomerPanel}
        onBack={onBack}
        isAssigning={assignMutation.isPending}
        isUnassigning={unassignMutation.isPending}
        onMarkResolved={handleMarkResolved}
        onReopen={handleReopen}
        onMarkUnread={handleMarkUnread}
        isResolving={updateConversationMutation.isPending}
      />

      {/* Message List */}
      <MessageList
        messages={messages}
        isLoading={msgsLoading}
        isUploadPending={uploadFileMutation.isPending}
        onReplyToMessage={handleReplyToMessage}
        hasOlderMessages={!!hasNextPage}
        isLoadingOlder={isFetchingNextPage}
        onLoadOlderMessages={() => fetchNextPage()}
      />

      {/* Message Input */}
      <MessageInput
        value={messageInput}
        onChange={setMessageInput}
        onSend={handleSendMessage}
        onFileSelect={handleFileSelect}
        onGetAISuggestions={handleGetAISuggestions}
        aiSuggestions={aiSuggestions}
        showSuggestions={showSuggestions}
        onSelectSuggestion={handleSelectSuggestion}
        onDismissSuggestions={handleDismissSuggestions}
        isSending={sendMessageMutation.isPending}
        isUploading={uploadFileMutation.isPending}
        isGettingSuggestions={aiSuggestionsMutation.isPending}
        textareaRef={composerRef}
        replyToMessage={replyToMessage}
        onCancelReply={handleCancelReply}
      />
    </div>
  );
}

export default memo(ChatPanel);
