// Customer/Lead types
export type LeadStatus = 'new' | 'engaged' | 'qualified' | 'converted' | 'lost' | 'hot_lead' | 'cold_lead';

export interface Customer {
  id: string;
  phone: string;
  name: string | null;
  email: string | null;
  notes?: string | null;
  profile_picture_url?: string | null;
  city: string | null;
  state: string | null;
  source: string | null;
  lead_status: LeadStatus;
  lead_score: number;
  total_orders: number;
  total_spent: string;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}

// Conversation types
export type ConversationStatus = 'active' | 'waiting' | 'resolved' | 'archived' | 'ai_handling' | 'unread';

export interface Conversation {
  id: string;
  customer_id: string;
  customer: Customer;
  status: ConversationStatus;
  channel: 'whatsapp' | 'instagram';
  ai_enabled: boolean;
  message_count: number;
  last_message: string | null;
  last_message_at: string | null;
  tags: string[];
  assigned_to_id: string | null;
  needs_attention: boolean;
  ai_confidence_low: boolean;
  unread: number;
  created_at: string;
  updated_at: string;
}

// Message types
export type MessageType = 'text' | 'image' | 'audio' | 'document' | 'button_reply' | 'location';
export type MessageDirection = 'inbound' | 'outbound';

export interface Message {
  id: string;
  conversation_id: string;
  direction: MessageDirection;
  message_type: MessageType;
  content: string | null;
  media_url: string | null;
  whatsapp_message_id: string | null;
  is_ai_generated: boolean;
  created_at: string;
}

// Order types
export type OrderStatus = 'pending' | 'confirmed' | 'in_production' | 'shipped' | 'delivered' | 'cancelled';
export type CardType = 'american_express' | 'website_design' | 'custom_design';
export type ServiceType = 'diy' | 'full_service';
export type PaymentStatus = 'pending' | 'partial' | 'paid' | 'refunded';
export type PaymentMethod = 'razorpay' | 'upi' | 'bank_transfer' | 'cod' | 'other';

export interface Order {
  id: string;
  order_number: string;
  customer_id: string;
  customer?: Customer;
  conversation_id: string | null;
  product_id: string | null;
  product?: Product;
  card_type: CardType;
  card_design?: string;
  service_type: ServiceType;
  quantity: number;
  unit_price: number;
  total_amount: number;
  discount_amount: number;
  final_amount: number;
  // Pricing fields from backend
  subtotal?: string;
  discount?: string;
  amount: string; // Total after discount
  advance_amount?: string; // Required advance (usually ₹1000)
  advance_paid: string;
  balance_paid?: string;
  balance_amount?: string; // Computed balance remaining
  balance_due: string; // Formatted for display
  payment_status: PaymentStatus;
  status: OrderStatus;
  tracking_number: string | null;
  shipping_carrier: string | null;
  courier?: string;
  shipping_address: string | null;
  shipping_name?: string;
  shipping_phone?: string;
  shipping_city?: string;
  shipping_state?: string;
  shipping_pincode?: string;
  design_description: string | null;
  customization_notes?: string;
  special_instructions: string | null;
  name_on_card?: string;
  name_position?: string;
  // Card-engraving details (sensitive values fetched separately via reveal endpoint)
  has_card_details?: boolean;
  card_engraving_note?: string;
  card_member_since?: string;
  card_details_submitted_at?: string | null;
  // QR/UPI order verification
  source?: 'website' | 'whatsapp' | 'instagram' | 'dashboard';
  created_by_type?: 'website' | 'agent' | 'system';
  needs_payment_verification?: boolean;
  payment_proof_url?: string | null;
  estimated_delivery: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  confirmed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface OrderCreate {
  customer_id: string;
  product_id?: string;
  card_type: CardType;
  card_design?: string;
  service_type: ServiceType;
  quantity?: number;
  unit_price?: number;
  discount_amount?: number;
  advance_payment?: number;
  shipping_address?: string;
  design_description?: string;
  special_instructions?: string;
  send_whatsapp_payment?: boolean;
}

export interface OrderUpdate {
  status?: OrderStatus;
  tracking_number?: string;
  shipping_carrier?: string;
  shipping_address?: string;
  design_description?: string;
  special_instructions?: string;
  estimated_delivery?: string;
}

// Product types
export interface Product {
  id: string;
  name: string;
  slug: string;
  sku?: string;
  description: string | null;
  card_type: CardType;
  base_price: number;
  diy_price: number;
  full_service_price: number;
  stock?: number;
  has_nfc?: boolean;
  is_active: boolean;
  is_featured: boolean;
  display_order: number;
  image_url: string | null;
  gallery_urls: string[];
  features: string[];
  created_at: string;
  updated_at: string;
}

// Payment types
export interface Payment {
  id: string;
  order_id: string;
  amount: number | string;
  currency: string;
  payment_type?: 'advance' | 'balance' | 'full';
  payment_method: PaymentMethod;
  status: 'pending' | 'completed' | 'failed' | 'refunded';
  razorpay_order_id: string | null;
  razorpay_payment_id: string | null;
  reference_number: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

// Order Timeline Event
export interface OrderTimelineEvent {
  id: string;
  order_id: string;
  event_type: string;
  description: string;
  metadata: Record<string, any> | null;
  created_by_id: string | null;
  created_at: string;
}

// Order Attachment
export interface OrderAttachment {
  id: string;
  order_id: string;
  file_name: string;
  file_type: string;
  file_size: number;
  file_url: string;
  uploaded_by_id: string | null;
  created_at: string;
}

// Analytics types
export interface DashboardStats {
  total_conversations: number;
  active_conversations: number;
  total_customers: number;
  new_leads_today: number;
  messages_today: number;
  ai_handled_percentage: number;
  total_orders: number;
  revenue_this_month: string;
  // New fields for dashboard restructure
  conversations_today: number;
  conversations_last_7_days: number;
  revenue_last_7_days: string;
}

export interface ConversationMetrics {
  date: string;
  total: number;
  ai_handled: number;
  human_handled: number;
}

// API Response types
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}
