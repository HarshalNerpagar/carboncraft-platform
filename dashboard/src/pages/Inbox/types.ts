/**
 * CarbonCraft Inbox - Shared Type Definitions
 *
 * Centralizes all type definitions used across Inbox components.
 */

import type { MessageLinkTracking, ConversationOrderContext } from '../../types';

// Inbox folder (mutually-exclusive primary view) + quick chips that narrow it
export type InboxFolder = 'unassigned' | 'mine' | 'all' | 'resolved';
export type QuickChip = 'unreplied' | 'expiring';

// Expanded Sections State (only the Tags group is collapsible now)
export interface ExpandedSections {
  tags: boolean;
}

// Channel (platform) filter
export type ChannelFilter = 'whatsapp' | 'instagram';

// --- Ad attribution (growth stack contract §2) ------------------------------

// Acquisition source filter. Applied SERVER-SIDE (?source=), never client-side:
// 'ads' is `first_ad_at IS NOT NULL`, 'organic' its complement, and narrowing a
// fetched page would silently lie once the list paginates.
export type SourceFilter = 'ads' | 'organic';

// How the ad touch was identified:
//  - 'ctwa'        click-to-WhatsApp referral — Meta named the exact ad, so the
//                  ad set and campaign are known.
//  - 'prefill'     only the `[ad:slug]` text carried in the first message — the
//                  creative is known, the ad (and so the ad set) is not.
//  - 'website_ref' attributed from the website referrer.
export type AdSource = 'ctwa' | 'prefill' | 'website_ref';

// First-touch ad attribution on a conversation; null/absent when organic.
// Every field is nullable, exactly as the server serialises it: a click-to-
// WhatsApp touch whose message carried no `[ad:slug]` prefill has no slug, and
// the three *_name labels stay null until the ads engine pushes them.
export interface ConversationAd {
  slug?: string | null;
  ad_id?: string | null;
  at?: string | null;
  source?: AdSource | null;
  ad_name?: string | null;
  adset_name?: string | null;
  campaign_name?: string | null;
}

// Words that stay lowercase inside a creative name ("ace-of-spades" reads as
// "Ace of Spades", not "Ace Of Spades").
const SLUG_MINOR_WORDS = new Set([
  'a', 'an', 'and', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'vs', 'with',
]);

/**
 * Human label for an ad slug: `ace-of-spades` -> `Ace of Spades`.
 * Used wherever a creative is named without a pushed `ad_name`.
 */
export function formatAdSlug(slug: string): string {
  const words = slug.split(/[-_\s]+/).filter(Boolean);
  if (words.length === 0) return slug;
  return words
    .map((word, i) =>
      i > 0 && SLUG_MINOR_WORDS.has(word.toLowerCase())
        ? word.toLowerCase()
        : word.charAt(0).toUpperCase() + word.slice(1)
    )
    .join(' ');
}

// Brand (internal business identity) — from API
export interface Brand {
  id: string;
  slug: string;
  name: string;
  color: string; // hex
  is_active?: boolean;
}

// Tag Definition
export interface TagDefinition {
  id: string;
  label: string;
  emoji: string;
  color: string;
}

// Conversation (from API)
export interface Conversation {
  order_context?: ConversationOrderContext | null;
  id: string;
  customer?: Customer;
  channel: 'whatsapp' | 'instagram';
  brand?: Brand | null;
  channel_display_number?: string | null;
  status: string;
  last_message?: string;
  ai_enabled?: boolean;
  assigned_to_id?: string;
  needs_attention?: boolean;
  unread?: number;
  message_count?: number;
  tags?: string[];
  // First-touch ad attribution (null for organic conversations)
  ad?: ConversationAd | null;
  created_at?: string;
  updated_at?: string;
  last_customer_message_at?: string;
  last_agent_reply_at?: string;
  last_ai_reply_at?: string;
  last_message_at?: string;
  assigned_at?: string;
}

// Customer (from API)
export interface Customer {
  id: string;
  name?: string;
  phone?: string;
  email?: string;
  instagram_username?: string | null;
  profile_picture_url?: string | null;
  lead_status?: string;
  lead_score?: number;
  source?: string;
  city?: string;
  created_at?: string;
  updated_at?: string;
}

