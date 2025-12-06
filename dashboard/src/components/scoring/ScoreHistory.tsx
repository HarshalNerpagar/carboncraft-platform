/**
 * Score History Timeline
 * Shows recent scoring events for a customer.
 */

import React from 'react';
import { TrendingUp, TrendingDown, Minus } from 'lucide-react';

interface ScoreEvent {
  id?: string;
  event_type: string;
  points: number;
  reason: string | null;
  created_at: string;
}

interface ScoreHistoryProps {
  events: ScoreEvent[];
  maxItems?: number;
}

const eventTypeLabels: Record<string, string> = {
  sent_card_photo: 'Sent Card Photo',
  asked_specific_design: 'Asked About Design',
  requested_mockup: 'Requested Mockup',
  shared_custom_design: 'Shared Custom Design',
  quick_response: 'Quick Response',
  multiple_messages: 'Multiple Messages',
  asked_payment: 'Asked About Payment',
  asked_delivery: 'Asked About Delivery',
  discussed_shipping: 'Discussed Shipping',
  mentioned_urgency: 'Mentioned Urgency',
  asked_cod: 'Asked About COD',
  comparing_products: 'Comparing Products',
  returning_customer: 'Returning Customer',
  referral: 'Referred By Friend',
  bulk_inquiry: 'Bulk Inquiry',
  premium_interest: 'Premium Interest',
  price_objection: 'Price Objection',
  delayed_decision: 'Delayed Decision',
  spam_message: 'Spam Message',
  time_decay: 'Inactivity Decay',
  manual_boost: 'Manual Boost',
  manual_decrease: 'Manual Decrease',
  order_created: 'Order Created',
  payment_received: 'Payment Received',
};

const formatDate = (dateString: string) => {
  const date = new Date(dateString);
  return date.toLocaleDateString('en-IN', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
};

export const ScoreHistory: React.FC<ScoreHistoryProps> = ({
  events,
  maxItems = 10,
}) => {
  const displayEvents = events.slice(0, maxItems);

  if (displayEvents.length === 0) {
    return (
      <div className="text-center py-4 text-gray-500 text-sm">
        No scoring events yet
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {displayEvents.map((event, index) => (
        <div key={event.id || index} className="flex items-start gap-3 text-sm">
          {/* Points indicator */}
          <div
            className={`flex items-center justify-center w-8 h-8 rounded-full ${
              event.points > 0
                ? 'bg-green-100 text-green-600'
                : event.points < 0
                ? 'bg-red-100 text-red-600'
                : 'bg-gray-100 text-gray-600'
            }`}
          >
            {event.points > 0 ? (
              <TrendingUp className="w-4 h-4" />
            ) : event.points < 0 ? (
              <TrendingDown className="w-4 h-4" />
            ) : (
              <Minus className="w-4 h-4" />
            )}
          </div>

          {/* Event details */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center justify-between">
              <span className="font-medium text-gray-900">
                {eventTypeLabels[event.event_type] || event.event_type}
              </span>
              <span
                className={`font-semibold ${
                  event.points > 0 ? 'text-green-600' : 'text-red-600'
                }`}
              >
                {event.points > 0 ? '+' : ''}
                {event.points}
              </span>
            </div>
            {event.reason && (
              <p className="text-gray-500 text-xs truncate">{event.reason}</p>
            )}
            <p className="text-gray-400 text-xs">
              {formatDate(event.created_at)}
            </p>
          </div>
        </div>
      ))}

      {events.length > maxItems && (
        <p className="text-center text-xs text-gray-400">
          +{events.length - maxItems} more events
        </p>
      )}
    </div>
  );
};

export default ScoreHistory;
