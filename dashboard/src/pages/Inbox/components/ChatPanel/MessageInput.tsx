/**
 * CarbonCraft Inbox - Message Input Component
 *
 * Message composer with:
 * - Text input with auto-resize
 * - File upload support
 * - AI suggestions
 * - Send button with keyboard shortcut support
 */

import { memo, useRef, useCallback, useEffect } from 'react';
import type { RefObject, ChangeEvent } from 'react';
import { Send, Paperclip, Sparkles, X, Loader2, Reply } from 'lucide-react';
import clsx from 'clsx';
import type { Message } from '../../types';

interface MessageInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onFileSelect: (event: ChangeEvent<HTMLInputElement>) => void;
  onGetAISuggestions: () => void;
  aiSuggestions: string[];
  showSuggestions: boolean;
  onSelectSuggestion: (suggestion: string) => void;
  onDismissSuggestions: () => void;
  isSending: boolean;
  isUploading: boolean;
  isGettingSuggestions: boolean;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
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
  textareaRef,
  replyToMessage,
  onCancelReply,
}: MessageInputProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const internalTextareaRef = useRef<HTMLTextAreaElement>(null);
  const activeRef = textareaRef || internalTextareaRef;

  // Auto-resize textarea
  useEffect(() => {
    const textarea = activeRef.current;
    if (textarea) {
      textarea.style.height = 'auto';
      textarea.style.height = `${Math.min(textarea.scrollHeight, 150)}px`;
    }
  }, [value, activeRef]);

  // Handle key press for send
  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
      // Ctrl+Enter or Cmd+Enter to send
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        event.preventDefault();
        if (value.trim() && !isSending) {
          onSend();
        }
      }
    },
    [value, isSending, onSend]
  );

  const handleFileButtonClick = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const isDisabled = isSending || isUploading;

  return (
    <div className="border-t border-gray-200 bg-white">
      {/* Reply Preview Banner */}
      {replyToMessage && (
        <div className="px-3 py-2 border-b border-gray-100 bg-gray-50/50">
          <div className="flex items-center gap-3 px-3 py-2 bg-white rounded-lg border-l-4 border-primary-500">
            <Reply className="w-4 h-4 text-primary-500 flex-shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-xs font-medium text-primary-600 mb-0.5">
                Replying to {replyToMessage.direction === 'inbound' ? 'Customer' : 'your message'}
              </p>
              <p className="text-sm text-gray-600 truncate">
                {replyToMessage.content || '[Media]'}
              </p>
            </div>
            {onCancelReply && (
              <button
                onClick={onCancelReply}
                className="p-1 text-gray-400 hover:text-gray-600 hover:bg-gray-200 rounded transition-colors flex-shrink-0"
                title="Cancel reply"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      )}

      {/* AI Suggestions */}
      {showSuggestions && aiSuggestions.length > 0 && (
        <div className="p-3 border-b border-gray-100 bg-gradient-to-r from-primary-50/50 to-cyan-50/50">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-1.5 text-xs text-gray-500">
              <Sparkles className="w-3.5 h-3.5 text-primary-500" />
              <span>AI Suggestions</span>
            </div>
            <button
              onClick={onDismissSuggestions}
              className="p-1 text-gray-400 hover:text-gray-600 rounded transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {aiSuggestions.map((suggestion, index) => (
              <button
                key={index}
                onClick={() => onSelectSuggestion(suggestion)}
                className="px-3 py-1.5 text-sm rounded-full bg-white border border-gray-200 text-gray-700 hover:bg-gray-50 hover:border-primary-300 transition-colors"
                title={suggestion}
              >
                {suggestion.length > 50 ? `${suggestion.slice(0, 50)}...` : suggestion}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Input Area */}
      <div className="p-3 flex items-end gap-2">
        {/* File Upload */}
        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          accept="image/*,application/pdf,.doc,.docx"
          onChange={onFileSelect}
          disabled={isDisabled}
        />
        <button
          onClick={handleFileButtonClick}
          disabled={isDisabled}
          className={clsx(
            'p-2 rounded-lg transition-colors',
            isDisabled
              ? 'text-gray-300 cursor-not-allowed'
              : 'text-gray-500 hover:text-gray-700 hover:bg-gray-100'
          )}
          title="Attach file"
        >
          {isUploading ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Paperclip className="w-5 h-5" />
          )}
        </button>

        {/* AI Suggestions Button */}
        <button
          onClick={onGetAISuggestions}
          disabled={isDisabled || isGettingSuggestions}
          className={clsx(
            'p-2 rounded-lg transition-colors',
            isDisabled || isGettingSuggestions
              ? 'text-gray-300 cursor-not-allowed'
              : 'text-primary-500 hover:text-primary-700 hover:bg-primary-50'
          )}
          title="Get AI suggestions"
        >
          {isGettingSuggestions ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Sparkles className="w-5 h-5" />
          )}
        </button>

        {/* Text Input */}
        <div className="flex-1 relative">
          <textarea
            ref={activeRef as RefObject<HTMLTextAreaElement>}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a message... (Ctrl+Enter to send)"
            disabled={isDisabled}
            rows={1}
            className={clsx(
              'w-full px-4 py-2.5 rounded-2xl border resize-none text-base',
              'focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent',
              isDisabled
                ? 'bg-gray-50 border-gray-200 text-gray-400'
                : 'bg-gray-50 border-gray-200 text-gray-900'
            )}
          />
        </div>

        {/* Send Button */}
        <button
          onClick={onSend}
          disabled={isDisabled || !value.trim()}
          className={clsx(
            'p-2.5 rounded-full transition-colors',
            isDisabled || !value.trim()
              ? 'bg-gray-100 text-gray-400 cursor-not-allowed'
              : 'bg-primary-600 text-white hover:bg-primary-700'
          )}
          title="Send message (Ctrl+Enter)"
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
