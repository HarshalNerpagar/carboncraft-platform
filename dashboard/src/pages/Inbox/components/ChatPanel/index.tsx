import { OrderContextBar } from '../../../../components/inbox/OrderContext';
/**
 * CarbonCraft Inbox - Chat Panel
 *
 * Main chat area component containing:
 * - Chat header with customer info and assignment controls
 * - Chronological message list with older-page loading
 * - Message input with emoji picker and quick replies
 */

import { memo, useState, useCallback, useEffect, useRef, useMemo } from 'react';
import type { RefObject } from 'react';
import { useInbox } from '../../contexts/InboxContext';
import { useWebSocketContext } from '../../../../contexts/WebSocketContext';
import { useKeyboardVisible } from '../../../../hooks/useMediaQuery';
import {
  useInfiniteConversationMessages,
  useSendMessage,
  useSendCatalogue,
  useUploadFile,
  useAssignConversation,
  useUnassignConversation,
  useUpdateConversation,
  useMarkNeedsAttention,
} from '../../../../hooks/useApi';
import ChatHeader from './ChatHeader';
import MessageList from './MessageList';
import MessageInput from './MessageInput';
import PasteImageDialog from './PasteImageDialog';
import MiraPanel from './MiraPanel';
import type { Message } from '../../types';

// Lead desk drafts stay in memory only, never browser storage or analytics.
const leadDeskDrafts = new Map<string, string>();

interface ChatPanelProps {
  draftKey?: string;
  hideHeader?: boolean;
  composerBlockedReason?: string;
  onMessageSent?: () => void;
  onShowTransferModal: () => void;
  onShowCustomerPanel?: () => void;
  onBack?: () => void;
  composerRef?: RefObject<HTMLTextAreaElement | null>;
  pendingQuickReply?: string | null;
  onQuickReplyApplied?: () => void;
}

