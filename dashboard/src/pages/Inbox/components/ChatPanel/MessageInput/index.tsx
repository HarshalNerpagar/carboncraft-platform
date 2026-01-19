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

import { memo, useRef, useState, useCallback } from 'react';
import { Paperclip, Smile, Sparkles, Send, Loader2, Bot, MessageSquare, X, Reply } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { QUICK_EMOJIS } from '../../../types';
import type { Message } from '../../../types';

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
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === 'Enter') {
        onSend();
      }
    },
    [onSend]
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
          <input
            type="text"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a message..."
            className="w-full px-3 sm:px-4 py-2.5 sm:py-2 border border-gray-200 rounded-xl sm:rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent text-base sm:pr-24"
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
                className="z-50 bg-white rounded-lg shadow-lg border border-gray-200 p-3 w-72"
              >
                <div className="grid grid-cols-8 gap-1">
                  {QUICK_EMOJIS.map((emoji) => (
                    <button
                      key={emoji}
                      onClick={() => handleEmojiClick(emoji)}
                      className="w-8 h-8 flex items-center justify-center text-xl hover:bg-gray-100 rounded transition-colors"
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
