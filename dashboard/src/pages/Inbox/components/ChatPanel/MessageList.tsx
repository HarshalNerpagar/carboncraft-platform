/**
 * CarbonCraft Inbox - Message List
 *
 * Chronological message thread with day separators, calm bubbles, media,
 * reactions and reply threading.
 */

import { memo, useRef, useEffect, useState, useMemo, Fragment } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Loader2, Reply } from 'lucide-react';
import clsx from 'clsx';
import type { Message } from '../../types';
import { getMediaUrl, getConversationMessages } from '../../../../services/api';
import { MessageImage, MessageImageViewer } from './MessageImage';
import { useBackDismiss } from '../../contexts/InboxContext';
import MessageStatusTicks from './MessageStatusTicks';
import MessageLinkStatus from './MessageLinkStatus';

interface MessageListProps {
  messages: Message[];
  isLoading: boolean;
  isUploadPending: boolean;
  onReplyToMessage?: (message: Message) => void;
  hasOlderMessages?: boolean;
  isLoadingOlder?: boolean;
  onLoadOlderMessages?: () => void;
  /** Mobile: true while the on-screen keyboard is open — keep the latest message in view. */
  keyboardVisible?: boolean;
}

// Base message height estimate
const ESTIMATE_SIZE = 80;

// --- Day separator helpers ---
function sameDay(a?: string, b?: string): boolean {
  if (!a || !b) return false;
  return new Date(a).toDateString() === new Date(b).toDateString();
}
function formatDayLabel(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  const now = new Date();
  const today = now.toDateString();
  const yesterday = new Date(now.getTime() - 86400000).toDateString();
  if (d.toDateString() === today) return 'Today';
  if (d.toDateString() === yesterday) return 'Yesterday';
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    ...(sameYear ? {} : { year: 'numeric' }),
  });
}

