/**
 * CarbonCraft Inbox - Quick Replies Modal
 *
 * Modal showing categorized quick replies for agents to use.
 */

import { memo, useState } from 'react';
import { X, Loader2, Settings, ChevronRight } from 'lucide-react';
import clsx from 'clsx';
import { Link } from 'react-router-dom';
import { useQuickRepliesByCategory } from '../../../../hooks/useQuickReplies';

interface QuickRepliesModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelect: (text: string) => void;
  showManageLink?: boolean;
}

// Category display names and colors
const CATEGORY_CONFIG: Record<string, { label: string; color: string }> = {
  greeting: { label: 'Greetings', color: 'bg-yellow-50 text-yellow-700 border-yellow-200' },
  pricing: { label: 'Pricing', color: 'bg-green-50 text-green-700 border-green-200' },
  order: { label: 'Order Process', color: 'bg-purple-50 text-purple-700 border-purple-200' },
  delivery: { label: 'Delivery', color: 'bg-orange-50 text-orange-700 border-orange-200' },
  design: { label: 'Design & Custom', color: 'bg-pink-50 text-pink-700 border-pink-200' },
  nfc: { label: 'NFC & Features', color: 'bg-cyan-50 text-cyan-700 border-cyan-200' },
  safety: { label: 'Trust & Safety', color: 'bg-blue-50 text-blue-700 border-blue-200' },
  default: { label: 'General', color: 'bg-gray-50 text-gray-700 border-gray-200' },
};

// Category display order
const CATEGORY_ORDER = ['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default'];

function QuickRepliesModal({ isOpen, onClose, onSelect, showManageLink }: QuickRepliesModalProps) {
  const { data, isLoading, error } = useQuickRepliesByCategory();
  const [activeCategory, setActiveCategory] = useState<string | null>(null);

  if (!isOpen) return null;

  // Sort categories by defined order
  const sortedCategories = data?.categories
    ? CATEGORY_ORDER.filter((cat) => data.categories[cat]?.length > 0)
    : [];

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/50 transition-opacity"
        onClick={onClose}
      />

      {/* Modal */}
      <div className="relative min-h-full flex items-center justify-center p-4">
        <div className="relative bg-white rounded-xl shadow-xl max-w-lg w-full max-h-[80dvh] flex flex-col">
          {/* Header */}
          <div className="flex items-center justify-between p-4 border-b border-gray-200">
            <h3 className="text-lg font-semibold text-gray-900">Quick Replies</h3>
            <div className="flex items-center gap-2">
              {showManageLink && (
                <Link
                  to="/settings#quick-replies"
                  className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1"
                  onClick={onClose}
                >
                  <Settings className="w-4 h-4" />
                  Manage
                </Link>
              )}
              <button
                onClick={onClose}
                className="p-1 text-gray-400 hover:text-gray-600 rounded transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto p-4">
            {isLoading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="w-6 h-6 animate-spin text-primary-600" />
              </div>
            ) : error ? (
              <div className="text-center py-12 text-red-600">
                Failed to load quick replies. Please try again.
              </div>
            ) : sortedCategories.length === 0 ? (
              <div className="text-center py-12 text-gray-500">
                No quick replies available.
                {showManageLink && (
                  <Link
                    to="/settings#quick-replies"
                    className="block mt-2 text-primary-600 hover:underline"
                    onClick={onClose}
                  >
                    Add some in Settings
                  </Link>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                {sortedCategories.map((category) => {
                  const config = CATEGORY_CONFIG[category] || CATEGORY_CONFIG.default;
                  const replies = data!.categories[category] || [];
                  const isExpanded = activeCategory === category;

                  return (
                    <div key={category} className="border border-gray-200 rounded-lg overflow-hidden">
                      {/* Category Header */}
                      <button
                        onClick={() => setActiveCategory(isExpanded ? null : category)}
                        className={clsx(
                          'w-full px-4 py-3 flex items-center justify-between text-left transition-colors',
                          config.color
                        )}
                      >
                        <span className="font-medium">{config.label}</span>
                        <div className="flex items-center gap-2">
                          <span className="text-xs opacity-75">{replies.length} replies</span>
                          <ChevronRight
                            className={clsx(
                              'w-4 h-4 transition-transform',
                              isExpanded && 'rotate-90'
                            )}
                          />
                        </div>
                      </button>

                      {/* Replies */}
                      {isExpanded && (
                        <div className="border-t border-gray-100 divide-y divide-gray-100">
                          {replies.map((reply) => (
                            <button
                              key={reply.id}
                              onClick={() => onSelect(reply.text)}
                              className="w-full px-4 py-3 text-left text-sm text-gray-700 hover:bg-gray-50 transition-colors"
                            >
                              {reply.text}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Footer hint */}
          <div className="p-3 border-t border-gray-200 bg-gray-50 text-center">
            <p className="text-xs text-gray-500">
              Click a reply to insert it into the message composer
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

export default memo(QuickRepliesModal);
