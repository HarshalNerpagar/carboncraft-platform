/**
 * Agent Tools Page
 *
 * Provides Tag Manager and Quick Replies management for all agents.
 */

import { useState } from 'react';
import {
  Tag as TagIcon,
  MessageSquare,
  Plus,
  Trash2,
  RotateCcw,
  Edit3,
  Check,
  X,
  Loader2,
  Wrench,
} from 'lucide-react';
import { useTags, useCreateTag, useDeleteTag, useRestoreTag } from '../hooks/useTags';
import {
  useQuickReplies,
  useQuickReplyCategories,
  useCreateQuickReply,
  useUpdateQuickReply,
  useDeleteQuickReply,
  useRestoreQuickReply,
} from '../hooks/useQuickReplies';
import type { TagCreateRequest, QuickReplyCreateRequest } from '../services/api';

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
  const found = TAG_COLORS.find((c) => c.name === color);
  return found || TAG_COLORS[0];
}

export default function Tools() {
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

  return (
    <div className="p-4 sm:p-6">
      {/* Header */}
      <div className="mb-4 sm:mb-6">
        <div className="flex items-center gap-3">
          <div className="p-1.5 sm:p-2 bg-primary-100 rounded-lg flex-shrink-0">
            <Wrench className="w-5 h-5 sm:w-6 sm:h-6 text-primary-600" />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Agent Tools</h1>
            <p className="text-xs sm:text-sm text-gray-500 mt-0.5 sm:mt-1">Manage tags and quick reply templates</p>
          </div>
        </div>
      </div>

      {/* Two-column grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
        {/* Tag Manager */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-4 sm:p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:gap-0 mb-3 sm:mb-4">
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
              className="flex items-center justify-center gap-1 px-3 py-2 sm:py-1.5 text-sm bg-indigo-600 hover:bg-indigo-700 active:bg-indigo-800 text-white rounded-lg transition-colors w-full sm:w-auto"
            >
              <Plus className="w-4 h-4" />
              Add Tag
            </button>
          </div>

          {/* Add Tag Form */}
          {showTagForm && (
            <div className="mb-3 sm:mb-4 p-3 sm:p-4 bg-gray-50 rounded-lg border border-gray-200">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Name (ID)</label>
                  <input
                    type="text"
                    value={newTag.name}
                    onChange={(e) =>
                      setNewTag((prev) => ({
                        ...prev,
                        name: e.target.value.toLowerCase().replace(/\s+/g, '_'),
                      }))
                    }
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    placeholder="tag_name"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Display Label</label>
                  <input
                    type="text"
                    value={newTag.label}
                    onChange={(e) => setNewTag((prev) => ({ ...prev, label: e.target.value }))}
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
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
                    onChange={(e) => setNewTag((prev) => ({ ...prev, emoji: e.target.value }))}
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    placeholder="🏷️"
                    maxLength={4}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Color</label>
                  <select
                    value={newTag.color}
                    onChange={(e) => setNewTag((prev) => ({ ...prev, color: e.target.value }))}
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  >
                    {TAG_COLORS.map((c) => (
                      <option key={c.name} value={c.name}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex flex-col-reverse sm:flex-row justify-end gap-2">
                <button
                  onClick={() => {
                    setShowTagForm(false);
                    setNewTag({ name: '', label: '', emoji: '', color: 'gray' });
                  }}
                  className="px-3 py-2 sm:py-1.5 text-sm text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg w-full sm:w-auto"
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
                  className="px-3 py-2 sm:py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 active:bg-indigo-800 disabled:opacity-50 w-full sm:w-auto"
                >
                  {createTag.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Create'}
                </button>
              </div>
            </div>
          )}

          {/* Tags List */}
          <div className="space-y-2 max-h-96 overflow-y-auto">
            {tagsLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-400" />
              </div>
            ) : tagsData?.tags && tagsData.tags.length > 0 ? (
              <>
                {tagsData.tags
                  .filter((t) => t.is_active)
                  .map((tag) => {
                    const colorClasses = getTagColorClasses(tag.color);
                    return (
                      <div
                        key={tag.id}
                        className="flex items-center justify-between p-2 rounded-lg hover:bg-gray-50 group"
                      >
                        <div className="flex items-center gap-2">
                          <span
                            className={`px-2 py-1 rounded-full text-xs font-medium ${colorClasses.bg} ${colorClasses.text}`}
                          >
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
                {tagsData.tags.filter((t) => !t.is_active).length > 0 && (
                  <div className="pt-3 mt-3 border-t border-gray-100">
                    <p className="text-xs text-gray-400 mb-2">Deleted Tags</p>
                    {tagsData.tags
                      .filter((t) => !t.is_active)
                      .map((tag) => (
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:gap-0 mb-3 sm:mb-4">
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
              className="flex items-center justify-center gap-1 px-3 py-2 sm:py-1.5 text-sm bg-cyan-600 hover:bg-cyan-700 active:bg-cyan-800 text-white rounded-lg transition-colors w-full sm:w-auto"
            >
              <Plus className="w-4 h-4" />
              Add Reply
            </button>
          </div>

          {/* Add Quick Reply Form */}
          {showQuickReplyForm && (
            <div className="mb-3 sm:mb-4 p-3 sm:p-4 bg-gray-50 rounded-lg border border-gray-200">
              <div className="mb-3">
                <label className="block text-xs font-medium text-gray-600 mb-1">Message Text</label>
                <textarea
                  value={newQuickReply.text}
                  onChange={(e) => setNewQuickReply((prev) => ({ ...prev, text: e.target.value }))}
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500 resize-none"
                  placeholder="Enter the quick reply message..."
                  rows={3}
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Category</label>
                  <select
                    value={newQuickReply.category}
                    onChange={(e) => setNewQuickReply((prev) => ({ ...prev, category: e.target.value }))}
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  >
                    {(
                      categoriesData?.categories || [
                        'greeting',
                        'pricing',
                        'order',
                        'delivery',
                        'design',
                        'nfc',
                        'safety',
                        'default',
                      ]
                    ).map((cat) => (
                      <option key={cat} value={cat}>
                        {cat.charAt(0).toUpperCase() + cat.slice(1)}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-gray-600 mb-1">Display Order</label>
                  <input
                    type="number"
                    min="0"
                    value={newQuickReply.display_order || 0}
                    onChange={(e) =>
                      setNewQuickReply((prev) => ({ ...prev, display_order: parseInt(e.target.value) || 0 }))
                    }
                    className="w-full px-3 py-2.5 sm:py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  />
                </div>
              </div>
              <div className="flex flex-col-reverse sm:flex-row justify-end gap-2">
                <button
                  onClick={() => {
                    setShowQuickReplyForm(false);
                    setNewQuickReply({ text: '', category: 'default', display_order: 0 });
                  }}
                  className="px-3 py-2 sm:py-1.5 text-sm text-gray-600 hover:bg-gray-100 active:bg-gray-200 rounded-lg w-full sm:w-auto"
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
                  className="px-3 py-2 sm:py-1.5 text-sm bg-cyan-600 text-white rounded-lg hover:bg-cyan-700 active:bg-cyan-800 disabled:opacity-50 w-full sm:w-auto"
                >
                  {createQuickReply.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Create'}
                </button>
              </div>
            </div>
          )}

          {/* Quick Replies List */}
          <div className="space-y-3 max-h-96 overflow-y-auto">
            {quickRepliesLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-400" />
              </div>
            ) : quickRepliesData?.quick_replies && quickRepliesData.quick_replies.length > 0 ? (
              <>
                {['greeting', 'pricing', 'order', 'delivery', 'design', 'nfc', 'safety', 'default'].map(
                  (category) => {
                    const categoryReplies = quickRepliesData.quick_replies.filter(
                      (qr) => qr.category === category && qr.is_active
                    );
                    if (categoryReplies.length === 0) return null;

                    return (
                      <div key={category} className="border border-gray-200 rounded-lg overflow-hidden">
                        <div className="bg-gray-50 px-3 py-1.5 border-b border-gray-200">
                          <h4 className="text-xs font-medium text-gray-600 uppercase">{category}</h4>
                        </div>
                        <div className="divide-y divide-gray-100">
                          {categoryReplies.map((qr) => (
                            <div
                              key={qr.id}
                              className="px-3 py-2 flex items-start justify-between gap-2 group hover:bg-gray-50"
                            >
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
                                          await updateQuickReply.mutateAsync({
                                            id: qr.id,
                                            update: { text: editText },
                                          });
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
                                  <p className="text-sm text-gray-700 flex-1 line-clamp-2">{qr.text}</p>
                                  <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                                    <button
                                      onClick={() => {
                                        setEditingQuickReply(qr.id);
                                        setEditText(qr.text);
                                      }}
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
                  }
                )}
                {/* Deleted Quick Replies */}
                {quickRepliesData.quick_replies.filter((qr) => !qr.is_active).length > 0 && (
                  <div className="pt-3 mt-3 border-t border-gray-100">
                    <p className="text-xs text-gray-400 mb-2">Deleted Quick Replies</p>
                    {quickRepliesData.quick_replies
                      .filter((qr) => !qr.is_active)
                      .map((qr) => (
                        <div key={qr.id} className="flex items-center justify-between p-2 opacity-50">
                          <span className="text-sm text-gray-500 line-through truncate">
                            {qr.text.substring(0, 40)}...
                          </span>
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
    </div>
  );
}