function MessageList({ messages, isLoading, isUploadPending, onReplyToMessage, hasOlderMessages, isLoadingOlder, onLoadOlderMessages, keyboardVisible }: MessageListProps) {
  const parentRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const prevMessagesLengthRef = useRef(0);
  const prevScrollHeightRef = useRef(0);
  const isLoadingOlderRef = useRef(false);
  const queryClient = useQueryClient();
  const [history, setHistory] = useState<Message[] | null>(null);
  const [highlighted, setHighlighted] = useState<string | null>(null);
  const [openingOriginal, setOpeningOriginal] = useState(false);
  const [navigationError, setNavigationError] = useState<string | null>(null);
  const [imageId, setImageId] = useState<string | null>(null);
  useBackDismiss(!!imageId, () => setImageId(null));
  const navigationRef = useRef(0);
  const latestScrollRef = useRef(0);
  const displayed = history ?? messages;
  const messageIndex = useMemo(() => new Map(displayed.map(m => [m.id, m])), [displayed]);
  useEffect(() => () => { navigationRef.current++; }, []);

  const scrollToMessage = (id: string) => {
    requestAnimationFrame(() => {
      parentRef.current?.querySelector(`[data-message-id="${CSS.escape(id)}"]`)
        ?.scrollIntoView({ block: 'center', behavior: 'instant' });
    });
  };
  useEffect(() => { if (highlighted) scrollToMessage(highlighted); }, [history, highlighted]);

  const openOriginal = async (id: string) => {
    const requestId = ++navigationRef.current;
    setNavigationError(null);
    if (messageIndex.has(id)) {
      setOpeningOriginal(false);
      setHighlighted(id);
      scrollToMessage(id);
      return;
    }
    const conversationId = messages[0]?.conversation_id;
    if (!conversationId) return;
    setOpeningOriginal(true);
    try {
      const page = await queryClient.fetchQuery({
        queryKey: ['conversation', conversationId, 'message-context', id],
        queryFn: () => getConversationMessages(conversationId, 1, 50, 'desc', id),
        staleTime: 60000,
      });
      if (navigationRef.current !== requestId) return;
      if (!page.items.some(m => m.id === id)) throw new Error('Original not found');
      if (!history) latestScrollRef.current = parentRef.current?.scrollTop ?? 0;
      setHistory([...page.items].reverse() as Message[]);
      setHighlighted(id);
    } catch {
      if (navigationRef.current === requestId) setNavigationError('Original message unavailable. Please try again.');
    } finally {
      if (navigationRef.current === requestId) setOpeningOriginal(false);
    }
  };

  // Virtual list configuration
  const virtualizer = useVirtualizer({
    count: messages.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ESTIMATE_SIZE,
    overscan: 10,
  });
  void virtualizer;

  // Smart scroll: preserve position when older messages are prepended,
  // scroll to bottom on initial load or new messages at the end
  useEffect(() => {
    if (history) return;
    if (!parentRef.current || messages.length === 0) return;
    const container = parentRef.current;
    const newLength = messages.length;
    const prevLength = prevMessagesLengthRef.current;

    if (newLength > prevLength && isLoadingOlderRef.current) {
      // Older messages prepended — restore scroll position
      const newScrollHeight = container.scrollHeight;
      container.scrollTop = newScrollHeight - prevScrollHeightRef.current;
      isLoadingOlderRef.current = false;
    } else if (prevLength === 0) {
      // Initial load — jump to bottom instantly (no animation)
      // Use requestAnimationFrame to ensure DOM has fully rendered
      requestAnimationFrame(() => {
        container.scrollTop = container.scrollHeight;
      });
    } else if (newLength > prevLength) {
      // New message arrived — smooth scroll to bottom
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }

    prevMessagesLengthRef.current = newLength;
  }, [messages.length]);

  // When the on-screen keyboard opens (mobile) the chat shrinks — keep the most
  // recent message pinned in view above the composer, like WhatsApp.
  useEffect(() => {
    if (!keyboardVisible) return;
    requestAnimationFrame(() => {
      const el = parentRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }, [keyboardVisible]);

  return (
    <div ref={parentRef} className="flex-1 min-h-0 overflow-y-auto overscroll-contain mobile-scroll-fix scroll-momentum p-4 space-y-3 relative">
      {imageId && <MessageImageViewer key={imageId} id={imageId} onClose={() => setImageId(null)} />}
      {history && <div className="sticky top-0 z-10 bg-surface border border-hairline rounded-lg p-2 text-sm">
        Viewing earlier messages. <button className="text-accent font-medium" onClick={() => {
          navigationRef.current++;
          setOpeningOriginal(false);
          setHistory(null);
          setHighlighted(null);
          requestAnimationFrame(() => { if (parentRef.current) parentRef.current.scrollTop = latestScrollRef.current; });
        }}>Back to latest messages</button>
      </div>}
      {openingOriginal && <p role="status" className="text-sm text-ink-muted">Finding original message…</p>}
      {navigationError && <p role="alert" className="text-sm text-red-600">{navigationError}</p>}
      {/* Upload Progress Overlay */}
      {isUploadPending && (
        <div className="absolute inset-0 bg-surface/80 backdrop-blur-sm z-10 flex items-center justify-center">
          <div className="flex flex-col items-center gap-3 p-6 bg-surface rounded-xl shadow-card border border-hairline">
            <div className="w-12 h-12 rounded-full bg-accent-soft flex items-center justify-center">
              <Loader2 className="w-6 h-6 text-accent animate-spin" />
            </div>
            <div className="text-center">
              <p className="font-medium text-ink">Uploading file...</p>
              <p className="text-sm text-ink-muted mt-1">Please wait while we send your file</p>
            </div>
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="flex items-center justify-center h-full">
          <Loader2 className="w-6 h-6 text-ink-faint animate-spin" />
        </div>
      ) : messages.length === 0 ? (
        <div className="flex items-center justify-center h-full text-ink-muted text-sm">
          No messages yet
        </div>
      ) : (
        <>
          {hasOlderMessages && !history && (
            <div className="flex justify-center py-2">
              <button
                onClick={() => {
                  if (parentRef.current) {
                    prevScrollHeightRef.current = parentRef.current.scrollHeight;
                    isLoadingOlderRef.current = true;
                  }
                  onLoadOlderMessages?.();
                }}
                disabled={isLoadingOlder}
                className="px-4 py-2 text-sm font-medium text-accent bg-accent-soft hover:bg-accent/10 rounded-lg transition-colors disabled:opacity-50 flex items-center gap-2"
              >
                {isLoadingOlder ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Loading...
                  </>
                ) : (
                  'Load older messages'
                )}
              </button>
            </div>
          )}
          {displayed.map((msg, i) => {
            const showSep = i === 0 || !sameDay(displayed[i - 1].created_at, msg.created_at);
            return (
              <Fragment key={msg.id}>
                {showSep && msg.created_at && (
                  <div className="flex justify-center py-1.5">
                    <span className="px-2.5 py-0.5 rounded-full bg-surface-inset text-[11px] font-medium text-ink-muted">
                      {formatDayLabel(msg.created_at)}
                    </span>
                  </div>
                )}
                <MessageBubble message={msg} onReply={onReplyToMessage} messageIndex={messageIndex}
                  highlighted={highlighted === msg.id} onOpenOriginal={openOriginal} onOpenImage={setImageId} />
              </Fragment>
            );
          })}
          {/* Scroll anchor for auto-scroll to bottom */}
          <div ref={messagesEndRef} />
        </>
      )}
    </div>
  );
}

// Message Bubble Sub-component
interface MessageBubbleProps {
  message: Message;
  onReply?: (message: Message) => void;
  messageIndex: Map<string, Message>;
  highlighted: boolean;
  onOpenOriginal: (id: string) => void;
  onOpenImage: (id: string) => void;
}

const MessageBubble = memo(function MessageBubble({ message, onReply, messageIndex, highlighted, onOpenOriginal, onOpenImage }: MessageBubbleProps) {
  const isOutbound = message.direction === 'outbound';
  const isMedia = ['image', 'video', 'audio'].includes(message.message_type);
  const isInbound = message.direction === 'inbound';

  // Find the quoted message from allMessages or use reply_to_message
  const quotedMessage = (message.reply_to_message_id && messageIndex.get(message.reply_to_message_id)) || message.reply_to_message;
  const quotedImage = quotedMessage?.message_type === 'image';

  return (
    <div data-message-id={message.id} className={clsx('flex group rounded-xl', highlighted && 'ring-2 ring-accent ring-offset-2', isOutbound ? 'justify-end' : 'justify-start')}>
      {/* Reply button - appears on left for inbound messages */}
      {isInbound && onReply && (
        <button
          onClick={() => onReply(message)}
          className="self-center mr-2 p-2.5 text-ink-faint hover:text-accent hover:bg-surface-subtle active:bg-surface-inset rounded-full opacity-100 sm:opacity-0 sm:group-hover:opacity-100 transition-all"
          title="Reply to this message"
        >
          <Reply className="w-4 h-4" />
        </button>
      )}

      {/* max-w lives on this wrapper (not the bubble) so the failure-reason
          line below a failed bubble wraps at the same width as the bubble */}
      <div className="relative max-w-[80%] sm:max-w-md">
        <div
          className={clsx(
            'rounded-2xl overflow-hidden break-words',
            isOutbound
              ? 'bg-primary-100 text-ink rounded-br-md'
              : 'bg-surface text-ink rounded-bl-md shadow-card border border-hairline',
            !isMedia && 'px-4 py-2.5'
          )}
        >
        {/* Quoted message preview (when this is a reply) */}
        {quotedMessage && (
          <div
            className={clsx(
              'flex gap-3 items-center text-xs px-3 py-2 mb-2 rounded-lg border-l-2',
              isOutbound
                ? 'bg-white/60 border-primary-300 text-ink-muted'
                : 'bg-surface-subtle border-hairline text-ink-muted'
            )}
          >
            {quotedImage && <MessageImage key={quotedMessage.id} id={quotedMessage.id} compact onOpen={onOpenImage} />}
            <button type="button" onClick={() => onOpenOriginal(quotedMessage.id)} className="text-left min-w-0" aria-label="View original message">
            <p className="font-medium text-[10px] uppercase tracking-wide mb-0.5">
              {quotedMessage.direction === 'inbound' ? 'Customer' : 'You'}
            </p>
            <p className="line-clamp-2 break-words">
              {quotedImage && (!quotedMessage.content || /^\[image\]$/i.test(quotedMessage.content)) ? 'Photo' : (quotedMessage.content || '[Media]')}
            </p>
            <span className="text-[10px] text-accent">View original message</span>
            </button>
          </div>
        )}

        {/* Image Message */}
        {message.message_type === 'image' && message.media_url ? (
          <div className="p-1.5">
            <MessageImage key={message.id} id={message.id} onOpen={onOpenImage} />
            {/* Only show caption if it's a real caption */}
            {message.content &&
              !message.content.startsWith('[IMAGE]') &&
              !message.content.startsWith('[Image]') &&
              message.content !== '[Image]' && (
                <p className="text-sm leading-relaxed px-2 py-1.5 mt-1 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{message.content}</p>
              )}
          </div>
        ) : message.message_type === 'video' && message.media_url ? (
          <div className="p-1">
            <video
              src={getMediaUrl(message.id)}
              controls
              className="w-64 max-w-full max-h-72 rounded-lg"
              preload="metadata"
            >
              Your browser does not support video playback.
            </video>
            {message.content && message.content !== '[Video message]' && (
              <p className="text-sm leading-relaxed px-2 py-1 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{message.content}</p>
            )}
          </div>
        ) : message.message_type === 'audio' && message.media_url ? (
          <div className="p-2">
            <audio
              src={getMediaUrl(message.id)}
              controls
              className="w-48 max-w-full"
              preload="metadata"
            >
              Your browser does not support audio playback.
            </audio>
          </div>
        ) : (
          <p className="text-sm leading-relaxed whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{message.content || ''}</p>
        )}

        {/* Timestamp */}
        <div
          className={clsx(
            'flex flex-wrap items-center gap-x-1.5 gap-y-1 mt-1.5',
            isOutbound ? 'justify-end' : 'justify-start',
            isMedia && 'px-4 pb-2'
          )}
        >
          {isOutbound && <MessageLinkStatus tracking={message.link_tracking} />}
          <span className="text-xs text-ink-faint">
            {message.created_at
              ? new Date(message.created_at).toLocaleTimeString([], {
                  hour: '2-digit',
                  minute: '2-digit',
                })
              : ''}
          </span>
          {isOutbound && (
            <MessageStatusTicks
              deliveryStatus={message.delivery_status}
              failureReason={message.failure_reason}
            />
          )}
        </div>
        </div>

        {/* Failure reason - quiet line under a failed bubble, timestamp-sized */}
        {isOutbound && message.delivery_status === 'failed' && (
          <p
            className="mt-1 px-1 text-xs text-status-urgent/80 text-right break-words"
            title={message.failure_reason || 'Not delivered'}
          >
            {message.failure_reason || 'Not delivered'}
          </p>
        )}

        {/* Customer reaction emoji - shown on outbound messages */}
        {isOutbound && message.customer_reaction_emoji && (
          <div
            className="absolute -bottom-2.5 right-2 bg-surface rounded-full px-1.5 py-0.5 shadow-card border border-hairline text-sm"
            title={message.customer_reaction_at ? `Reacted ${new Date(message.customer_reaction_at).toLocaleString()}` : 'Customer reaction'}
          >
            {message.customer_reaction_emoji}
          </div>
        )}
      </div>

      {/* Reply button - appears on right for outbound messages */}
      {isOutbound && onReply && (
        <button
          onClick={() => onReply(message)}
          className="self-center ml-2 p-2.5 text-ink-faint hover:text-accent hover:bg-surface-subtle active:bg-surface-inset rounded-full opacity-100 sm:opacity-0 sm:group-hover:opacity-100 transition-all"
          title="Reply to this message"
        >
          <Reply className="w-4 h-4" />
        </button>
      )}
    </div>
  );
});

export default memo(MessageList);
