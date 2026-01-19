import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus, Edit2, Key, UserCheck, UserX, Tag as TagIcon, MessageSquare, Trash2, RotateCcw, X, Edit3, Check, Loader2 } from 'lucide-react';
import api from '../services/api';
import { useTags, useCreateTag, useDeleteTag, useRestoreTag } from '../hooks/useTags';
import { useQuickReplies, useCreateQuickReply, useUpdateQuickReply, useDeleteQuickReply, useRestoreQuickReply, useQuickReplyCategories } from '../hooks/useQuickReplies';
import type { TagCreateRequest, QuickReplyCreateRequest } from '../services/api';

interface Agent {
  id: string;
  email: string;
  name: string;
  phone: string | null;
  role: 'admin' | 'agent' | 'viewer';
  is_active: boolean;
  is_online: boolean;
  conversations_handled: number;
  messages_sent: number;
  avg_response_time_seconds: number;
  last_login: string | null;
  created_at: string;
}

interface AgentsResponse {
  agents: Agent[];
  total: number;
}

const roleColors = {
  admin: 'bg-purple-100 text-purple-700',
  agent: 'bg-blue-100 text-blue-700',
  viewer: 'bg-gray-100 text-gray-700',
};

// Tag color options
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

function getTagColorClasses(color: string) {
  const found = TAG_COLORS.find(c => c.name === color);
  return found || TAG_COLORS[0];
}

