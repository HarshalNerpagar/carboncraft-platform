/**
 * CarbonCraft Inbox - AI Settings Component
 *
 * Toggle for AI auto-reply functionality.
 */

import { memo, useCallback } from 'react';
import clsx from 'clsx';
import { useToggleConversationAI } from '../../../../hooks/useApi';

interface AISettingsProps {
  conversationId: string;
  aiEnabled: boolean;
}

function AISettings({ conversationId, aiEnabled }: AISettingsProps) {
  const toggleAIMutation = useToggleConversationAI();

  const handleToggleAI = useCallback(async () => {
    try {
      await toggleAIMutation.mutateAsync({
        id: conversationId,
        aiEnabled: !aiEnabled,
      });
    } catch (error) {
      console.error('Failed to toggle AI:', error);
    }
  }, [conversationId, aiEnabled, toggleAIMutation]);

  return (
    <div>
      <label className="text-xs text-gray-500 uppercase tracking-wide mb-2 block">
        AI Settings
      </label>
      <div className="flex items-center justify-between">
        <span className="text-sm text-gray-700">AI Auto-Reply</span>
        <button
          onClick={handleToggleAI}
          disabled={toggleAIMutation.isPending}
          className={clsx(
            'relative w-10 h-5 rounded-full transition-colors disabled:opacity-50',
            aiEnabled ? 'bg-primary-600' : 'bg-gray-300'
          )}
        >
          <span
            className={clsx(
              'absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full transition-transform',
              aiEnabled ? 'translate-x-5' : ''
            )}
          />
        </button>
      </div>
    </div>
  );
}

export default memo(AISettings);
