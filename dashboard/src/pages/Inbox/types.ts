/**
 * CarbonCraft Inbox - Shared Type Definitions
 *
 * Centralizes all type definitions used across Inbox components.
 */

// Filter and Status Types
export type StatusFilter = 'all' | 'needs_escalation' | 'window_active' | 'window_expiring' | 'replied_waiting';
export type AssignmentFilter = 'all' | 'my' | 'unassigned';

// Expanded Sections State
export interface ExpandedSections {
  inbox: boolean;
  assignment: boolean;
  brands: boolean;
  channels: boolean;
  tags: boolean;
  team: boolean;
}

// Channel (platform) filter
export type ChannelFilter = 'whatsapp' | 'instagram';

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

// Team Member
export interface TeamMember {
  id: string;
  name: string;
  avatar: string;
  count: number;
}

// Conversation (from API)
export interface Conversation {
  id: string;
  customer?: Customer;
  channel: 'whatsapp' | 'instagram';
  brand?: Brand | null;
  channel_display_number?: string | null;
  status: string;
  last_message?: string;
  ai_enabled: boolean;
  assigned_to_id?: string;
  needs_attention?: boolean;
  unread?: number;
  message_count?: number;
  tags?: string[];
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
  } | null;
  // WhatsApp message ID for reply context
  whatsapp_message_id?: string | null;
  // Customer reaction on outbound messages
  customer_reaction_emoji?: string | null;
  customer_reaction_at?: string | null;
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
  selectedFilter: StatusFilter;
  assignmentFilter: AssignmentFilter;
  selectedTag: string | null;
  expandedSections: ExpandedSections;
}

// Inbox Selection State
export interface InboxSelectionState {
  selectedConversationId: string | null;
  selectedConversation: Conversation | null;
}

// Inbox Input State
export interface InboxInputState {
  messageInput: string;
  aiSuggestions: string[];
  showSuggestions: boolean;
}

// Inbox Modal State
export interface InboxModalState {
  showTransferModal: boolean;
  showCreateOrderModal: boolean;
}

// Inbox Counts
export interface InboxCounts {
  allChatsCount: number;
  myChatsCount: number;
  unassignedCount: number;
  needsEscalationCount: number;
  windowActiveCount: number;
  windowExpiringCount: number;
  repliedWaitingCount: number;
  tagCounts: Record<string, number>;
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

// Team Members (static data - TODO: fetch from API)
export const TEAM_MEMBERS: TeamMember[] = [
  { id: '1', name: 'Rohit', avatar: 'R', count: 5 },
  { id: '2', name: 'Anita', avatar: 'A', count: 3 },
  { id: '3', name: 'Karan', avatar: 'K', count: 7 },
];
