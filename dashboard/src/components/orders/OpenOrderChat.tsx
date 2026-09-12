import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MessageCircle, Loader2 } from 'lucide-react';
import { getOrderConversation } from '../../services/api';
import type { OrderConversationTarget } from '../../services/api';

/** Resolve customer + brand on the server; never guess a chat from a phone search. */
export default function OpenOrderChat({ orderId }: { orderId: string }) {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [target, setTarget] = useState<OrderConversationTarget | null>(null);
  const [error, setError] = useState<string | null>(null);
  const open = (conversationId: string, brandSlug: string | null) => {
    navigate(`/inbox${brandSlug ? `/${encodeURIComponent(brandSlug)}` : ''}?conversation=${encodeURIComponent(conversationId)}`);
  };
  const resolve = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getOrderConversation(orderId);
      setTarget(result);
      if (result.conversation_id) open(result.conversation_id, result.brand_slug);
    } catch {
      setError('Could not find the chat. Please retry.');
    } finally {
      setLoading(false);
    }
  };
  return (
    <div className="relative">
      <button
        onClick={resolve}
        disabled={loading}
        className="flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-gray-700 bg-gray-100 rounded-lg hover:bg-gray-200 transition-colors disabled:opacity-60"
      >
        {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <MessageCircle className="w-4 h-4" />}
        Open chat
      </button>
      {(error || (target && !target.conversation_id)) && (
        <div className="absolute right-0 top-full mt-2 w-64 max-w-[80vw] rounded-xl border border-gray-200 bg-white shadow-lg p-3 z-20" role="status">
          {error ? <p className="text-xs text-red-600">{error}</p> : target?.candidates?.length ? (
            <>
              <p className="text-xs text-gray-500 mb-2">Choose this customer’s chat</p>
              {target.candidates.map((candidate) => (
                <button key={candidate.conversation_id} onClick={() => open(candidate.conversation_id, target.brand_slug)} className="block text-left w-full px-2 py-2 rounded-lg hover:bg-blue-50 text-sm">
                  <span className="block font-medium">{candidate.channel_name || candidate.channel}</span>
                  {candidate.last_message_at && <span className="text-xs text-gray-500">Last message {new Date(candidate.last_message_at).toLocaleDateString('en-IN')}</span>}
                </button>
              ))}
            </>
          ) : <p className="text-xs text-gray-600">No chat yet for this customer with this brand.</p>}
          <button className="text-xs text-blue-600 mt-2" onClick={() => { setTarget(null); setError(null); }}>Dismiss</button>
        </div>
      )}
    </div>
  );
}
