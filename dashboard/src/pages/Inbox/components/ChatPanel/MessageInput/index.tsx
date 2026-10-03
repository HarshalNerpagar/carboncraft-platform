/**
 * CarbonCraft Inbox - Message Input
 *
 * Composer with:
 * - "Replying as <brand>" identity guardrail + 24h-window notice
 * - File attachment, Templates picker, text input, emoji, send
 * - Slash (/) quick-reply menu
 */

import { memo, useRef, useState, useCallback, useMemo } from 'react';
import { Paperclip, Smile, Send, Loader2, X, Reply, FileText, AlertTriangle, LayoutGrid } from 'lucide-react';
import { Popover, PopoverButton, PopoverPanel } from '@headlessui/react';
import { QUICK_EMOJIS } from '../../../types';
import type { Message, Conversation } from '../../../types';
import { useQuickRepliesByCategory } from '../../../../../hooks/useQuickReplies';
import { useIsMobile } from '../../../../../hooks/useMediaQuery';
import BrandLogo from '../../../../../components/BrandLogo';
import { useMiraComposerActivity } from '../../../../../hooks/useMiraComposerActivity';

interface MessageInputProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onFileSelect: (event: React.ChangeEvent<HTMLInputElement>) => void;
  onPaste: (event: React.ClipboardEvent<HTMLTextAreaElement>) => void;
  isSending: boolean;
  isUploading: boolean;
  replyToMessage?: Message | null;
  onCancelReply?: () => void;
  conversation: Conversation;
  onSendCatalogue?: () => void;
  isSendingCatalogue?: boolean;
}

