/**
 * CarbonCraft Inbox - Message Input
 *
 * Message input area with:
 * - File attachment button
 * - Text input
 * - Emoji picker
 * - Send button
 */

import { memo, useRef, useState, useCallback, useMemo } from 'react';
import { Paperclip, Smile, Send, Loader2, X, Reply } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { QUICK_EMOJIS } from '../../../types';
import type { Message, Conversation } from '../../../types';
import { useQuickRepliesByCategory } from '../../../../../hooks/useQuickReplies';
import { useIsMobile } from '../../../../../hooks/useMediaQuery';

interface MessageInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onFileSelect: (event: React.ChangeEvent<HTMLInputElement>) => void;
  isSending: boolean;
  isUploading: boolean;
  replyToMessage?: Message | null;
  onCancelReply?: () => void;
  conversation: Conversation;
}

function MessageInput({
  value,
  onChange,
  onSend,
  onFileSelect,
  isSending,
  isUploading,
  replyToMessage,
  onCancelReply,
  conversation,
}: MessageInputProps) {
  const isMobile = useIsMobile();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [showSlashMenu, setShowSlashMenu] = useState(false);
  const [slashQuery, setSlashQuery] = useState('');
  const [slashSelectedIndex, setSlashSelectedIndex] = useState(0);

  const { data: quickRepliesData, isLoading: isLoadingReplies } = useQuickRepliesByCategory();

  const filteredReplies = useMemo(() => {
    if (!quickRepliesData?.categories || !showSlashMenu) return [];
    const allReplies: Array<{ text: string; category: string }> = [];
    for (const [category, replies] of Object.entries(quickRepliesData.categories)) {
      for (const reply of replies) {
        allReplies.push({ text: reply.text, category });
      }
    }
    if (!slashQuery) return allReplies.slice(0, 8);
    const query = slashQuery.toLowerCase();
    return allReplies
      .filter(r => r.text.toLowerCase().includes(query) || r.category.toLowerCase().includes(query))
      .slice(0, 8);
  }, [quickRepliesData, showSlashMenu, slashQuery]);

  const handleInputChange = useCallback((e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const newValue = e.target.value;
    onChange(newValue);

    if (newValue.startsWith('/')) {
      setShowSlashMenu(true);
      setSlashQuery(newValue.slice(1));
      setSlashSelectedIndex(0);
    } else {
      setShowSlashMenu(false);
      setSlashQuery('');
    }
  }, [onChange]);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (showSlashMenu && filteredReplies.length > 0) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          setSlashSelectedIndex(prev => Math.min(prev + 1, filteredReplies.length - 1));
          return;
        }
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          setSlashSelectedIndex(prev => Math.max(prev - 1, 0));
          return;
        }
        if (e.key === 'Enter') {
          e.preventDefault();
          const selected = filteredReplies[slashSelectedIndex];
          if (selected) {
            onChange(selected.text);
            setShowSlashMenu(false);
            setSlashQuery('');
          }
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          setShowSlashMenu(false);
          setSlashQuery('');
          return;
        }
      }

      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        onSend();
      }
      // Shift+Enter allows newline in textarea (default behavior, no preventDefault)
    },
    [onSend, showSlashMenu, filteredReplies, slashSelectedIndex, onChange]
  );

  const handleAttachClick = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleEmojiClick = useCallback(
    (emoji: string) => {
      onChange(value + emoji);
    },
    [onChange, value]
  );

  return (
    <div className="p-3 sm:p-4 bg-white border-t border-gray-200 pb-safe">
      {/* Outbound-identity guardrail: which brand/number this reply sends from */}
      {conversation.brand && (
        <div className="flex items-center gap-1.5 mb-2 px-1 text-xs text-ink-muted">
          <span>Replying as</span>
          <span className="inline-flex items-center gap-1 font-medium" style={{ color: conversation.brand.color }}>
            <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: conversation.brand.color }} />
            {conversation.brand.name}
          </span>
          {conversation.channel_display_number && (
            <span className="text-ink-faint">· {conversation.channel_display_number}</span>
          )}
        </div>
      )}

      {/* Reply preview banner */}
      {replyToMessage && (
        <div className="flex items-start gap-2 sm:gap-3 mb-3 px-2 sm:px-3 py-2 bg-gray-50 rounded-lg border-l-4 border-primary-500 max-w-full overflow-hidden">
          <Reply className="w-4 h-4 text-primary-500 flex-shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-primary-600 mb-0.5">
              Replying to {replyToMessage.direction === 'inbound' ? 'Customer' : 'your message'}
            </p>
            <p className="text-sm text-gray-600 line-clamp-2 break-words whitespace-pre-wrap">
              {replyToMessage.content || '[Media]'}
            </p>
          </div>
          {onCancelReply && (
            <button
              onClick={onCancelReply}
              className="p-1.5 text-gray-400 hover:text-gray-600 hover:bg-gray-200 active:bg-gray-300 rounded transition-colors flex-shrink-0"
              title="Cancel reply"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      )}

      {/* Hidden file input */}
      <input
        type="file"
        ref={fileInputRef}
        onChange={onFileSelect}
        className="hidden"
        accept="image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.mp3,.ogg,.aac,.mp4,.3gp"
      />

      <div className="flex items-end gap-1.5 sm:gap-2">
        {/* Attachment Button */}
        <button
          onClick={handleAttachClick}
          disabled={isUploading}
          className="p-2.5 sm:p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors disabled:opacity-50 flex-shrink-0"
          title="Attach file"
        >
          {isUploading ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Paperclip className="w-5 h-5" />
          )}
        </button>

        {/* Text Input with Emoji */}
        <div className="flex-1 relative min-w-0">
          {/* Slash command quick replies dropdown */}
          {showSlashMenu && (
            <div className="absolute bottom-full left-0 right-0 mb-1 bg-white border border-gray-200 rounded-lg shadow-lg max-h-64 overflow-y-auto z-50">
              <div className="px-3 py-2 border-b border-gray-100">
                <span className="text-xs font-medium text-gray-500">Quick Replies</span>
                {slashQuery && <span className="text-xs text-gray-400 ml-2">matching &ldquo;{slashQuery}&rdquo;</span>}
              </div>
              {isLoadingReplies ? (
                <div className="px-3 py-4 text-sm text-gray-400 text-center flex items-center justify-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Loading...
                </div>
              ) : filteredReplies.length > 0 ? (
                filteredReplies.map((reply, index) => (
                  <button
                    key={`${reply.category}-${index}`}
                    className={`w-full text-left px-3 py-2 text-sm hover:bg-gray-50 transition-colors ${
                      index === slashSelectedIndex ? 'bg-primary-50 text-primary-900' : 'text-gray-700'
                    }`}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      onChange(reply.text);
                      setShowSlashMenu(false);
                      setSlashQuery('');
                    }}
                    onMouseEnter={() => setSlashSelectedIndex(index)}
                  >
                    <span className="block truncate">{reply.text}</span>
                    <span className="text-xs text-gray-400">{reply.category}</span>
                  </button>
                ))
              ) : (
                <div className="px-3 py-3 text-sm text-gray-400 text-center">
                  No matching quick replies
                </div>
              )}
            </div>
          )}

          <textarea
            value={value}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            placeholder="Type a message... (Shift+Enter for new line)"
            rows={1}
            className="w-full px-3 sm:px-4 py-2.5 sm:py-2 border border-gray-200 rounded-xl sm:rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent text-base pr-2 sm:pr-24 resize-none overflow-hidden"
            style={{ maxHeight: '120px', overflowY: value.split('\n').length > 4 ? 'auto' : 'hidden', height: 'auto', minHeight: '40px' }}
            ref={(el) => {
              if (el) {
                el.style.height = 'auto';
                el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
              }
            }}
          />

          {/* Desktop-only inline icons */}
          <div className="hidden sm:flex absolute right-2 top-1/2 -translate-y-1/2 items-center gap-1">
            {/* Emoji Picker */}
            <Popover className="relative">
              <PopoverButton className="p-1.5 text-gray-400 hover:text-gray-600 transition-colors focus:outline-none">
                <Smile className="w-5 h-5" />
              </PopoverButton>
              <PopoverPanel
                anchor="top end"
                className="z-50 bg-white rounded-lg shadow-lg border border-gray-200 p-3 w-[calc(100vw-2rem)] sm:w-72"
              >
                <div className="grid grid-cols-8 gap-1">
                  {QUICK_EMOJIS.map((emoji) => (
                    <button
                      key={emoji}
                      onClick={() => handleEmojiClick(emoji)}
                      className="w-10 h-10 flex items-center justify-center text-xl hover:bg-gray-100 active:bg-gray-200 rounded transition-colors"
                    >
                      {emoji}
                    </button>
                  ))}
                </div>
              </PopoverPanel>
            </Popover>

          </div>
        </div>

        {/* Send Button */}
        <button
          onClick={onSend}
          disabled={isSending || !value.trim()}
          className="p-2.5 bg-primary-600 text-white rounded-xl sm:rounded-lg hover:bg-primary-700 active:bg-primary-800 transition-colors disabled:opacity-50 disabled:bg-gray-300 flex-shrink-0"
        >
          {isSending ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Send className="w-5 h-5" />
          )}
        </button>
      </div>

    </div>
  );
}

export default memo(MessageInput);
