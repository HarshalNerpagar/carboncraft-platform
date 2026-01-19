import { useState, useEffect } from 'react';
import { Bot, Bell, Key, MessageSquare, Clock, Users, Loader2, Tag as TagIcon, Plus, Trash2, RotateCcw, X, Edit3, Check } from 'lucide-react';
import Card from '../components/ui/Card';
import Button from '../components/ui/Button';
import { useSettings, useUpdateAISettings, useToggleAI, useUpdateBusinessHours, useUpdateGreetings, useUpdateLeadScoring } from '../hooks/useSettings';
import { useTags, useCreateTag, useDeleteTag, useRestoreTag } from '../hooks/useTags';
import { useQuickReplies, useCreateQuickReply, useUpdateQuickReply, useDeleteQuickReply, useRestoreQuickReply, useQuickReplyCategories } from '../hooks/useQuickReplies';
import type { Tag, TagCreateRequest, QuickReply, QuickReplyCreateRequest, QuickReplyUpdateRequest } from '../services/api';

// Toggle Switch component
function Toggle({
  enabled,
  onChange,
  disabled = false
}: {
  enabled: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      onClick={() => !disabled && onChange(!enabled)}
      disabled={disabled}
      className={`relative w-11 h-6 rounded-full transition-colors ${
        enabled ? 'bg-primary-600' : 'bg-gray-300'
      } ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
    >
      <span
        className={`absolute top-1 left-1 w-4 h-4 bg-white rounded-full transition-transform ${
          enabled ? 'translate-x-5' : ''
        }`}
      />
    </button>
  );
}

// Color options for tags
const TAG_COLORS = [
  { name: 'gray', bg: 'bg-gray-100', text: 'text-gray-700' },
  { name: 'red', bg: 'bg-red-100', text: 'text-red-700' },
  { name: 'orange', bg: 'bg-orange-100', text: 'text-orange-700' },
  { name: 'yellow', bg: 'bg-yellow-100', text: 'text-yellow-700' },
  { name: 'green', bg: 'bg-green-100', text: 'text-green-700' },
  { name: 'teal', bg: 'bg-teal-100', text: 'text-teal-700' },
  { name: 'cyan', bg: 'bg-cyan-100', text: 'text-cyan-700' },
  { name: 'blue', bg: 'bg-blue-100', text: 'text-blue-700' },
  { name: 'indigo', bg: 'bg-indigo-100', text: 'text-indigo-700' },
  { name: 'purple', bg: 'bg-purple-100', text: 'text-purple-700' },
  { name: 'pink', bg: 'bg-pink-100', text: 'text-pink-700' },
  { name: 'gold', bg: 'bg-amber-100', text: 'text-amber-700' },
];

// Helper to get tag color classes
function getTagColorClasses(color: string) {
  const found = TAG_COLORS.find(c => c.name === color);
  return found || TAG_COLORS[0];
}

export default function Settings() {
  const { data: settings, isLoading, error } = useSettings();
  const updateAI = useUpdateAISettings();
  const toggleAI = useToggleAI();
  const updateBusinessHours = useUpdateBusinessHours();
  const updateGreetings = useUpdateGreetings();
  const updateLeadScoring = useUpdateLeadScoring();

  // Tags management
  const { data: tagsData, isLoading: tagsLoading } = useTags(true); // Include inactive
  const createTag = useCreateTag();
  const deleteTag = useDeleteTag();
  const restoreTag = useRestoreTag();

  // Tag form state
  const [showTagForm, setShowTagForm] = useState(false);
  const [newTag, setNewTag] = useState<TagCreateRequest>({
    name: '',
    label: '',
    emoji: '',
    color: 'gray',
  });

  // Quick Replies management
  const { data: quickRepliesData, isLoading: quickRepliesLoading } = useQuickReplies(undefined, true); // Include inactive
  const { data: categoriesData } = useQuickReplyCategories();
  const createQuickReply = useCreateQuickReply();
  const updateQuickReply = useUpdateQuickReply();
  const deleteQuickReply = useDeleteQuickReply();
  const restoreQuickReply = useRestoreQuickReply();

  // Quick Reply form state
  const [showQuickReplyForm, setShowQuickReplyForm] = useState(false);
  const [newQuickReply, setNewQuickReply] = useState<QuickReplyCreateRequest>({
    text: '',
    category: 'default',
    display_order: 0,
  });
  const [editingQuickReply, setEditingQuickReply] = useState<string | null>(null);
  const [editText, setEditText] = useState('');

  // Local state for form values
  const [localSettings, setLocalSettings] = useState<typeof settings | null>(null);
  const [hasChanges, setHasChanges] = useState(false);

  // Sync local state with fetched settings
  useEffect(() => {
    if (settings) {
      setLocalSettings(settings);
      setHasChanges(false);
    }
  }, [settings]);

  const handleAIToggle = async () => {
    try {
      await toggleAI.mutateAsync();
    } catch (err) {
      console.error('Failed to toggle AI:', err);
    }
  };

  // Tag handlers
  const handleCreateTag = async () => {
    if (!newTag.name || !newTag.label) return;

    try {
      await createTag.mutateAsync(newTag);
      setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
      setShowTagForm(false);
    } catch (err) {
      console.error('Failed to create tag:', err);
    }
  };

  const handleDeleteTag = async (tagId: string) => {
    if (!confirm('Are you sure you want to delete this tag?')) return;

    try {
      await deleteTag.mutateAsync(tagId);
    } catch (err) {
      console.error('Failed to delete tag:', err);
    }
  };

  const handleRestoreTag = async (tagId: string) => {
    try {
      await restoreTag.mutateAsync(tagId);
    } catch (err) {
      console.error('Failed to restore tag:', err);
    }
  };

  const handleSettingChange = (
    category: string,
    key: string,
    value: unknown
  ) => {
    if (!localSettings) return;

    const categoryData = localSettings[category as keyof typeof localSettings];
    if (typeof categoryData !== 'object' || categoryData === null) return;

    setLocalSettings({
      ...localSettings,
      [category]: {
        ...categoryData,
        [key]: value,
      },
    });
    setHasChanges(true);
  };

  const handleSaveChanges = async () => {
    if (!localSettings || !settings) return;

    try {
      // Only update sections that changed
      if (JSON.stringify(localSettings.ai) !== JSON.stringify(settings.ai)) {
        await updateAI.mutateAsync({
          model: localSettings.ai.model,
          temperature: localSettings.ai.temperature,
          max_tokens: localSettings.ai.max_tokens,
          confidence_threshold: localSettings.ai.confidence_threshold,
        });
      }

      if (JSON.stringify(localSettings.business_hours) !== JSON.stringify(settings.business_hours)) {
        await updateBusinessHours.mutateAsync({
          enabled: localSettings.business_hours.enabled,
          start: localSettings.business_hours.start,
          end: localSettings.business_hours.end,
          days: localSettings.business_hours.days,
          after_hours_message: localSettings.business_hours.after_hours_message,
        });
      }

      if (JSON.stringify(localSettings.greetings) !== JSON.stringify(settings.greetings)) {
        await updateGreetings.mutateAsync({
          welcome_enabled: localSettings.greetings.welcome_enabled,
          welcome_message: localSettings.greetings.welcome_message,
          returning_message: localSettings.greetings.returning_message,
        });
      }

      if (JSON.stringify(localSettings.lead_scoring) !== JSON.stringify(settings.lead_scoring)) {
        await updateLeadScoring.mutateAsync({
          enabled: localSettings.lead_scoring.enabled,
          hot_threshold: localSettings.lead_scoring.hot_threshold,
          warm_threshold: localSettings.lead_scoring.warm_threshold,
          decay_enabled: localSettings.lead_scoring.decay_enabled,
          decay_hours: localSettings.lead_scoring.decay_hours,
        });
      }

      setHasChanges(false);
    } catch (err) {
      console.error('Failed to save settings:', err);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-primary-600" />
      </div>
    );
  }

  if (error || !localSettings) {
    return (
      <div className="p-6 max-w-4xl">
        <div className="bg-red-50 border border-red-200 rounded-lg p-4">
          <p className="text-red-700">Failed to load settings. Please try again.</p>
        </div>
      </div>
    );
  }

  const isSaving = updateAI.isPending || updateBusinessHours.isPending ||
                   updateGreetings.isPending || updateLeadScoring.isPending;

  return (
    <div className="p-4 sm:p-6 max-w-4xl">
      {/* Header */}
      <div className="mb-4 sm:mb-6">
        <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Settings</h1>
        <p className="text-sm text-gray-500 mt-0.5 sm:mt-1">Configure your CarbonCraft AI system</p>
      </div>

      <div className="space-y-4 sm:space-y-6">
        {/* AI Settings */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-cyan-100 rounded-lg flex-shrink-0">
              <Bot className="w-5 h-5 sm:w-6 sm:h-6 text-cyan-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">AI Assistant</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Configure AI-powered responses</p>

              <div className="mt-4 space-y-4">
                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Enable AI Responses</p>
                    <p className="text-xs text-gray-500">AI will automatically respond to customer messages</p>
                  </div>
                  <Toggle
                    enabled={localSettings.ai.enabled}
                    onChange={handleAIToggle}
                    disabled={toggleAI.isPending}
                  />
                </div>

                <div className="py-3 border-b border-gray-100">
                  <p className="text-sm font-medium text-gray-900 mb-2">AI Model</p>
                  <select
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                    value={localSettings.ai.model}
                    onChange={(e) => handleSettingChange('ai', 'model', e.target.value)}
                  >
                    <option value="sarvam-m">Sarvam M (Hindi/Hinglish optimized)</option>
                    <option value="claude-sonnet-4-20250514">Claude 4 Sonnet</option>
                    <option value="claude-3-5-sonnet-20241022">Claude 3.5 Sonnet (Fallback)</option>
                  </select>
                </div>

                <div className="py-3 border-b border-gray-100">
                  <p className="text-sm font-medium text-gray-900 mb-2">Temperature: {localSettings.ai.temperature}</p>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.1"
                    value={localSettings.ai.temperature}
                    onChange={(e) => handleSettingChange('ai', 'temperature', parseFloat(e.target.value))}
                    className="w-full"
                  />
                  <div className="flex justify-between text-xs text-gray-400">
                    <span>Precise</span>
                    <span>Creative</span>
                  </div>
                </div>

                <div className="py-3">
                  <p className="text-sm font-medium text-gray-900 mb-2">Max Tokens</p>
                  <input
                    type="number"
                    min="100"
                    max="4096"
                    value={localSettings.ai.max_tokens}
                    onChange={(e) => handleSettingChange('ai', 'max_tokens', parseInt(e.target.value))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                </div>
              </div>
            </div>
          </div>
        </Card>

        {/* Business Hours */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-blue-100 rounded-lg flex-shrink-0">
              <Clock className="w-5 h-5 sm:w-6 sm:h-6 text-blue-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">Business Hours</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Set operating hours for AI responses</p>

              <div className="mt-4 space-y-4">
                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Enable Business Hours</p>
                    <p className="text-xs text-gray-500">Restrict AI responses to business hours</p>
                  </div>
                  <Toggle
                    enabled={localSettings.business_hours.enabled}
                    onChange={(v) => handleSettingChange('business_hours', 'enabled', v)}
                  />
                </div>

                {localSettings.business_hours.enabled && (
                  <>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4 py-3 border-b border-gray-100">
                      <div>
                        <p className="text-sm font-medium text-gray-900 mb-2">Start Time</p>
                        <input
                          type="time"
                          value={localSettings.business_hours.start || '09:00'}
                          onChange={(e) => handleSettingChange('business_hours', 'start', e.target.value)}
                          className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-gray-900 mb-2">End Time</p>
                        <input
                          type="time"
                          value={localSettings.business_hours.end || '21:00'}
                          onChange={(e) => handleSettingChange('business_hours', 'end', e.target.value)}
                          className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        />
                      </div>
                    </div>

                    <div className="py-3">
                      <p className="text-sm font-medium text-gray-900 mb-2">After Hours Message</p>
                      <textarea
                        value={localSettings.business_hours.after_hours_message || ''}
                        onChange={(e) => handleSettingChange('business_hours', 'after_hours_message', e.target.value)}
                        rows={3}
                        className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        placeholder="Message to send outside business hours..."
                      />
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* Lead Scoring */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-orange-100 rounded-lg flex-shrink-0">
              <Users className="w-5 h-5 sm:w-6 sm:h-6 text-orange-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">Lead Scoring</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Configure lead scoring thresholds</p>

              <div className="mt-4 space-y-4">
                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Enable Lead Scoring</p>
                    <p className="text-xs text-gray-500">Automatically score leads based on activity</p>
                  </div>
                  <Toggle
                    enabled={localSettings.lead_scoring.enabled}
                    onChange={(v) => handleSettingChange('lead_scoring', 'enabled', v)}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4 py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900 mb-2">Hot Lead Threshold</p>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={localSettings.lead_scoring.hot_threshold}
                      onChange={(e) => handleSettingChange('lead_scoring', 'hot_threshold', parseInt(e.target.value))}
                      className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-gray-900 mb-2">Warm Lead Threshold</p>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={localSettings.lead_scoring.warm_threshold}
                      onChange={(e) => handleSettingChange('lead_scoring', 'warm_threshold', parseInt(e.target.value))}
                      className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Enable Score Decay</p>
                    <p className="text-xs text-gray-500">Reduce scores for inactive leads</p>
                  </div>
                  <Toggle
                    enabled={localSettings.lead_scoring.decay_enabled}
                    onChange={(v) => handleSettingChange('lead_scoring', 'decay_enabled', v)}
                  />
                </div>

                {localSettings.lead_scoring.decay_enabled && (
                  <div className="py-3">
                    <p className="text-sm font-medium text-gray-900 mb-2">Decay After (hours)</p>
                    <input
                      type="number"
                      min="1"
                      max="168"
                      value={localSettings.lead_scoring.decay_hours}
                      onChange={(e) => handleSettingChange('lead_scoring', 'decay_hours', parseInt(e.target.value))}
                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* Greetings */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-green-100 rounded-lg flex-shrink-0">
              <MessageSquare className="w-5 h-5 sm:w-6 sm:h-6 text-green-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">Greeting Messages</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Customize welcome messages</p>

              <div className="mt-4 space-y-4">
                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Enable Welcome Messages</p>
                    <p className="text-xs text-gray-500">Send automatic greeting to new customers</p>
                  </div>
                  <Toggle
                    enabled={localSettings.greetings.welcome_enabled}
                    onChange={(v) => handleSettingChange('greetings', 'welcome_enabled', v)}
                  />
                </div>

                {localSettings.greetings.welcome_enabled && (
                  <>
                    <div className="py-3 border-b border-gray-100">
                      <p className="text-sm font-medium text-gray-900 mb-2">Welcome Message</p>
                      <textarea
                        value={localSettings.greetings.welcome_message || ''}
                        onChange={(e) => handleSettingChange('greetings', 'welcome_message', e.target.value)}
                        rows={3}
                        className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        placeholder="Welcome message for new customers..."
                      />
                    </div>

                    <div className="py-3">
                      <p className="text-sm font-medium text-gray-900 mb-2">Returning Customer Message</p>
                      <textarea
                        value={localSettings.greetings.returning_message || ''}
                        onChange={(e) => handleSettingChange('greetings', 'returning_message', e.target.value)}
                        rows={3}
                        className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        placeholder="Message for returning customers..."
                      />
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* Conversation Tags */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-indigo-100 rounded-lg flex-shrink-0">
              <TagIcon className="w-5 h-5 sm:w-6 sm:h-6 text-indigo-600" />
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-0">
                <div>
                  <h3 className="text-base sm:text-lg font-medium text-gray-900">Conversation Tags</h3>
                  <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Manage tags for categorizing conversations</p>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setShowTagForm(true)}
                  disabled={showTagForm}
                  className="self-start sm:self-auto"
                >
                  <Plus className="w-4 h-4 mr-1" />
                  Add Tag
                </Button>
              </div>

              {/* Create Tag Form */}
              {showTagForm && (
                <div className="mt-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                  <div className="flex items-center justify-between mb-3">
                    <h4 className="text-sm font-medium text-gray-900">Create New Tag</h4>
                    <button
                      onClick={() => {
                        setShowTagForm(false);
                        setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
                      }}
                      className="text-gray-400 hover:text-gray-600"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs text-gray-600 mb-1">Name (ID)</label>
                      <input
                        type="text"
                        value={newTag.name}
                        onChange={(e) => setNewTag({ ...newTag, name: e.target.value.toLowerCase().replace(/\s+/g, '_') })}
                        placeholder="e.g., premium_customer"
                        className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-gray-600 mb-1">Label</label>
                      <input
                        type="text"
                        value={newTag.label}
                        onChange={(e) => setNewTag({ ...newTag, label: e.target.value })}
                        placeholder="e.g., Premium Customer"
                        className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-gray-600 mb-1">Emoji (optional)</label>
                      <input
                        type="text"
                        value={newTag.emoji || ''}
                        onChange={(e) => setNewTag({ ...newTag, emoji: e.target.value })}
                        placeholder="e.g., 💎"
                        className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        maxLength={4}
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-gray-600 mb-1">Color</label>
                      <select
                        value={newTag.color || 'gray'}
                        onChange={(e) => setNewTag({ ...newTag, color: e.target.value })}
                        className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                      >
                        {TAG_COLORS.map((color) => (
                          <option key={color.name} value={color.name}>
                            {color.name.charAt(0).toUpperCase() + color.name.slice(1)}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div className="mt-3 flex items-center gap-2">
                    <span className="text-xs text-gray-500">Preview:</span>
                    <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${getTagColorClasses(newTag.color || 'gray').bg} ${getTagColorClasses(newTag.color || 'gray').text}`}>
                      {newTag.emoji && <span>{newTag.emoji}</span>}
                      {newTag.label || 'Tag Label'}
                    </span>
                  </div>

                  <div className="mt-4 flex justify-end gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => {
                        setShowTagForm(false);
                        setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
                      }}
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      onClick={handleCreateTag}
                      disabled={!newTag.name || !newTag.label || createTag.isPending}
                    >
                      {createTag.isPending ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin mr-1" />
                          Creating...
                        </>
                      ) : (
                        'Create Tag'
                      )}
                    </Button>
                  </div>
                </div>
              )}

              {/* Tags List */}
              <div className="mt-4">
                {tagsLoading ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-6 h-6 animate-spin text-gray-400" />
                  </div>
                ) : tagsData?.tags && tagsData.tags.length > 0 ? (
                  <div className="space-y-2">
                    {/* Active Tags */}
                    {tagsData.tags.filter(tag => tag.is_active).map((tag) => {
                      const colorClasses = getTagColorClasses(tag.color);
                      return (
                        <div
                          key={tag.id}
                          className="flex items-center justify-between py-2 px-3 bg-white border border-gray-100 rounded-lg"
                        >
                          <div className="flex items-center gap-3">
                            <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${colorClasses.bg} ${colorClasses.text}`}>
                              {tag.emoji && <span>{tag.emoji}</span>}
                              {tag.label}
                            </span>
                            <span className="text-xs text-gray-400">({tag.name})</span>
                          </div>
                          <button
                            onClick={() => handleDeleteTag(tag.id)}
                            disabled={deleteTag.isPending}
                            className="p-1 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded transition-colors"
                            title="Delete tag"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      );
                    })}

                    {/* Deleted Tags (Inactive) */}
                    {tagsData.tags.filter(tag => !tag.is_active).length > 0 && (
                      <>
                        <div className="pt-4 pb-2">
                          <p className="text-xs font-medium text-gray-500 uppercase">Deleted Tags</p>
                        </div>
                        {tagsData.tags.filter(tag => !tag.is_active).map((tag) => {
                          const colorClasses = getTagColorClasses(tag.color);
                          return (
                            <div
                              key={tag.id}
                              className="flex items-center justify-between py-2 px-3 bg-gray-50 border border-gray-100 rounded-lg opacity-60"
                            >
                              <div className="flex items-center gap-3">
                                <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${colorClasses.bg} ${colorClasses.text}`}>
                                  {tag.emoji && <span>{tag.emoji}</span>}
                                  {tag.label}
                                </span>
                                <span className="text-xs text-gray-400">({tag.name})</span>
                              </div>
                              <button
                                onClick={() => handleRestoreTag(tag.id)}
                                disabled={restoreTag.isPending}
                                className="p-1 text-gray-400 hover:text-green-500 hover:bg-green-50 rounded transition-colors"
                                title="Restore tag"
                              >
                                <RotateCcw className="w-4 h-4" />
                              </button>
                            </div>
                          );
                        })}
                      </>
                    )}
                  </div>
                ) : (
                  <p className="text-sm text-gray-500 text-center py-4">No tags created yet.</p>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* Quick Replies Management */}
        <Card id="quick-replies" className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-cyan-100 rounded-lg flex-shrink-0">
              <MessageSquare className="w-5 h-5 sm:w-6 sm:h-6 text-cyan-600" />
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-0">
                <div>
                  <h3 className="text-base sm:text-lg font-medium text-gray-900">Quick Replies</h3>
                  <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Manage pre-written message templates for agents</p>
                </div>
                <Button
                  size="sm"
                  onClick={() => setShowQuickReplyForm(!showQuickReplyForm)}
                  className="self-start sm:self-auto"
                >
                  <Plus className="w-4 h-4 mr-1" />
                  Add Reply
                </Button>
              </div>

              {/* Add Quick Reply Form */}
              {showQuickReplyForm && (
                <div className="mt-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                  <div className="space-y-4">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Message Text</label>
                      <textarea
                        value={newQuickReply.text}
                        onChange={(e) => setNewQuickReply(prev => ({ ...prev, text: e.target.value }))}
                        className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
                        placeholder="Enter the quick reply message..."
                        rows={3}
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Category</label>
                        <select
                          value={newQuickReply.category}
                          onChange={(e) => setNewQuickReply(prev => ({ ...prev, category: e.target.value }))}
                          className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        >
                          {(categoriesData?.categories || ['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default']).map((cat) => (
                            <option key={cat} value={cat}>
                              {cat.charAt(0).toUpperCase() + cat.slice(1)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Display Order</label>
                        <input
                          type="number"
                          min="0"
                          value={newQuickReply.display_order || 0}
                          onChange={(e) => setNewQuickReply(prev => ({ ...prev, display_order: parseInt(e.target.value) || 0 }))}
                          className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        />
                      </div>
                    </div>
                    <div className="flex justify-end gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setShowQuickReplyForm(false);
                          setNewQuickReply({ text: '', category: 'default', display_order: 0 });
                        }}
                      >
                        Cancel
                      </Button>
                      <Button
                        size="sm"
                        onClick={async () => {
                          if (!newQuickReply.text.trim()) return;
                          try {
                            await createQuickReply.mutateAsync(newQuickReply);
                            setShowQuickReplyForm(false);
                            setNewQuickReply({ text: '', category: 'default', display_order: 0 });
                          } catch (err) {
                            console.error('Failed to create quick reply:', err);
                          }
                        }}
                        disabled={!newQuickReply.text.trim() || createQuickReply.isPending}
                      >
                        {createQuickReply.isPending ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          'Create'
                        )}
                      </Button>
                    </div>
                  </div>
                </div>
              )}

              {/* Quick Replies List */}
              <div className="mt-4">
                {quickRepliesLoading ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-6 h-6 animate-spin text-gray-400" />
                  </div>
                ) : quickRepliesData?.quick_replies && quickRepliesData.quick_replies.length > 0 ? (
                  <div className="space-y-4">
                    {/* Group by category */}
                    {['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default'].map((category) => {
                      const categoryReplies = quickRepliesData.quick_replies.filter(qr => qr.category === category && qr.is_active);
                      if (categoryReplies.length === 0) return null;

                      return (
                        <div key={category} className="border border-gray-200 rounded-lg overflow-hidden">
                          <div className="bg-gray-50 px-4 py-2 border-b border-gray-200">
                            <h4 className="text-sm font-medium text-gray-700 capitalize">{category}</h4>
                          </div>
                          <div className="divide-y divide-gray-100">
                            {categoryReplies.map((qr) => (
                              <div key={qr.id} className="px-4 py-3 flex items-start justify-between gap-4 group hover:bg-gray-50">
                                {editingQuickReply === qr.id ? (
                                  <div className="flex-1">
                                    <textarea
                                      value={editText}
                                      onChange={(e) => setEditText(e.target.value)}
                                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
                                      rows={2}
                                    />
                                    <div className="mt-2 flex gap-2">
                                      <button
                                        onClick={async () => {
                                          try {
                                            await updateQuickReply.mutateAsync({
                                              id: qr.id,
                                              update: { text: editText }
                                            });
                                            setEditingQuickReply(null);
                                            setEditText('');
                                          } catch (err) {
                                            console.error('Failed to update:', err);
                                          }
                                        }}
                                        disabled={updateQuickReply.isPending}
                                        className="text-green-600 hover:text-green-700"
                                      >
                                        <Check className="w-4 h-4" />
                                      </button>
                                      <button
                                        onClick={() => {
                                          setEditingQuickReply(null);
                                          setEditText('');
                                        }}
                                        className="text-gray-400 hover:text-gray-600"
                                      >
                                        <X className="w-4 h-4" />
                                      </button>
                                    </div>
                                  </div>
                                ) : (
                                  <>
                                    <p className="text-sm text-gray-700 flex-1">{qr.text}</p>
                                    <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                                      <button
                                        onClick={() => {
                                          setEditingQuickReply(qr.id);
                                          setEditText(qr.text);
                                        }}
                                        className="p-1 text-gray-400 hover:text-primary-600 transition-colors"
                                        title="Edit"
                                      >
                                        <Edit3 className="w-4 h-4" />
                                      </button>
                                      <button
                                        onClick={async () => {
                                          try {
                                            await deleteQuickReply.mutateAsync(qr.id);
                                          } catch (err) {
                                            console.error('Failed to delete:', err);
                                          }
                                        }}
                                        disabled={deleteQuickReply.isPending}
                                        className="p-1 text-gray-400 hover:text-red-600 transition-colors"
                                        title="Delete"
                                      >
                                        <Trash2 className="w-4 h-4" />
                                      </button>
                                    </div>
                                  </>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      );
                    })}

                    {/* Deleted Quick Replies */}
                    {quickRepliesData.quick_replies.filter(qr => !qr.is_active).length > 0 && (
                      <>
                        <div className="pt-4 pb-2">
                          <p className="text-xs font-medium text-gray-500 uppercase">Deleted Quick Replies</p>
                        </div>
                        {quickRepliesData.quick_replies.filter(qr => !qr.is_active).map((qr) => (
                          <div
                            key={qr.id}
                            className="flex items-center justify-between p-3 bg-gray-50 rounded-lg border border-gray-200 opacity-60"
                          >
                            <div>
                              <span className="text-xs text-gray-500 uppercase">{qr.category}</span>
                              <p className="text-sm text-gray-600 line-through">{qr.text.substring(0, 60)}...</p>
                            </div>
                            <button
                              onClick={async () => {
                                try {
                                  await restoreQuickReply.mutateAsync(qr.id);
                                } catch (err) {
                                  console.error('Failed to restore:', err);
                                }
                              }}
                              disabled={restoreQuickReply.isPending}
                              className="p-2 text-gray-400 hover:text-green-600 transition-colors"
                              title="Restore"
                            >
                              <RotateCcw className="w-4 h-4" />
                            </button>
                          </div>
                        ))}
                      </>
                    )}
                  </div>
                ) : (
                  <p className="text-sm text-gray-500 text-center py-4">No quick replies created yet.</p>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* Notifications */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-purple-100 rounded-lg flex-shrink-0">
              <Bell className="w-5 h-5 sm:w-6 sm:h-6 text-purple-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">Notifications</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Configure alert preferences</p>

              <div className="mt-4 space-y-4">
                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Email Notifications</p>
                    <p className="text-xs text-gray-500">Receive email alerts for important events</p>
                  </div>
                  <Toggle
                    enabled={localSettings.notifications.email_enabled}
                    onChange={(v) => handleSettingChange('notifications', 'email_enabled', v)}
                  />
                </div>

                {localSettings.notifications.email_enabled && (
                  <div className="py-3 border-b border-gray-100">
                    <p className="text-sm font-medium text-gray-900 mb-2">Notification Email</p>
                    <input
                      type="email"
                      value={localSettings.notifications.email || ''}
                      onChange={(e) => handleSettingChange('notifications', 'email', e.target.value)}
                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                      placeholder="email@example.com"
                    />
                  </div>
                )}

                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Slack Notifications</p>
                    <p className="text-xs text-gray-500">Send alerts to Slack channel</p>
                  </div>
                  <Toggle
                    enabled={localSettings.notifications.slack_enabled}
                    onChange={(v) => handleSettingChange('notifications', 'slack_enabled', v)}
                  />
                </div>

                {localSettings.notifications.slack_enabled && (
                  <div className="py-3">
                    <p className="text-sm font-medium text-gray-900 mb-2">Slack Webhook URL</p>
                    <input
                      type="url"
                      value={localSettings.notifications.slack_webhook_url || ''}
                      onChange={(e) => handleSettingChange('notifications', 'slack_webhook_url', e.target.value)}
                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                      placeholder="https://hooks.slack.com/services/..."
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
        </Card>

        {/* API Keys (Read-only display) */}
        <Card className="p-4 sm:p-6">
          <div className="flex items-start gap-3 sm:gap-4">
            <div className="p-1.5 sm:p-2 bg-yellow-100 rounded-lg flex-shrink-0">
              <Key className="w-5 h-5 sm:w-6 sm:h-6 text-yellow-600" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="text-base sm:text-lg font-medium text-gray-900">API Keys</h3>
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">API credentials (managed via environment)</p>

              <div className="mt-4 space-y-4">
                <div className="py-3 border-b border-gray-100">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-sm font-medium text-gray-900">Sarvam AI API Key</p>
                      <code className="text-xs text-gray-500">sk_ijema2t4_****</code>
                    </div>
                    <span className="px-2 py-1 bg-green-100 text-green-700 text-xs rounded-full">Active</span>
                  </div>
                </div>

                <div className="py-3 border-b border-gray-100">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-sm font-medium text-gray-900">WhatsApp API Token</p>
                      <code className="text-xs text-gray-500">EAAIo0kyGbwM****</code>
                    </div>
                    <span className="px-2 py-1 bg-green-100 text-green-700 text-xs rounded-full">Active</span>
                  </div>
                </div>

                <div className="py-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-sm font-medium text-gray-900">Anthropic API Key</p>
                      <code className="text-xs text-gray-500">sk-ant-api03-****</code>
                    </div>
                    <span className="px-2 py-1 bg-green-100 text-green-700 text-xs rounded-full">Active</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Card>

        {/* Save Button */}
        <div className="flex flex-col-reverse sm:flex-row justify-end gap-2 sm:gap-3 pt-2">
          {hasChanges && (
            <Button
              variant="secondary"
              onClick={() => {
                setLocalSettings(settings);
                setHasChanges(false);
              }}
              className="w-full sm:w-auto"
            >
              Discard Changes
            </Button>
          )}
          <Button
            onClick={handleSaveChanges}
            disabled={!hasChanges || isSaving}
            className="w-full sm:w-auto"
          >
            {isSaving ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin mr-2" />
                Saving...
              </>
            ) : (
              'Save Changes'
            )}
          </Button>
        </div>

        {/* Last updated */}
        {settings?.updated_at && (
          <p className="text-xs text-gray-400 text-right">
            Last updated: {new Date(settings.updated_at).toLocaleString()}
          </p>
        )}
      </div>
    </div>
  );
}
