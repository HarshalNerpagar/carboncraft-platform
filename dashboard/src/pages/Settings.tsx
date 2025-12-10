import { useState, useEffect } from 'react';
import { Bot, Bell, Key, MessageSquare, Clock, Users, Loader2 } from 'lucide-react';
import Card from '../components/ui/Card';
import Button from '../components/ui/Button';
import { useSettings, useUpdateAISettings, useToggleAI, useUpdateBusinessHours, useUpdateGreetings, useUpdateLeadScoring } from '../hooks/useSettings';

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

export default function Settings() {
  const { data: settings, isLoading, error } = useSettings();
  const updateAI = useUpdateAISettings();
  const toggleAI = useToggleAI();
  const updateBusinessHours = useUpdateBusinessHours();
  const updateGreetings = useUpdateGreetings();
  const updateLeadScoring = useUpdateLeadScoring();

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
    <div className="p-6 max-w-4xl">
      {/* Header */}
      <div className="mb-6">
        <h1 className="text-2xl font-semibold text-gray-900">Settings</h1>
        <p className="text-gray-500 mt-1">Configure your CarbonCraft AI system</p>
      </div>

      <div className="space-y-6">
        {/* AI Settings */}
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-cyan-100 rounded-lg">
              <Bot className="w-6 h-6 text-cyan-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">AI Assistant</h3>
              <p className="text-sm text-gray-500 mt-1">Configure AI-powered responses</p>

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
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-blue-100 rounded-lg">
              <Clock className="w-6 h-6 text-blue-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">Business Hours</h3>
              <p className="text-sm text-gray-500 mt-1">Set operating hours for AI responses</p>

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
                    <div className="grid grid-cols-2 gap-4 py-3 border-b border-gray-100">
                      <div>
                        <p className="text-sm font-medium text-gray-900 mb-2">Start Time</p>
                        <input
                          type="time"
                          value={localSettings.business_hours.start || '09:00'}
                          onChange={(e) => handleSettingChange('business_hours', 'start', e.target.value)}
                          className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                        />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-gray-900 mb-2">End Time</p>
                        <input
                          type="time"
                          value={localSettings.business_hours.end || '21:00'}
                          onChange={(e) => handleSettingChange('business_hours', 'end', e.target.value)}
                          className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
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
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-orange-100 rounded-lg">
              <Users className="w-6 h-6 text-orange-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">Lead Scoring</h3>
              <p className="text-sm text-gray-500 mt-1">Configure lead scoring thresholds</p>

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

                <div className="grid grid-cols-2 gap-4 py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900 mb-2">Hot Lead Threshold</p>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={localSettings.lead_scoring.hot_threshold}
                      onChange={(e) => handleSettingChange('lead_scoring', 'hot_threshold', parseInt(e.target.value))}
                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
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
                      className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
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
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-green-100 rounded-lg">
              <MessageSquare className="w-6 h-6 text-green-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">Greeting Messages</h3>
              <p className="text-sm text-gray-500 mt-1">Customize welcome messages</p>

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

        {/* Notifications */}
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-purple-100 rounded-lg">
              <Bell className="w-6 h-6 text-purple-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">Notifications</h3>
              <p className="text-sm text-gray-500 mt-1">Configure alert preferences</p>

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
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-yellow-100 rounded-lg">
              <Key className="w-6 h-6 text-yellow-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">API Keys</h3>
              <p className="text-sm text-gray-500 mt-1">API credentials (managed via environment)</p>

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
        <div className="flex justify-end gap-3">
          {hasChanges && (
            <Button
              variant="secondary"
              onClick={() => {
                setLocalSettings(settings);
                setHasChanges(false);
              }}
            >
              Discard Changes
            </Button>
          )}
          <Button
            onClick={handleSaveChanges}
            disabled={!hasChanges || isSaving}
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