// Message types - matching global types
export type MessageType = 'text' | 'image' | 'audio' | 'document' | 'video' | 'button_reply' | 'location';

// WhatsApp delivery receipt status for outbound messages.
// null for customer (inbound) messages and for Instagram conversations.
export type DeliveryStatus = 'sent' | 'delivered' | 'read' | 'failed';

// Message (from API)
export interface Message {
  id: string;
  conversation_id: string;
  content: string | null;
  direction: 'inbound' | 'outbound';
  message_type: MessageType;
  media_url?: string | null;
  is_ai_generated?: boolean;
  created_at?: string;
  // Reply threading fields
  reply_to_message_id?: string | null;
  reply_to_message?: {
    id: string;
    content: string | null;
    direction: 'inbound' | 'outbound';
    message_type?: MessageType;
    has_media?: boolean;
  } | null;
  // WhatsApp message ID for reply context
  whatsapp_message_id?: string | null;
  // Customer reaction on outbound messages
  customer_reaction_emoji?: string | null;
  customer_reaction_at?: string | null;
  // WhatsApp delivery receipts (ticks) — null/absent means "render no ticks"
  delivery_status?: DeliveryStatus | null;
  failure_reason?: string | null;
  delivered_at?: string | null;
  read_at?: string | null;
  failed_at?: string | null;
  link_tracking?: MessageLinkTracking | null;
}

// Agent (from API)
export interface Agent {
  id: string;
  name: string;
  email: string;
  role: string;
  is_active: boolean;
}

// Inbox Filter State
export interface InboxFilterState {
  searchQuery: string;
  folder: InboxFolder;
  activeChips: QuickChip[];
  selectedTag: string | null;
  expandedSections: ExpandedSections;
}

// Inbox Selection State
export interface InboxSelectionState {
  selectedConversationId: string | null;
  selectedConversation: Conversation | null;
}

// Inbox Modal State
export interface InboxModalState {
  showTransferModal: boolean;
}

// Quick Emojis
export const QUICK_EMOJIS = [
  // Smileys
  '😊', '😃', '😄', '😁', '😆', '😅', '🤣', '😂',
  '🙂', '😉', '😍', '🥰', '😘', '😗', '😙', '😚',
  // Gestures
  '👍', '👎', '👌', '✌️', '🤞', '🤟', '🤘', '👏',
  '🙌', '👐', '🤲', '🤝', '🙏', '💪', '✨', '💯',
  // Hearts
  '❤️', '🧡', '💛', '💚', '💙', '💜', '🖤', '🤍',
  // Objects
  '🎉', '🎊', '🎁', '📦', '💰', '💵', '📱', '💳',
];

// DEPRECATED: Tag definitions are now fetched from the API via useTagOptions()
// This list is kept for backwards compatibility only - do not add new tags here
// Use GET /admin/tags endpoint to fetch available tags
export const TAG_DEFINITIONS: TagDefinition[] = [
  { id: 'hot_lead', label: 'Hot Lead', emoji: '🔥', color: 'orange' },
  { id: 'cold_lead', label: 'Cold Lead', emoji: '❄️', color: 'blue' },
  { id: 'converted', label: 'Converted', emoji: '✅', color: 'green' },
  { id: 'lost', label: 'Lost', emoji: '❌', color: 'red' },
  { id: 'follow_up', label: 'Follow Up', emoji: '📞', color: 'purple' },
  { id: 'objection_price', label: 'Price Objection', emoji: '💰', color: 'yellow' },
  { id: 'objection_trust', label: 'Trust Objection', emoji: '🤔', color: 'gray' },
  { id: 'objection_nfc', label: 'NFC Objection', emoji: '📱', color: 'cyan' },
  { id: 'needs_escalation', label: 'Needs Escalation', emoji: '🚨', color: 'red' },
  { id: 'bulk_order', label: 'Bulk Order', emoji: '📦', color: 'indigo' },
  { id: 'custom_design', label: 'Custom Design', emoji: '🎨', color: 'pink' },
  { id: 'returning_customer', label: 'Returning', emoji: '🔄', color: 'teal' },
  { id: 'vip', label: 'VIP', emoji: '⭐', color: 'gold' },
];
