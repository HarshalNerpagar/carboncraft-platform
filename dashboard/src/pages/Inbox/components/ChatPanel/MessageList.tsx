/**
 * CarbonCraft Inbox - Message List
 *
 * Displays the list of messages with virtualization.
 */

import { memo, useRef, useEffect } from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';
import { Loader2, Bot } from 'lucide-react';
import clsx from 'clsx';
import type { Message } from '../../types';
import { getMediaUrl } from '../../../../services/api';

interface MessageListProps {
  messages: Message[];
  isLoading: boolean;
  isUploadPending: boolean;
}

// Base message height estimate
const ESTIMATE_SIZE = 80;

function MessageList({ messages, isLoading, isUploadPending }: MessageListProps) {
  const parentRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Virtual list configuration
  const virtualizer = useVirtualizer({
    count: messages.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ESTIMATE_SIZE,
    overscan: 10,
  });

  // Auto-scroll to bottom when messages change
  useEffect(() => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages]);

  return (
    <div ref={parentRef} className="flex-1 overflow-y-auto p-4 space-y-4 relative">
      {/* Upload Progress Overlay */}
      {isUploadPending && (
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

      {isLoading ? (
        <div className="flex items-center justify-center h-full">
          <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
        </div>
      ) : messages.length === 0 ? (
        <div className="flex items-center justify-center h-full text-gray-500">
          No messages yet
        </div>
      ) : (
        <>
          {messages.map((msg) => (
            <MessageBubble key={msg.id} message={msg} />
          ))}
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
}

const MessageBubble = memo(function MessageBubble({ message }: MessageBubbleProps) {
  const isOutbound = message.direction === 'outbound';
  const isMedia = ['image', 'video', 'audio'].includes(message.message_type);

  return (
    <div className={clsx('flex', isOutbound ? 'justify-end' : 'justify-start')}>
      <div
        className={clsx(
          'max-w-md rounded-2xl overflow-hidden',
          isOutbound
            ? 'bg-primary-600 text-white rounded-br-md'
            : 'bg-white text-gray-900 rounded-bl-md shadow-sm border border-gray-100',
          !isMedia && 'px-4 py-2.5'
        )}
      >
        {/* Image Message */}
        {message.message_type === 'image' && message.media_url ? (
          <div className="p-1.5">
            <img
              src={getMediaUrl(message.id)}
              alt="Image"
              className="w-56 h-auto max-h-72 object-cover rounded-xl cursor-pointer hover:opacity-90 transition-opacity shadow-sm"
              onClick={() => window.open(getMediaUrl(message.id), '_blank')}
              loading="lazy"
            />
            {/* Only show caption if it's a real caption */}
            {message.content &&
              !message.content.startsWith('[IMAGE]') &&
              !message.content.startsWith('[Image]') &&
              message.content !== '[Image]' && (
                <p className="text-sm leading-relaxed px-2 py-1.5 mt-1">{message.content}</p>
              )}
          </div>
        ) : message.message_type === 'video' && message.media_url ? (
          <div className="p-1">
            <video
              src={getMediaUrl(message.id)}
              controls
              className="w-64 max-h-72 rounded-lg"
              preload="metadata"
            >
              Your browser does not support video playback.
            </video>
            {message.content && message.content !== '[Video message]' && (
              <p className="text-sm leading-relaxed px-2 py-1">{message.content}</p>
            )}
          </div>
        ) : message.message_type === 'audio' && message.media_url ? (
          <div className="p-2">
            <audio
              src={getMediaUrl(message.id)}
              controls
              className="w-48"
              preload="metadata"
            >
              Your browser does not support audio playback.
            </audio>
          </div>
        ) : (
          <p className="text-sm leading-relaxed">{message.content || ''}</p>
        )}

        {/* Timestamp and AI indicator */}
        <div
          className={clsx(
            'flex items-center gap-1.5 mt-1.5',
            isOutbound ? 'justify-end' : 'justify-start',
            isMedia && 'px-4 pb-2'
          )}
        >
          {message.is_ai_generated && isOutbound && <Bot className="w-3 h-3 opacity-70" />}
          <span
            className={clsx(
              'text-xs',
              isOutbound ? 'text-primary-200' : 'text-gray-400'
            )}
          >
            {message.created_at
              ? new Date(message.created_at).toLocaleTimeString([], {
                  hour: '2-digit',
                  minute: '2-digit',
                })
              : ''}
          </span>
        </div>
      </div>
    </div>
  );
});

export default memo(MessageList);