function ChatPanel({
  draftKey,
  hideHeader = false,
  composerBlockedReason,
  onMessageSent,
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
    isChatLoading,
    chatError,
    retryChat,
    agents,
    agent,
    isAdmin,
  } = useInbox();

  const { subscribe, unsubscribe, isConnected } = useWebSocketContext();
  const keyboardVisible = useKeyboardVisible();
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
  const [messageInput, setMessageInput] = useState(() => draftKey ? leadDeskDrafts.get(draftKey) || '' : '');
  const [miraConversationId, setMiraConversationId] = useState<string | null>(null);
  const [pastedImage, setPastedImage] = useState<{ file: File; conversationId: string; caption: string } | null>(null);
  const [pasteError, setPasteError] = useState<string | null>(null);
  const activeConversationRef = useRef(selectedConversationId);
  activeConversationRef.current = selectedConversationId;
  useEffect(() => {
    setPastedImage(null);
    setPasteError(null);
  }, [selectedConversationId]);
  useEffect(() => {
    if (!draftKey) return;
    if (messageInput) leadDeskDrafts.set(draftKey, messageInput);
    else leadDeskDrafts.delete(draftKey);
  }, [draftKey, messageInput]);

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
    // A new message can shift offset boundaries while an older page loads.
    // Keep one row per identity, preferring the fresher page's delivery state.
    const unique = new Map<string, Message>();
    for (const page of messagesData.pages) {
      for (const message of page.items || []) {
        if (!unique.has(message.id)) unique.set(message.id, message as Message);
      }
    }
    return [...unique.values()].reverse();
  }, [messagesData]);

  // Mutations
  const sendMessageMutation = useSendMessage();
  const sendCatalogueMutation = useSendCatalogue();
  const uploadFileMutation = useUploadFile();
  const assignMutation = useAssignConversation();
  const unassignMutation = useUnassignConversation();
  const updateConversationMutation = useUpdateConversation();
  const markNeedsAttentionMutation = useMarkNeedsAttention();

  const handlePaste = useCallback((event: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = Array.from(event.clipboardData.items);
    let images = items.filter(item => item.kind === 'file' && item.type.startsWith('image/'))
      .map(item => item.getAsFile()).filter((file): file is File => !!file);
    if (!images.length) images = Array.from(event.clipboardData.files).filter(file => file.type.startsWith('image/'));
    if (!images.length) return; // Preserve native text/URL pasting.
    event.preventDefault();
    if (composerBlockedReason || !selectedConversationId || uploadFileMutation.isPending || sendMessageMutation.isPending) return;
    setPasteError(null);
    if (images.length !== 1) { setPasteError('Please paste one image at a time.'); return; }
    const file = images[0];
    if (!['image/png', 'image/jpeg'].includes(file.type)) { setPasteError('Please copy a PNG or JPEG image.'); return; }
    if (!file.size || file.size > 5 * 1024 * 1024) { setPasteError('Please use an image smaller than 5 MB.'); return; }
    const named = new File([file], `screenshot-${Date.now()}.${file.type === 'image/png' ? 'png' : 'jpg'}`, { type: file.type });
    setPastedImage({ file: named, conversationId: selectedConversationId, caption: messageInput });
  }, [composerBlockedReason, selectedConversationId, messageInput, uploadFileMutation.isPending, sendMessageMutation.isPending]);

  const sendPastedImage = async (caption: string) => {
    const pending = pastedImage;
    if (!pending || composerBlockedReason || pending.conversationId !== activeConversationRef.current) {
      throw new Error('Conversation changed');
    }
    await uploadFileMutation.mutateAsync({ conversationId: pending.conversationId, file: pending.file, caption });
    if (activeConversationRef.current !== pending.conversationId) return;
    setPastedImage(current => current === pending ? null : current);
    setMessageInput(current => current === pending.caption ? '' : current);
    onMessageSent?.();
  };

  // Handlers
  const handleSendMessage = useCallback(async () => {
    if (composerBlockedReason || !messageInput.trim() || !selectedConversationId) return;

    try {
      await sendMessageMutation.mutateAsync({
        conversationId: selectedConversationId,
        content: messageInput,
        replyToMessageId: replyToMessage?.id,
      });
      if (draftKey) leadDeskDrafts.delete(draftKey);
      setMessageInput('');
      setReplyToMessage(null); // Clear reply state after sending
      onMessageSent?.();
    } catch (error: any) {
      console.error('Failed to send message:', error);
      const detail = error?.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : (detail?.message ?? 'Please try again.');
      alert('Could not send message: ' + msg);
    }
  }, [messageInput, selectedConversationId, sendMessageMutation, replyToMessage, composerBlockedReason, onMessageSent, draftKey]);

  // Send the MetalExpress catalogue carousel (Instagram only) to the customer.
  const handleSendCatalogue = useCallback(async () => {
    if (composerBlockedReason || !selectedConversationId) return;
    if (!window.confirm('Send the MetalExpress catalogue (5 designs) to this customer?')) return;
    try {
      await sendCatalogueMutation.mutateAsync({ conversationId: selectedConversationId });
      onMessageSent?.();
    } catch (error: any) {
      console.error('Failed to send catalogue:', error);
      const detail = error?.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : (detail?.message ?? 'Please try again.');
      alert('Could not send catalogue: ' + msg);
    }
  }, [selectedConversationId, sendCatalogueMutation, composerBlockedReason, onMessageSent]);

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
      if (composerBlockedReason || !file || !selectedConversationId) return;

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
        onMessageSent?.();
      } catch (error: any) {
        console.error('Failed to upload file:', error);
        alert('Failed to upload file. Please try again.');
      }

      // Reset input
      event.target.value = '';
    },
    [selectedConversationId, uploadFileMutation, composerBlockedReason, onMessageSent]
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
          <div role={chatError ? 'alert' : 'status'}>
            {chatError ? 'Could not load this conversation.' :
              isChatLoading ? 'Loading conversation…' : 'Select a conversation to start chatting'}
            {chatError && <button onClick={() => retryChat()} className="ml-2 underline">Retry chat</button>}
            {onBack && <button onClick={onBack} className="block mt-3 underline">Back to inbox</button>}
          </div>
        </div>
      </div>
    );
  }

  return (
    <>
    <div className="flex-1 min-h-0 min-w-0 flex flex-col bg-gray-50 overscroll-contain overflow-hidden">
      {chatError && (
        <div role="alert" className="px-4 py-2 text-sm text-status-urgent bg-status-urgent-tint">
          Could not refresh this conversation.{' '}
          <button onClick={() => retryChat()} className="underline">Retry chat</button>
        </div>
      )}
      {/* Chat Header */}
      {!hideHeader && <ChatHeader
        conversation={selectedConversation}
        agents={agents}
        currentAgentId={agent?.id}
        isAdmin={isAdmin}
        onAssignToMe={handleAssignToMe}
        onUnassign={handleUnassign}
        onTransfer={onShowTransferModal}
        onShowCustomerPanel={onShowCustomerPanel}
        onBack={onBack}
        onShowMira={selectedConversation.channel === 'whatsapp' && (isAdmin || agent?.role === 'agent') ? () => setMiraConversationId(selectedConversation.id) : undefined}
        isAssigning={assignMutation.isPending}
        isUnassigning={unassignMutation.isPending}
        onMarkResolved={handleMarkResolved}
        onReopen={handleReopen}
        onMarkUnread={handleMarkUnread}
        isResolving={updateConversationMutation.isPending}
      />}

      <OrderContextBar context={selectedConversation.order_context} onShowHistory={onShowCustomerPanel} />

      {/* Message List */}
      <MessageList
        key={selectedConversationId}
        messages={messages}
        isLoading={msgsLoading}
        isUploadPending={uploadFileMutation.isPending}
        onReplyToMessage={handleReplyToMessage}
        hasOlderMessages={!!hasNextPage}
        isLoadingOlder={isFetchingNextPage}
        onLoadOlderMessages={() => fetchNextPage()}
        keyboardVisible={keyboardVisible}
      />

      {/* Lead desk ownership guard is opt-in; the regular Inbox is unchanged. */}
      {composerBlockedReason && <p role="status" className="shrink-0 border-t border-amber-100 bg-amber-50 px-4 py-2 text-xs text-amber-900">{composerBlockedReason}</p>}
      <fieldset disabled={!!composerBlockedReason} className="m-0 min-w-0 shrink-0 border-0 p-0">
      {pasteError && <p role="alert" className="px-4 py-2 text-sm text-red-600">{pasteError}</p>}
      {pastedImage?.conversationId === selectedConversationId && !composerBlockedReason && <PasteImageDialog
        file={pastedImage.file} initialCaption={pastedImage.caption}
        recipient={selectedConversation.customer?.name || selectedConversation.customer?.phone || 'customer'}
        onClose={() => setPastedImage(null)} onSend={sendPastedImage} />}
      <MessageInput
        value={messageInput}
        onChange={setMessageInput}
        onSend={handleSendMessage}
        onFileSelect={handleFileSelect}
        onPaste={handlePaste}
        isSending={sendMessageMutation.isPending}
        isUploading={uploadFileMutation.isPending}
        replyToMessage={replyToMessage}
        onCancelReply={handleCancelReply}
        conversation={selectedConversation}
        onSendCatalogue={handleSendCatalogue}
        isSendingCatalogue={sendCatalogueMutation.isPending}
      />
      </fieldset>
    </div>
      {miraConversationId === selectedConversationId && selectedConversationId && <MiraPanel
        key={selectedConversationId} conversationId={selectedConversationId}
        customerName={selectedConversation.customer?.name || selectedConversation.customer?.phone || 'Customer'}
        onClose={() => setMiraConversationId(null)} />}
    </>
  );
}

export default memo(ChatPanel);
