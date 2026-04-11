/**
 * CarbonCraft Inbox - Message Input
 *
 * Message input area with:
 * - File attachment button
 * - Text input
 * - Emoji picker
 * - AI suggestions
 * - Send button
 */

import { memo, useRef, useState, useCallback, useMemo } from 'react';
import { Paperclip, Smile, Sparkles, Send, Loader2, Bot, MessageSquare, X, Reply } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { QUICK_EMOJIS } from '../../../types';
import type { Message } from '../../../types';
import { useQuickRepliesByCategory } from '../../../../../hooks/useQuickReplies';
import { useIsMobile } from '../../../../../hooks/useMediaQuery';

interface MessageInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onFileSelect: (event: React.ChangeEvent<HTMLInputElement>) => void;
  onGetAISuggestions: () => void;
  aiSuggestions: string[];
  showSuggestions: boolean;
  onSelectSuggestion: (suggestion: string) => void;
  onDismissSuggestions: () => void;
  isSending: boolean;
  isUploading: boolean;
  isGettingSuggestions: boolean;
  replyToMessage?: Message | null;
  onCancelReply?: () => void;
}

function MessageInput({
  value,
  onChange,
  onSend,
  onFileSelect,
  onGetAISuggestions,
  aiSuggestions,
  showSuggestions,
  onSelectSuggestion,
  onDismissSuggestions,
  isSending,
  isUploading,
  isGettingSuggestions,
  replyToMessage,
  onCancelReply,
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

  const handleInputChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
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
    (e: React.KeyboardEvent<HTMLInputElement>) => {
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

      if (e.key === 'Enter') {
        e.preventDefault();
        onSend();
      }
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

        {/* AI Suggestions Button - Mobile */}
        <button
          onClick={onGetAISuggestions}
          disabled={isGettingSuggestions}
          className="p-2.5 sm:hidden text-cyan-500 hover:text-cyan-600 active:bg-cyan-50 rounded-lg transition-colors disabled:opacity-50 flex-shrink-0"
          title="AI Suggest"
        >
          {isGettingSuggestions ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Sparkles className="w-5 h-5" />
          )}
        </button>

        {/* Text Input with Emoji and AI Suggestions */}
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

          <input
            type="text"
            value={value}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            placeholder="Type a message..."
            className="w-full px-3 sm:px-4 py-2.5 sm:py-2 border border-gray-200 rounded-xl sm:rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent text-base pr-2 sm:pr-24"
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

            {/* AI Suggestions - Desktop */}
            <Popover className="relative">
              <PopoverButton
                onClick={onGetAISuggestions}
                disabled={isGettingSuggestions}
                className="p-1.5 text-cyan-500 hover:text-cyan-600 transition-colors focus:outline-none disabled:opacity-50"
                title="AI Suggest"
              >
                {isGettingSuggestions ? (
                  <Loader2 className="w-5 h-5 animate-spin" />
                ) : (
                  <Sparkles className="w-5 h-5" />
                )}
              </PopoverButton>
              {showSuggestions && aiSuggestions.length > 0 && (
                <PopoverPanel
                  static
                  anchor="top end"
                  className="z-50 bg-white rounded-lg shadow-xl border border-gray-200 p-2 w-[calc(100vw-2rem)] sm:w-80 mb-2"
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
                        onClick={() => onSelectSuggestion(suggestion)}
                        className="w-full text-left px-3 py-2 text-sm text-gray-700 hover:bg-cyan-50 hover:text-cyan-700 rounded-lg transition-colors border border-transparent hover:border-cyan-200"
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                  <div className="mt-2 pt-2 border-t border-gray-100">
                    <button
                      onClick={onDismissSuggestions}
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

      {/* AI Suggestions Popup - Mobile (shows above input) */}
      {showSuggestions && aiSuggestions.length > 0 && (
        <div className="sm:hidden mt-2 bg-gray-50 rounded-lg p-2 border border-gray-200">
          <div className="mb-2 px-2 flex items-center justify-between">
            <p className="text-xs font-medium text-gray-500 flex items-center gap-1">
              <Sparkles className="w-3 h-3" />
              AI Suggestions
            </p>
            <button
              onClick={onDismissSuggestions}
              className="text-xs text-gray-400 hover:text-gray-600 p-1"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="space-y-1 max-h-32 overflow-y-auto">
            {aiSuggestions.map((suggestion, index) => (
              <button
                key={index}
                onClick={() => onSelectSuggestion(suggestion)}
                className="w-full text-left px-3 py-2 text-sm text-gray-700 bg-white hover:bg-cyan-50 active:bg-cyan-100 rounded-lg transition-colors border border-gray-100"
              >
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Bottom info row - Desktop only */}
      <div className="hidden sm:flex items-center justify-between mt-2">
        <p className="text-xs text-gray-400 flex items-center gap-1">
          <Bot className="w-3 h-3" />
          AI will respond automatically. Type to override.
        </p>
        <div className="flex items-center gap-1 text-xs">
          <span className="text-gray-400">Channel:</span>
          <span className="flex items-center gap-1 px-2 py-1 bg-green-50 text-green-700 rounded">
            <MessageSquare className="w-3 h-3" />
            WhatsApp
          </span>
        </div>
      </div>
    </div>
  );
}

export default memo(MessageInput);
