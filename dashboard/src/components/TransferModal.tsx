import { useEffect, useRef, useState } from 'react';
import { X, ArrowRightLeft, Loader2, CheckCircle, AlertCircle } from 'lucide-react';
import clsx from 'clsx';
import { isAxiosError } from 'axios';

interface Agent {
  id: string;
  name: string;
  email: string;
  role: string;
}

interface TransferModalProps {
  isOpen: boolean;
  onClose: () => void;
  onTransfer: (toAgentId: string, note?: string) => Promise<void>;
  agents: Agent[];
  currentAgentId: string | null;
  conversationCustomerName: string;
  isTransferring: boolean;
}

export default function TransferModal({
  isOpen,
  onClose,
  onTransfer,
  agents,
  currentAgentId,
  conversationCustomerName,
  isTransferring,
}: TransferModalProps) {
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const submitting = useRef(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimeout(closeTimer.current);
    };
  }, []);

  // Filter out the current agent from the list
  const availableAgents = agents.filter((agent) => agent.id !== currentAgentId);

  const handleTransfer = async () => {
    if (submitting.current || isTransferring) return;
    if (!selectedAgentId || !availableAgents.some(agent => agent.id === selectedAgentId)) {
      setError('Please select an agent to transfer to');
      return;
    }

    setError(null);
    submitting.current = true;
    try {
      await onTransfer(selectedAgentId, note || undefined);
      if (!mounted.current) return;
      setSuccess(true);
      // Auto-close after success
      closeTimer.current = setTimeout(() => {
        handleClose();
      }, 1500);
    } catch (err) {
      const detail = isAxiosError(err) ? err.response?.data?.detail : undefined;
      if (mounted.current) setError(
        typeof detail === 'string' ? detail : (err as Error).message || 'Failed to transfer conversation'
      );
    } finally {
      submitting.current = false;
    }
  };

  const handleClose = () => {
    if (submitting.current) return;
    clearTimeout(closeTimer.current);
    setSelectedAgentId(null);
    setNote('');
    setError(null);
    setSuccess(false);
    onClose();
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/50 transition-opacity"
        onClick={handleClose}
      />

      {/* Modal */}
      <div className="relative bg-white rounded-xl shadow-xl w-[calc(100%-2rem)] max-w-md mx-auto overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
          <div className="flex items-center gap-2">
            <ArrowRightLeft className="w-5 h-5 text-primary-600" />
            <h2 className="text-lg font-semibold text-gray-900">Transfer Conversation</h2>
          </div>
          <button
            onClick={handleClose}
            disabled={isTransferring}
            aria-label="Close transfer"
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        {/* Content */}
        <div className="px-6 py-4">
          {success ? (
            <div className="flex flex-col items-center justify-center py-8">
              <CheckCircle className="w-12 h-12 text-green-500 mb-3" />
              <p className="text-lg font-medium text-gray-900">Transfer Successful</p>
              <p className="text-sm text-gray-500 mt-1">
                Conversation has been transferred
              </p>
            </div>
          ) : (
            <>
              <p className="text-sm text-gray-600 mb-4">
                Transfer the conversation with <span className="font-medium">{conversationCustomerName}</span> to another agent.
              </p>

              {/* Agent Selection */}
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Select Agent
                </label>
                {availableAgents.length === 0 ? (
                  <div className="p-4 bg-gray-50 rounded-lg text-center text-gray-500">
                    No other agents available
                  </div>
                ) : (
                  <div className="space-y-2 max-h-48 overflow-y-auto">
                    {availableAgents.map((agent) => (
                      <button
                        key={agent.id}
                        disabled={isTransferring}
                        onClick={() => setSelectedAgentId(agent.id)}
                        className={clsx(
                          'w-full flex items-center gap-3 p-3 rounded-lg border transition-colors text-left',
                          selectedAgentId === agent.id
                            ? 'border-primary-500 bg-primary-50'
                            : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50'
                        )}
                      >
                        <div className="w-10 h-10 bg-primary-100 rounded-full flex items-center justify-center text-primary-600 font-medium">
                          {agent.name.charAt(0).toUpperCase()}
                        </div>
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium text-gray-900">{agent.name}</p>
                          <p className="text-xs text-gray-500 truncate">{agent.email}</p>
                        </div>
                        {selectedAgentId === agent.id && (
                          <CheckCircle className="w-5 h-5 text-primary-600 flex-shrink-0" />
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Transfer Note */}
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Transfer Note (optional)
                </label>
                <textarea
                  disabled={isTransferring}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Add context for the receiving agent..."
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent resize-none"
                  rows={3}
                />
              </div>

              {/* Error Message */}
              {error && (
                <div className="flex items-center gap-2 p-3 mb-4 bg-red-50 text-red-700 rounded-lg">
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                  <p className="text-sm">{error}</p>
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        {!success && (
          <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-gray-200 bg-gray-50">
            <button
              onClick={handleClose}
              disabled={isTransferring}
              className="px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-100 rounded-lg transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={handleTransfer}
              disabled={!selectedAgentId || isTransferring || availableAgents.length === 0}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isTransferring ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Transferring...
                </>
              ) : (
                <>
                  <ArrowRightLeft className="w-4 h-4" />
                  Transfer
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