export default function Agents() {
  const queryClient = useQueryClient();
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [editingAgent, setEditingAgent] = useState<Agent | null>(null);
  const [resetPasswordAgent, setResetPasswordAgent] = useState<Agent | null>(null);

  // Tags management
  const { data: tagsData, isLoading: tagsLoading } = useTags(true);
  const createTag = useCreateTag();
  const deleteTag = useDeleteTag();
  const restoreTag = useRestoreTag();
  const [showTagForm, setShowTagForm] = useState(false);
  const [newTag, setNewTag] = useState<TagCreateRequest>({
    name: '',
    label: '',
    emoji: '',
    color: 'gray',
  });

  // Quick Replies management
  const { data: quickRepliesData, isLoading: quickRepliesLoading } = useQuickReplies(undefined, true);
  const { data: categoriesData } = useQuickReplyCategories();
  const createQuickReply = useCreateQuickReply();
  const updateQuickReply = useUpdateQuickReply();
  const deleteQuickReply = useDeleteQuickReply();
  const restoreQuickReply = useRestoreQuickReply();
  const [showQuickReplyForm, setShowQuickReplyForm] = useState(false);
  const [newQuickReply, setNewQuickReply] = useState<QuickReplyCreateRequest>({
    text: '',
    category: 'default',
    display_order: 0,
  });
  const [editingQuickReply, setEditingQuickReply] = useState<string | null>(null);
  const [editText, setEditText] = useState('');

  const { data, isLoading } = useQuery<AgentsResponse>({
    queryKey: ['agents'],
    queryFn: async () => {
      const { data } = await api.get('/auth/agents?include_inactive=true');
      return data;
    },
  });

  const createMutation = useMutation({
    mutationFn: async (data: { email: string; password: string; name: string; role: string; phone?: string }) => {
      await api.post('/auth/agents', data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      setShowCreateModal(false);
    },
  });

  const updateMutation = useMutation({
    mutationFn: async ({ id, ...data }: { id: string; name?: string; role?: string; is_active?: boolean; phone?: string }) => {
      await api.patch(`/auth/agents/${id}`, data);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      setEditingAgent(null);
    },
  });

  const resetPasswordMutation = useMutation({
    mutationFn: async ({ id, new_password }: { id: string; new_password: string }) => {
      await api.post(`/auth/agents/${id}/reset-password`, { new_password });
    },
    onSuccess: () => {
      setResetPasswordAgent(null);
    },
  });

  const toggleActiveStatus = async (agent: Agent) => {
    await updateMutation.mutateAsync({
      id: agent.id,
      is_active: !agent.is_active,
    });
  };

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return 'Never';
    return new Date(dateStr).toLocaleDateString('en-IN', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <div className="p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-3 mb-4 sm:mb-6">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Agent Management</h1>
          <p className="text-sm text-gray-500 mt-0.5 sm:mt-1">
            Manage team members and their roles
          </p>
        </div>
        <button
          onClick={() => setShowCreateModal(true)}
          className="flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 active:bg-blue-800 text-white px-4 py-2.5 sm:py-2 rounded-lg transition-colors self-start sm:self-auto"
        >
          <Plus className="w-5 h-5" />
          Add Agent
        </button>
      </div>

      {/* Agents Table */}
      <div className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
        {isLoading ? (
          <div className="p-8 text-center text-gray-500">Loading agents...</div>
        ) : (
          <>
            {/* Mobile: Card View */}
            <div className="sm:hidden divide-y divide-gray-200">
              {data?.agents.map((agent) => (
                <div key={agent.id} className={`p-4 ${!agent.is_active ? 'bg-gray-50' : ''}`}>
                  <div className="flex items-start justify-between gap-3 mb-3">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium flex-shrink-0">
                        {agent.name
                          .split(' ')
                          .map((n) => n[0])
                          .join('')
                          .toUpperCase()
                          .slice(0, 2)}
                      </div>
                      <div>
                        <div className="font-medium text-gray-900">{agent.name}</div>
                        <div className="text-sm text-gray-500">{agent.email}</div>
                      </div>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <span className={`px-2 py-1 text-xs font-medium rounded-full ${roleColors[agent.role]}`}>
                        {agent.role}
                      </span>
                      <div className="flex items-center gap-1">
                        <span
                          className={`w-2 h-2 rounded-full ${
                            agent.is_online ? 'bg-green-500' : 'bg-gray-300'
                          }`}
                        />
                        <span className="text-xs text-gray-500">
                          {agent.is_active ? (agent.is_online ? 'Online' : 'Offline') : 'Inactive'}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-center bg-gray-50 rounded-lg p-2 mb-3">
                    <div>
                      <p className="text-xs text-gray-500">Convos</p>
                      <p className="text-sm font-medium text-gray-900">{agent.conversations_handled}</p>
                    </div>
                    <div>
                      <p className="text-xs text-gray-500">Messages</p>
                      <p className="text-sm font-medium text-gray-900">{agent.messages_sent}</p>
                    </div>
                    <div>
                      <p className="text-xs text-gray-500">Avg Time</p>
                      <p className="text-sm font-medium text-gray-900">{agent.avg_response_time_seconds}s</p>
                    </div>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-gray-500">
                      Last login: {formatDate(agent.last_login)}
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => setEditingAgent(agent)}
                        className="p-2 text-gray-400 hover:text-blue-600 active:bg-blue-50 rounded-lg transition-colors"
                        title="Edit"
                      >
                        <Edit2 className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => setResetPasswordAgent(agent)}
                        className="p-2 text-gray-400 hover:text-orange-600 active:bg-orange-50 rounded-lg transition-colors"
                        title="Reset Password"
                      >
                        <Key className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => toggleActiveStatus(agent)}
                        className={`p-2 rounded-lg transition-colors ${
                          agent.is_active
                            ? 'text-gray-400 hover:text-red-600 active:bg-red-50'
                            : 'text-gray-400 hover:text-green-600 active:bg-green-50'
                        }`}
                        title={agent.is_active ? 'Deactivate' : 'Activate'}
                      >
                        {agent.is_active ? (
                          <UserX className="w-4 h-4" />
                        ) : (
                          <UserCheck className="w-4 h-4" />
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop: Table View */}
            <div className="hidden sm:block">
              <table className="w-full">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Agent
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Role
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Status
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Stats
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Last Login
                    </th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {data?.agents.map((agent) => (
                    <tr key={agent.id} className={!agent.is_active ? 'bg-gray-50' : ''}>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="flex items-center">
                          <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
                            {agent.name
                              .split(' ')
                              .map((n) => n[0])
                              .join('')
                              .toUpperCase()
                              .slice(0, 2)}
                          </div>
                          <div className="ml-3">
                            <div className="font-medium text-gray-900">{agent.name}</div>
                            <div className="text-sm text-gray-500">{agent.email}</div>
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span className={`px-2 py-1 text-xs font-medium rounded-full ${roleColors[agent.role]}`}>
                          {agent.role}
                        </span>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <span
                            className={`w-2 h-2 rounded-full ${
                              agent.is_online ? 'bg-green-500' : 'bg-gray-300'
                            }`}
                          />
                          <span className="text-sm text-gray-600">
                            {agent.is_active ? (agent.is_online ? 'Online' : 'Offline') : 'Inactive'}
                          </span>
                        </div>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="text-sm text-gray-600">
                          {agent.conversations_handled} convos / {agent.messages_sent} msgs
                        </div>
                        <div className="text-xs text-gray-400">
                          Avg response: {agent.avg_response_time_seconds}s
                        </div>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {formatDate(agent.last_login)}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                        <div className="flex items-center justify-end gap-2">
                          <button
                            onClick={() => setEditingAgent(agent)}
                            className="p-2 text-gray-400 hover:text-blue-600 hover:bg-blue-50 rounded-lg transition-colors"
                            title="Edit"
                          >
                            <Edit2 className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => setResetPasswordAgent(agent)}
                            className="p-2 text-gray-400 hover:text-orange-600 hover:bg-orange-50 rounded-lg transition-colors"
                            title="Reset Password"
                          >
                            <Key className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => toggleActiveStatus(agent)}
                            className={`p-2 rounded-lg transition-colors ${
                              agent.is_active
                                ? 'text-gray-400 hover:text-red-600 hover:bg-red-50'
                                : 'text-gray-400 hover:text-green-600 hover:bg-green-50'
                            }`}
                            title={agent.is_active ? 'Deactivate' : 'Activate'}
                          >
                            {agent.is_active ? (
                              <UserX className="w-4 h-4" />
                            ) : (
                              <UserCheck className="w-4 h-4" />
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {/* Tags & Quick Replies Management Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 mt-4 sm:mt-6">
        {/* Tags Management */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2 sm:gap-3">
              <div className="p-1.5 sm:p-2 bg-indigo-100 rounded-lg flex-shrink-0">
                <TagIcon className="w-4 h-4 sm:w-5 sm:h-5 text-indigo-600" />
              </div>
              <div>
                <h2 className="text-base sm:text-lg font-semibold text-gray-900">Tag Manager</h2>
                <p className="text-xs sm:text-sm text-gray-500">Manage conversation tags</p>
              </div>
            </div>
            <button
              onClick={() => setShowTagForm(!showTagForm)}
              className="flex items-center justify-center gap-1 px-3 py-2 sm:py-1.5 text-sm bg-indigo-600 hover:bg-indigo-700 active:bg-indigo-800 text-white rounded-lg transition-colors self-start sm:self-auto"
            >
              <Plus className="w-4 h-4" />
              Add Tag
            </button>
          </div>

          {/* Add Tag Form */}
          {showTagForm && (
            <div className="mb-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
              <div className="grid grid-cols-2 gap-3 mb-3">
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Name (ID)</label>
                  <input
                    type="text"
                    value={newTag.name}
                    onChange={(e) => setNewTag(prev => ({ ...prev, name: e.target.value.toLowerCase().replace(/\s+/g, '_') }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    placeholder="tag_name"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Display Label</label>
                  <input
                    type="text"
                    value={newTag.label}
                    onChange={(e) => setNewTag(prev => ({ ...prev, label: e.target.value }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    placeholder="Display Label"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 mb-3">
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Emoji</label>
                  <input
                    type="text"
                    value={newTag.emoji || ''}
                    onChange={(e) => setNewTag(prev => ({ ...prev, emoji: e.target.value }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    placeholder="🏷️"
                    maxLength={4}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Color</label>
                  <select
                    value={newTag.color}
                    onChange={(e) => setNewTag(prev => ({ ...prev, color: e.target.value }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  >
                    {TAG_COLORS.map((c) => (
                      <option key={c.name} value={c.name}>{c.name}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => {
                    setShowTagForm(false);
                    setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
                  }}
                  className="px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-100 rounded-lg"
                >
                  Cancel
                </button>
                <button
                  onClick={async () => {
                    if (!newTag.name || !newTag.label) return;
                    try {
                      await createTag.mutateAsync(newTag);
                      setShowTagForm(false);
                      setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
                    } catch (err) {
                      console.error('Failed to create tag:', err);
                    }
                  }}
                  disabled={!newTag.name || !newTag.label || createTag.isPending}
                  className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                >
                  {createTag.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Create'}
                </button>
              </div>
            </div>
          )}

          {/* Tags List */}
          <div className="space-y-2 max-h-80 overflow-y-auto">
            {tagsLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-400" />
              </div>
            ) : tagsData?.tags && tagsData.tags.length > 0 ? (
              <>
                {tagsData.tags.filter(t => t.is_active).map((tag) => {
                  const colorClasses = getTagColorClasses(tag.color);
                  return (
                    <div key={tag.id} className="flex items-center justify-between p-2 rounded-lg hover:bg-gray-50 group">
                      <div className="flex items-center gap-2">
                        <span className={`px-2 py-1 rounded-full text-xs font-medium ${colorClasses.bg} ${colorClasses.text}`}>
                          {tag.emoji && <span className="mr-1">{tag.emoji}</span>}
                          {tag.label}
                        </span>
                        <span className="text-xs text-gray-400">{tag.name}</span>
                      </div>
                      <button
                        onClick={() => deleteTag.mutate(tag.id)}
                        className="p-1 text-gray-400 hover:text-red-600 opacity-0 group-hover:opacity-100 transition-opacity"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  );
                })}
                {/* Deleted Tags */}
                {tagsData.tags.filter(t => !t.is_active).length > 0 && (
                  <div className="pt-3 mt-3 border-t border-gray-100">
                    <p className="text-xs text-gray-400 mb-2">Deleted Tags</p>
                    {tagsData.tags.filter(t => !t.is_active).map((tag) => (
                      <div key={tag.id} className="flex items-center justify-between p-2 opacity-50">
                        <span className="text-sm text-gray-500 line-through">{tag.label}</span>
                        <button
                          onClick={() => restoreTag.mutate(tag.id)}
                          className="p-1 text-gray-400 hover:text-green-600"
                        >
                          <RotateCcw className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <p className="text-sm text-gray-500 text-center py-4">No tags created yet.</p>
            )}
          </div>
        </div>

        {/* Quick Replies Management */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2 sm:gap-3">
              <div className="p-1.5 sm:p-2 bg-cyan-100 rounded-lg flex-shrink-0">
                <MessageSquare className="w-4 h-4 sm:w-5 sm:h-5 text-cyan-600" />
              </div>
              <div>
                <h2 className="text-base sm:text-lg font-semibold text-gray-900">Quick Replies</h2>
                <p className="text-xs sm:text-sm text-gray-500">Manage message templates</p>
              </div>
            </div>
            <button
              onClick={() => setShowQuickReplyForm(!showQuickReplyForm)}
              className="flex items-center justify-center gap-1 px-3 py-2 sm:py-1.5 text-sm bg-cyan-600 hover:bg-cyan-700 active:bg-cyan-800 text-white rounded-lg transition-colors self-start sm:self-auto"
            >
              <Plus className="w-4 h-4" />
              Add Reply
            </button>
          </div>

          {/* Add Quick Reply Form */}
          {showQuickReplyForm && (
            <div className="mb-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
              <div className="mb-3">
                <label className="block text-xs font-medium text-gray-600 mb-1">Message Text</label>
                <textarea
                  value={newQuickReply.text}
                  onChange={(e) => setNewQuickReply(prev => ({ ...prev, text: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500 resize-none"
                  placeholder="Enter the quick reply message..."
                  rows={3}
                />
              </div>
              <div className="grid grid-cols-2 gap-3 mb-3">
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Category</label>
                  <select
                    value={newQuickReply.category}
                    onChange={(e) => setNewQuickReply(prev => ({ ...prev, category: e.target.value }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  >
                    {(categoriesData?.categories || ['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default']).map((cat) => (
                      <option key={cat} value={cat}>{cat.charAt(0).toUpperCase() + cat.slice(1)}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Display Order</label>
                  <input
                    type="number"
                    min="0"
                    value={newQuickReply.display_order || 0}
                    onChange={(e) => setNewQuickReply(prev => ({ ...prev, display_order: parseInt(e.target.value) || 0 }))}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => {
                    setShowQuickReplyForm(false);
                    setNewQuickReply({ text: '', category: 'default', display_order: 0 });
                  }}
                  className="px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-100 rounded-lg"
                >
                  Cancel
                </button>
                <button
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
                  className="px-3 py-1.5 text-sm bg-cyan-600 text-white rounded-lg hover:bg-cyan-700 disabled:opacity-50"
                >
                  {createQuickReply.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Create'}
                </button>
              </div>
            </div>
          )}

          {/* Quick Replies List */}
          <div className="space-y-3 max-h-80 overflow-y-auto">
            {quickRepliesLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-400" />
              </div>
            ) : quickRepliesData?.quick_replies && quickRepliesData.quick_replies.length > 0 ? (
              <>
                {['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default'].map((category) => {
                  const categoryReplies = quickRepliesData.quick_replies.filter(qr => qr.category === category && qr.is_active);
                  if (categoryReplies.length === 0) return null;

                  return (
                    <div key={category} className="border border-gray-200 rounded-lg overflow-hidden">
                      <div className="bg-gray-50 px-3 py-1.5 border-b border-gray-200">
                        <h4 className="text-xs font-medium text-gray-600 uppercase">{category}</h4>
                      </div>
                      <div className="divide-y divide-gray-100">
                        {categoryReplies.map((qr) => (
                          <div key={qr.id} className="px-3 py-2 flex items-start justify-between gap-2 group hover:bg-gray-50">
                            {editingQuickReply === qr.id ? (
                              <div className="flex-1">
                                <textarea
                                  value={editText}
                                  onChange={(e) => setEditText(e.target.value)}
                                  className="w-full px-2 py-1 border border-gray-200 rounded text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500 resize-none"
                                  rows={2}
                                />
                                <div className="mt-1 flex gap-1">
                                  <button
                                    onClick={async () => {
                                      try {
                                        await updateQuickReply.mutateAsync({ id: qr.id, update: { text: editText } });
                                        setEditingQuickReply(null);
                                        setEditText('');
                                      } catch (err) {
                                        console.error('Failed to update:', err);
                                      }
                                    }}
                                    className="text-green-600 hover:text-green-700"
                                  >
                                    <Check className="w-4 h-4" />
                                  </button>
                                  <button
                                    onClick={() => { setEditingQuickReply(null); setEditText(''); }}
                                    className="text-gray-400 hover:text-gray-600"
                                  >
                                    <X className="w-4 h-4" />
                                  </button>
                                </div>
                              </div>
                            ) : (
                              <>
                                <p className="text-sm text-gray-700 flex-1 line-clamp-2">{qr.text}</p>
                                <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                                  <button
                                    onClick={() => { setEditingQuickReply(qr.id); setEditText(qr.text); }}
                                    className="p-1 text-gray-400 hover:text-cyan-600"
                                  >
                                    <Edit3 className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    onClick={() => deleteQuickReply.mutate(qr.id)}
                                    className="p-1 text-gray-400 hover:text-red-600"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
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
                  <div className="pt-3 mt-3 border-t border-gray-100">
                    <p className="text-xs text-gray-400 mb-2">Deleted Quick Replies</p>
                    {quickRepliesData.quick_replies.filter(qr => !qr.is_active).map((qr) => (
                      <div key={qr.id} className="flex items-center justify-between p-2 opacity-50">
                        <span className="text-sm text-gray-500 line-through truncate">{qr.text.substring(0, 40)}...</span>
                        <button
                          onClick={() => restoreQuickReply.mutate(qr.id)}
                          className="p-1 text-gray-400 hover:text-green-600"
                        >
                          <RotateCcw className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <p className="text-sm text-gray-500 text-center py-4">No quick replies created yet.</p>
            )}
          </div>
        </div>
      </div>

      {/* Create Agent Modal */}
      {showCreateModal && (
        <CreateAgentModal
          onClose={() => setShowCreateModal(false)}
          onSubmit={(data) => createMutation.mutate(data)}
          isLoading={createMutation.isPending}
          error={createMutation.error?.message}
        />
      )}

      {/* Edit Agent Modal */}
      {editingAgent && (
        <EditAgentModal
          agent={editingAgent}
          onClose={() => setEditingAgent(null)}
          onSubmit={(data) => updateMutation.mutate({ id: editingAgent.id, ...data })}
          isLoading={updateMutation.isPending}
          error={updateMutation.error?.message}
        />
      )}

      {/* Reset Password Modal */}
      {resetPasswordAgent && (
        <ResetPasswordModal
          agent={resetPasswordAgent}
          onClose={() => setResetPasswordAgent(null)}
          onSubmit={(password) =>
            resetPasswordMutation.mutate({ id: resetPasswordAgent.id, new_password: password })
          }
          isLoading={resetPasswordMutation.isPending}
          error={resetPasswordMutation.error?.message}
        />
      )}
    </div>
  );
}

function CreateAgentModal({
  onClose,
  onSubmit,
  isLoading,
  error,
}: {
  onClose: () => void;
  onSubmit: (data: { email: string; password: string; name: string; role: string; phone?: string }) => void;
  isLoading: boolean;
  error?: string;
}) {
  const [formData, setFormData] = useState({
    email: '',
    password: '',
    name: '',
    role: 'agent',
    phone: '',
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSubmit({
      ...formData,
      phone: formData.phone || undefined,
    });
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-md">
        <h2 className="text-xl font-semibold mb-4">Add New Agent</h2>

        {error && (
          <div className="mb-4 p-3 bg-red-50 border border-red-200 text-red-600 rounded-lg text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
            <input
              type="text"
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              required
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Email</label>
            <input
              type="email"
              value={formData.email}
              onChange={(e) => setFormData({ ...formData, email: e.target.value })}
              required
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Password</label>
            <input
              type="password"
              value={formData.password}
              onChange={(e) => setFormData({ ...formData, password: e.target.value })}
              required
              minLength={6}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Role</label>
            <select
              value={formData.role}
              onChange={(e) => setFormData({ ...formData, role: e.target.value as 'admin' | 'agent' | 'viewer' })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            >
              <option value="agent">Agent</option>
              <option value="admin">Admin</option>
              <option value="viewer">Viewer</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Phone (optional)</label>
            <input
              type="tel"
              value={formData.phone}
              onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div className="flex gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
            >
              {isLoading ? 'Creating...' : 'Create Agent'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function EditAgentModal({
  agent,
  onClose,
  onSubmit,
  isLoading,
  error,
}: {
  agent: Agent;
  onClose: () => void;
  onSubmit: (data: { name?: string; role?: string; phone?: string }) => void;
  isLoading: boolean;
  error?: string;
}) {
  const [formData, setFormData] = useState<{
    name: string;
    role: 'admin' | 'agent' | 'viewer';
    phone: string;
  }>({
    name: agent.name,
    role: agent.role,
    phone: agent.phone || '',
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSubmit({
      ...formData,
      phone: formData.phone || undefined,
    });
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-md">
        <h2 className="text-xl font-semibold mb-4">Edit Agent</h2>

        {error && (
          <div className="mb-4 p-3 bg-red-50 border border-red-200 text-red-600 rounded-lg text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Name</label>
            <input
              type="text"
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              required
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Role</label>
            <select
              value={formData.role}
              onChange={(e) => setFormData({ ...formData, role: e.target.value as 'admin' | 'agent' | 'viewer' })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            >
              <option value="agent">Agent</option>
              <option value="admin">Admin</option>
              <option value="viewer">Viewer</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Phone (optional)</label>
            <input
              type="tel"
              value={formData.phone}
              onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div className="flex gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
            >
              {isLoading ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function ResetPasswordModal({
  agent,
  onClose,
  onSubmit,
  isLoading,
  error,
}: {
  agent: Agent;
  onClose: () => void;
  onSubmit: (password: string) => void;
  isLoading: boolean;
  error?: string;
}) {
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (password !== confirmPassword) {
      alert('Passwords do not match');
      return;
    }
    onSubmit(password);
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-md">
        <h2 className="text-xl font-semibold mb-2">Reset Password</h2>
        <p className="text-sm text-gray-500 mb-4">
          Reset password for <strong>{agent.name}</strong>
        </p>

        {error && (
          <div className="mb-4 p-3 bg-red-50 border border-red-200 text-red-600 rounded-lg text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">New Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Confirm Password</label>
            <input
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
              minLength={6}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            />
          </div>

          <div className="flex gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="flex-1 px-4 py-2 bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50"
            >
              {isLoading ? 'Resetting...' : 'Reset Password'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
