import { useState } from 'react';
import { Bot, Bell, Key, MessageSquare } from 'lucide-react';
import Card from '../components/ui/Card';
import Button from '../components/ui/Button';

export default function Settings() {
  const [aiEnabled, setAiEnabled] = useState(true);
  const [autoReply, setAutoReply] = useState(true);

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
                  <button
                    onClick={() => setAiEnabled(!aiEnabled)}
                    className={`relative w-11 h-6 rounded-full transition-colors ${
                      aiEnabled ? 'bg-primary-600' : 'bg-gray-300'
                    }`}
                  >
                    <span
                      className={`absolute top-1 left-1 w-4 h-4 bg-white rounded-full transition-transform ${
                        aiEnabled ? 'translate-x-5' : ''
                      }`}
                    />
                  </button>
                </div>

                <div className="flex items-center justify-between py-3 border-b border-gray-100">
                  <div>
                    <p className="text-sm font-medium text-gray-900">Auto-Reply Mode</p>
                    <p className="text-xs text-gray-500">Automatically reply even outside business hours</p>
                  </div>
                  <button
                    onClick={() => setAutoReply(!autoReply)}
                    className={`relative w-11 h-6 rounded-full transition-colors ${
                      autoReply ? 'bg-primary-600' : 'bg-gray-300'
                    }`}
                  >
                    <span
                      className={`absolute top-1 left-1 w-4 h-4 bg-white rounded-full transition-transform ${
                        autoReply ? 'translate-x-5' : ''
                      }`}
                    />
                  </button>
                </div>

                <div className="py-3">
                  <p className="text-sm font-medium text-gray-900 mb-2">AI Model</p>
                  <select className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500">
                    <option>Sarvam M (Hindi/Hinglish optimized)</option>
                    <option>Claude 3.5 Sonnet (Fallback)</option>
                  </select>
                </div>
              </div>
            </div>
          </div>
        </Card>

        {/* WhatsApp Settings */}
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-green-100 rounded-lg">
              <MessageSquare className="w-6 h-6 text-green-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">WhatsApp Integration</h3>
              <p className="text-sm text-gray-500 mt-1">Manage your WhatsApp Business API connection</p>

              <div className="mt-4 space-y-4">
                <div className="py-3 border-b border-gray-100">
                  <p className="text-sm font-medium text-gray-900 mb-2">Phone Number ID</p>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 px-3 py-2 bg-gray-100 rounded-lg text-sm font-mono">
                      557483477449028
                    </code>
                    <span className="px-2 py-1 bg-green-100 text-green-700 text-xs rounded-full">Connected</span>
                  </div>
                </div>

                <div className="py-3">
                  <p className="text-sm font-medium text-gray-900 mb-2">Webhook URL</p>
                  <code className="block px-3 py-2 bg-gray-100 rounded-lg text-sm font-mono break-all">
                    https://your-domain.com/api/v1/webhooks/whatsapp
                  </code>
                </div>
              </div>
            </div>
          </div>
        </Card>

        {/* API Keys */}
        <Card>
          <div className="flex items-start gap-4">
            <div className="p-2 bg-yellow-100 rounded-lg">
              <Key className="w-6 h-6 text-yellow-600" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-medium text-gray-900">API Keys</h3>
              <p className="text-sm text-gray-500 mt-1">Manage your API credentials</p>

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
                      <p className="text-sm font-medium text-gray-900">Claude API Key</p>
                      <code className="text-xs text-gray-500">Not configured</code>
                    </div>
                    <Button size="sm" variant="secondary">Add Key</Button>
                  </div>
                </div>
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

              <div className="mt-4 space-y-3">
                <label className="flex items-center gap-3">
                  <input type="checkbox" defaultChecked className="w-4 h-4 text-primary-600 rounded" />
                  <span className="text-sm text-gray-700">New lead notifications</span>
                </label>
                <label className="flex items-center gap-3">
                  <input type="checkbox" defaultChecked className="w-4 h-4 text-primary-600 rounded" />
                  <span className="text-sm text-gray-700">Order status updates</span>
                </label>
                <label className="flex items-center gap-3">
                  <input type="checkbox" className="w-4 h-4 text-primary-600 rounded" />
                  <span className="text-sm text-gray-700">AI escalation alerts</span>
                </label>
              </div>
            </div>
          </div>
        </Card>

        {/* Save Button */}
        <div className="flex justify-end">
          <Button>Save Changes</Button>
        </div>
      </div>
    </div>
  );
}
