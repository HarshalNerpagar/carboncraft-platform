import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  X,
  Search,
  MessageSquare,
  Phone,
  Calendar,
  CheckCircle,
  AlertCircle,
  Loader2,
  Play,
  FlaskConical,
} from 'lucide-react';
import { useTrainingConversations } from '../../hooks/useTrainingApi';
import type { TrainingConversation } from '../../services/trainingApi';

interface TestConversationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelect: (conversationId: string) => void;
  isLoading?: boolean;
}

export default function TestConversationModal({
  isOpen,
  onClose,
  onSelect,
  isLoading = false,
}: TestConversationModalProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const { data: conversations, isLoading: conversationsLoading } = useTrainingConversations(50);

  const filteredConversations = conversations?.filter((conv) => {
    const matchesSearch =
      !searchQuery ||
      conv.customer_phone.toLowerCase().includes(searchQuery.toLowerCase()) ||
      conv.raw_text.toLowerCase().includes(searchQuery.toLowerCase());

    const matchesStatus = !statusFilter || conv.analysis_status === statusFilter;

    return matchesSearch && matchesStatus;
  });

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'COMPLETED':
        return 'bg-green-100 text-green-700';
      case 'PENDING':
        return 'bg-amber-100 text-amber-700';
      case 'PROCESSING':
        return 'bg-blue-100 text-blue-700';
      case 'FAILED':
        return 'bg-red-100 text-red-700';
      default:
        return 'bg-gray-100 text-gray-700';
    }
  };

  const getOutcomeIcon = (outcome: string | null) => {
    switch (outcome) {
      case 'converted':
        return <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'lost':
        return <AlertCircle className="w-4 h-4 text-red-500" />;
      default:
        return null;
    }
  };

  if (!isOpen) return null;

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4"
        onClick={onClose}
      >
        <motion.div
          initial={{ scale: 0.95, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          exit={{ scale: 0.95, opacity: 0 }}
          className="bg-white rounded-2xl shadow-xl w-full max-w-2xl max-h-[80vh] overflow-hidden"
          onClick={(e) => e.stopPropagation()}
        >
          {/* Header */}
          <div className="p-6 border-b border-gray-200">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-amber-100 rounded-lg">
                  <FlaskConical className="w-5 h-5 text-amber-600" />
                </div>
                <div>
                  <h2 className="text-xl font-semibold text-gray-900">Test Learning Cycle</h2>
                  <p className="text-sm text-gray-500">
                    Select a single conversation to test the learning cycle
                  </p>
                </div>
              </div>
              <button
                onClick={onClose}
                className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-500" />
              </button>
            </div>

            {/* Search and Filters */}
            <div className="flex gap-3">
              <div className="flex-1 relative">
                <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  type="text"
                  placeholder="Search by phone or content..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-amber-500 focus:border-amber-500"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-amber-500"
              >
                <option value="">All Status</option>
                <option value="PENDING">Pending</option>
                <option value="PROCESSING">Processing</option>
                <option value="COMPLETED">Completed</option>
                <option value="FAILED">Failed</option>
              </select>
            </div>
          </div>

          {/* Conversation List */}
          <div className="overflow-y-auto max-h-[50vh] p-4">
            {conversationsLoading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="w-6 h-6 text-gray-400 animate-spin" />
              </div>
            ) : filteredConversations && filteredConversations.length > 0 ? (
              <div className="space-y-3">
                {filteredConversations.map((conv) => (
                  <button
                    key={conv.id}
                    onClick={() => onSelect(conv.id)}
                    disabled={isLoading}
                    className="w-full p-4 border border-gray-200 rounded-xl hover:border-amber-300 hover:bg-amber-50 transition-colors text-left disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <div className="flex items-start justify-between gap-4">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-2">
                          <Phone className="w-4 h-4 text-gray-400" />
                          <span className="font-medium text-gray-900">{conv.customer_phone}</span>
                          {getOutcomeIcon(conv.marked_outcome)}
                          <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${getStatusColor(conv.analysis_status)}`}>
                            {conv.analysis_status}
                          </span>
                        </div>
                        <div className="flex items-center gap-4 text-xs text-gray-500 mb-2">
                          <span className="flex items-center gap-1">
                            <MessageSquare className="w-3 h-3" />
                            {conv.message_count} messages
                          </span>
                          {conv.date_range_start && (
                            <span className="flex items-center gap-1">
                              <Calendar className="w-3 h-3" />
                              {new Date(conv.date_range_start).toLocaleDateString()}
                            </span>
                          )}
                        </div>
                        <p className="text-sm text-gray-600 line-clamp-2">{conv.raw_text}</p>
                      </div>
                      <div className="flex-shrink-0">
                        {isLoading ? (
                          <Loader2 className="w-5 h-5 text-amber-500 animate-spin" />
                        ) : (
                          <Play className="w-5 h-5 text-amber-500" />
                        )}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            ) : (
              <div className="text-center py-12 text-gray-500">
                <MessageSquare className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                <p className="font-medium">No conversations found</p>
                <p className="text-sm">Import some conversations to test the learning cycle</p>
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="p-4 border-t border-gray-200 bg-gray-50">
            <p className="text-xs text-gray-500 text-center">
              Testing with a single conversation uses direct API calls instead of batch processing for faster results.
            </p>
          </div>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
}
