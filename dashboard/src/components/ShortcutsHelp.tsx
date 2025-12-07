/**
 * CarbonCraft - Keyboard Shortcuts Help Modal
 *
 * Displays all available keyboard shortcuts organized by category.
 */

import { memo, useEffect, useCallback } from 'react';
import { X, Keyboard, Navigation, Zap, Filter, Layout } from 'lucide-react';
import {
  getShortcutsByCategory,
  formatShortcut,
  type ShortcutDefinition,
} from '../hooks/useKeyboardShortcuts';

interface ShortcutsHelpProps {
  isOpen: boolean;
  onClose: () => void;
}

const categoryIcons: Record<string, React.ReactNode> = {
  navigation: <Navigation className="w-4 h-4" />,
  actions: <Zap className="w-4 h-4" />,
  filters: <Filter className="w-4 h-4" />,
  ui: <Layout className="w-4 h-4" />,
};

const categoryLabels: Record<string, string> = {
  navigation: 'Navigation',
  actions: 'Actions',
  filters: 'Quick Filters',
  ui: 'User Interface',
};

function ShortcutItem({ shortcut }: { shortcut: ShortcutDefinition }) {
  return (
    <div className="flex items-center justify-between py-1.5">
      <span className="text-sm text-gray-600">{shortcut.description}</span>
      <kbd className="px-2 py-1 text-xs font-mono bg-gray-100 border border-gray-200 rounded shadow-sm">
        {formatShortcut(shortcut)}
      </kbd>
    </div>
  );
}

function ShortcutsHelp({ isOpen, onClose }: ShortcutsHelpProps) {
  const shortcuts = getShortcutsByCategory();

  // Handle escape key
  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    },
    [onClose]
  );

  useEffect(() => {
    if (isOpen) {
      document.addEventListener('keydown', handleKeyDown);
      return () => {
        document.removeEventListener('keydown', handleKeyDown);
      };
    }
  }, [isOpen, handleKeyDown]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/50 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Modal */}
      <div className="relative bg-white rounded-xl shadow-2xl max-w-2xl w-full mx-4 max-h-[80vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200 bg-gray-50">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-primary-100 rounded-lg">
              <Keyboard className="w-5 h-5 text-primary-600" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-gray-900">
                Keyboard Shortcuts
              </h2>
              <p className="text-sm text-gray-500">
                Speed up your workflow with these shortcuts
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto max-h-[60vh]">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {Object.entries(shortcuts).map(([category, categoryShortcuts]) => (
              <div key={category} className="space-y-2">
                <div className="flex items-center gap-2 pb-2 border-b border-gray-100">
                  <span className="text-primary-600">
                    {categoryIcons[category]}
                  </span>
                  <h3 className="text-sm font-medium text-gray-900">
                    {categoryLabels[category]}
                  </h3>
                </div>
                <div className="space-y-1">
                  {categoryShortcuts.map((shortcut, index) => (
                    <ShortcutItem key={index} shortcut={shortcut} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-200 bg-gray-50">
          <p className="text-xs text-gray-500 text-center">
            Press <kbd className="px-1.5 py-0.5 font-mono bg-gray-200 rounded">?</kbd> anytime to show this help
          </p>
        </div>
      </div>
    </div>
  );
}

export default memo(ShortcutsHelp);