function MessageInput({
  value,
  onChange,
  onSend,
  onFileSelect,
  onPaste,
  isSending,
  isUploading,
  replyToMessage,
  onCancelReply,
  conversation,
  onSendCatalogue,
  isSendingCatalogue,
}: MessageInputProps) {
  const isMobile = useIsMobile();
  const reportActivity = useMiraComposerActivity(conversation.id, conversation.channel === 'whatsapp');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [showSlashMenu, setShowSlashMenu] = useState(false);
  const [slashQuery, setSlashQuery] = useState('');
  const [slashSelectedIndex, setSlashSelectedIndex] = useState(0);

  const { data: quickRepliesData, isLoading: isLoadingReplies } = useQuickRepliesByCategory();

  // Whether the WhatsApp/Instagram 24h free-form window has closed.
  const windowClosed = useMemo(() => {
    const t = conversation.last_customer_message_at;
    if (!t) return false; // no customer message yet — don't warn
    return Date.now() - new Date(t).getTime() > 24 * 60 * 60 * 1000;
  }, [conversation.last_customer_message_at]);

  // The product catalogue carousel is a MetalExpress-on-Instagram capability.
  const showCatalogue =
    conversation.channel === 'instagram' && conversation.brand?.slug === 'metalexpress';

  const replyCategories = quickRepliesData?.categories ?? {};
  const hasReplies = Object.keys(replyCategories).length > 0;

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
    reportActivity(e);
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
  }, [onChange, reportActivity]);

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
            reportActivity(e);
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
    [onSend, showSlashMenu, filteredReplies, slashSelectedIndex, onChange, reportActivity]
  );

  const handleAttachClick = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleEmojiClick = useCallback(
    (emoji: string, e: React.MouseEvent<HTMLButtonElement>) => {
      reportActivity(e);
      onChange(value + emoji);
    },
    [onChange, value, reportActivity]
  );

  return (
    <div className="p-3 sm:p-4 bg-surface border-t border-hairline pb-safe">
      {/* Outbound-identity guardrail: which brand/number this reply sends from */}
      {conversation.brand && (
        <div className="flex items-center gap-1.5 mb-2 px-1 text-xs text-ink-muted">
          <span>Replying as</span>
          <span className="inline-flex items-center gap-1 font-medium" style={{ color: conversation.brand.color }}>
            <BrandLogo slug={conversation.brand.slug} name={conversation.brand.name} color={conversation.brand.color} className="w-4 h-4" />
            {conversation.brand.name}
          </span>
          {conversation.channel_display_number && (
            <span className="text-ink-faint">· {conversation.channel_display_number}</span>
          )}
        </div>
      )}

      {/* Out-of-window notice */}
      {windowClosed && (
        <div className="flex items-start gap-2 mb-2 px-2.5 py-1.5 rounded-lg bg-status-urgent-tint text-status-urgent text-xs">
          <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0 mt-0.5" />
          <span>Outside the 24-hour window — your reply may not be delivered until the customer messages again.</span>
        </div>
      )}

      {/* Reply preview banner */}
      {replyToMessage && (
        <div className="flex items-start gap-2 sm:gap-3 mb-3 px-2 sm:px-3 py-2 bg-surface-subtle rounded-lg border-l-4 border-accent max-w-full overflow-hidden">
          <Reply className="w-4 h-4 text-accent flex-shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-accent mb-0.5">
              Replying to {replyToMessage.direction === 'inbound' ? 'Customer' : 'your message'}
            </p>
            <p className="text-sm text-ink-muted line-clamp-2 break-words whitespace-pre-wrap">
              {replyToMessage.content || '[Media]'}
            </p>
          </div>
          {onCancelReply && (
            <button
              onClick={onCancelReply}
              className="p-1.5 text-ink-faint hover:text-ink hover:bg-surface-inset rounded transition-colors flex-shrink-0"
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
          className="p-2.5 sm:p-2 text-ink-faint hover:text-ink hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors disabled:opacity-50 flex-shrink-0"
          title="Attach file"
        >
          {isUploading ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : (
            <Paperclip className="w-5 h-5" />
          )}
        </button>

        {/* Templates Button */}
        <Popover className="relative flex-shrink-0">
          <PopoverButton
            className="p-2.5 sm:p-2 text-ink-faint hover:text-ink hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors focus:outline-none"
            title="Insert a template"
          >
            <FileText className="w-5 h-5" />
          </PopoverButton>
          <PopoverPanel
            anchor="top start"
            className="z-50 bg-surface rounded-xl shadow-card border border-hairline w-[calc(100vw-2rem)] sm:w-80 max-h-80 overflow-y-auto p-1"
          >
            {({ close }) => (
              <>{
              isLoadingReplies ? (
                <div className="flex items-center justify-center py-6 text-ink-faint">
                  <Loader2 className="w-4 h-4 animate-spin" />
                </div>
              ) : !hasReplies ? (
                <p className="text-sm text-ink-faint text-center py-6">No templates yet</p>
              ) : (
                Object.entries(replyCategories).map(([category, replies]) => (
                  <div key={category} className="mb-1 last:mb-0">
                    <p className="px-2 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                      {category}
                    </p>
                    {replies.map((reply, index) => (
                      <button
                        key={`${category}-${index}`}
                        onClick={e => { reportActivity(e); onChange(reply.text); close(); }}
                        className="w-full text-left px-2 py-2 text-sm text-ink-muted hover:bg-surface-subtle hover:text-ink rounded-lg transition-colors"
                      >
                        <span className="block line-clamp-2">{reply.text}</span>
                      </button>
                    ))}
                  </div>
                ))
              )
              }</>
            )}
          </PopoverPanel>
        </Popover>

        {/* Send Catalogue (MetalExpress · Instagram only) */}
        {showCatalogue && onSendCatalogue && (
          <button
            onClick={onSendCatalogue}
            disabled={isSendingCatalogue || windowClosed}
            className="p-2.5 sm:p-2 text-ink-faint hover:text-ink hover:bg-surface-subtle active:bg-surface-inset rounded-lg transition-colors disabled:opacity-50 flex-shrink-0"
            title={windowClosed ? 'Outside the 24-hour window — wait for the customer to message again' : 'Send the MetalExpress catalogue'}
          >
            {isSendingCatalogue ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : (
              <LayoutGrid className="w-5 h-5" />
            )}
          </button>
        )}

        {/* Text Input with Emoji */}
        <div className="flex-1 relative min-w-0">
          {/* Slash command quick replies dropdown */}
          {showSlashMenu && (
            <div className="absolute bottom-full left-0 right-0 mb-1 bg-surface border border-hairline rounded-lg shadow-card max-h-64 overflow-y-auto z-50">
              <div className="px-3 py-2 border-b border-hairline">
                <span className="text-xs font-medium text-ink-muted">Quick Replies</span>
                {slashQuery && <span className="text-xs text-ink-faint ml-2">matching &ldquo;{slashQuery}&rdquo;</span>}
              </div>
              {isLoadingReplies ? (
                <div className="px-3 py-4 text-sm text-ink-faint text-center flex items-center justify-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Loading...
                </div>
              ) : filteredReplies.length > 0 ? (
                filteredReplies.map((reply, index) => (
                  <button
                    key={`${reply.category}-${index}`}
                    className={`w-full text-left px-3 py-2 text-sm transition-colors ${
                      index === slashSelectedIndex ? 'bg-accent-soft text-accent' : 'text-ink-muted hover:bg-surface-subtle'
                    }`}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      reportActivity(e);
                      onChange(reply.text);
                      setShowSlashMenu(false);
                      setSlashQuery('');
                    }}
                    onMouseEnter={() => setSlashSelectedIndex(index)}
                  >
                    <span className="block truncate">{reply.text}</span>
                    <span className="text-xs text-ink-faint">{reply.category}</span>
                  </button>
                ))
              ) : (
                <div className="px-3 py-3 text-sm text-ink-faint text-center">
                  No matching quick replies
                </div>
              )}
            </div>
          )}

          <textarea
            value={value}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            onPaste={onPaste}
            placeholder={isMobile ? 'Type a message…' : 'Type a message... (Shift+Enter for new line)'}
            rows={1}
            className="w-full px-3 sm:px-4 py-2.5 sm:py-2 border border-hairline rounded-xl sm:rounded-lg focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent text-base pr-2 sm:pr-12 resize-none overflow-hidden text-ink placeholder:text-ink-faint"
            style={{ maxHeight: '120px', overflowY: value.split('\n').length > 4 ? 'auto' : 'hidden', height: 'auto', minHeight: '40px' }}
            ref={(el) => {
              if (el) {
                el.style.height = 'auto';
                el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
              }
            }}
          />

          {/* Desktop-only inline emoji */}
          <div className="hidden sm:flex absolute right-2 top-1/2 -translate-y-1/2 items-center gap-1">
            <Popover className="relative">
              <PopoverButton className="p-1.5 text-ink-faint hover:text-ink transition-colors focus:outline-none">
                <Smile className="w-5 h-5" />
              </PopoverButton>
              <PopoverPanel
                anchor="top end"
                className="z-50 bg-surface rounded-lg shadow-card border border-hairline p-3 w-[calc(100vw-2rem)] sm:w-72"
              >
                <div className="grid grid-cols-8 gap-1">
                  {QUICK_EMOJIS.map((emoji) => (
                    <button
                      key={emoji}
                      onClick={e => handleEmojiClick(emoji, e)}
                      className="w-10 h-10 flex items-center justify-center text-xl hover:bg-surface-subtle active:bg-surface-inset rounded transition-colors"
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
          className="p-2.5 bg-accent text-white rounded-xl sm:rounded-lg hover:bg-accent-strong active:bg-accent-strong transition-colors disabled:opacity-50 disabled:bg-hairline disabled:text-ink-faint flex-shrink-0"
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
