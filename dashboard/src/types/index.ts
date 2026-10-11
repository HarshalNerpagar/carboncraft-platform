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

// Same-brand order context, calculated from linked customer records by the API.
export interface ConversationOrderSummary {
  id: string;
  order_number: string;
  status: string;
  payment_status: string;
  amount: string;
  paid_amount: string;
  balance_due: string;
  needs_payment_verification: boolean;
  has_payment_proof?: boolean;
  payment_screenshot_verification_needed?: boolean;
  created_at: string;
}

export interface ConversationOrderContext {
  total_orders: number;
  purchased_orders: number;
  active_orders: number;
  pending_orders: number;
  latest_order: ConversationOrderSummary | null;
  primary_order: ConversationOrderSummary | null;
}

// Conversation types
export type ConversationStatus = 'active' | 'waiting' | 'resolved' | 'archived' | 'ai_handling' | 'unread';

export interface Conversation {
  order_context?: ConversationOrderContext | null;
  brand?: { id: string; slug: string; name: string; color: string } | null;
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

// WhatsApp delivery receipt status for outbound messages.
// null for customer (inbound) messages and for Instagram conversations.
export type DeliveryStatus = 'sent' | 'delivered' | 'read' | 'failed';

// Present only when this message has a server-associated tracked link.
export interface MessageLinkTracking {
  status: 'not_clicked' | 'clicked';
  click_count: number;
  first_clicked_at: string | null;
  last_clicked_at: string | null;
}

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
  // WhatsApp delivery receipts (ticks) — null/absent means "render no ticks"
  delivery_status?: DeliveryStatus | null;
  failure_reason?: string | null;
  delivered_at?: string | null;
  read_at?: string | null;
  failed_at?: string | null;
  link_tracking?: MessageLinkTracking | null;
}

// Order types
export type OrderStatus = 'pending' | 'confirmed' | 'advance_received' | 'design_pending'
  | 'design_approved' | 'in_production' | 'quality_check' | 'ready_to_ship'
  | 'shipped' | 'delivered' | 'cancelled' | 'refunded';
export type CardType = 'american_express' | 'website_design' | 'custom_design';
export type ServiceType = 'diy' | 'full_service';
export type PaymentStatus = 'pending' | 'partial' | 'paid' | 'refunded';
export type PaymentMethod = 'razorpay' | 'upi' | 'bank_transfer' | 'cod' | 'other';

export interface Order {
  currency?: string;
  market?: string;
  shipping_country?: string;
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
  shipment_id?: string | null;
  shipment?: ShipmentSummary | null;
  shipping_address: string | null;
  shipping_name?: string;
  shipping_phone?: string;
  shipping_city?: string;
  shipping_state?: string;
  shipping_landmark?: string | null;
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
  has_payment_proof?: boolean;
  payment_screenshot_verification_needed?: boolean;
  payment_proof_attachment_id?: string | null;
  payment_proof_received_at?: string | null;
  pickup_requested?: boolean;
  post_payment_followup?: {
    status: string;
    reason?: string | null;
    confirmation_sent: boolean;
    details_sent: boolean;
  } | null;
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

// Order Attachment — mirrors backend AttachmentResponse (GET /admin/files/order/{id}).
// file_type is the storage category enum ("image" | "document" | ...), NOT a mime type;
// url is relative to the API origin (e.g. /uploads/...).
export interface OrderAttachment {
  id: string;
  order_id: string | null;
  file_type: string;
  file_name: string;
  file_size: number | null;
  mime_type: string | null;
  card_side: string | null;
  description: string | null;
  uploaded_at: string;
  url: string;
  is_payment_proof?: boolean;
  source_message_id?: string | null;
  payment_proof_reviewed_at?: string | null;
  receipt_metadata?: { classification?: string; payment_state?: string } | null;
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

// ===========================================
// Shipment / Logistics (Shiprocket) types
// ===========================================
export type ShipmentStatus =
  | 'draft'
  | 'sr_order_created'
  | 'awb_assigned'
  | 'label_generated'
  | 'pickup_scheduled'
  | 'in_transit'
  | 'out_for_delivery'
  | 'delivered'
  | 'rto'
  | 'cancelled'
  | 'failed';

export interface ShipmentSummary {
  provider?: "shiprocket" | "dtdc";
  id: string;
  shipment_number: string;
  status: ShipmentStatus;
  payment_method: string;
  awb_code?: string | null;
  courier_name?: string | null;
  label_url?: string | null;
  manifest_url?: string | null;
  invoice_url?: string | null;
  sr_status_label?: string | null;
  edd?: string | null;
  pickup_token_number?: string | null;
  pickup_scheduled_date?: string | null;
  last_error?: string | null;
  order_count: number;
}

export interface ShipToPreview {
  name?: string | null;
  phone?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  landmark?: string | null;
}

export interface PreviewOrder {
  order_id: string;
  order_number?: string | null;
  customer_name?: string | null;
  amount: string;
  item_count: number;
  eligible: boolean;
  reasons: string[];
}

export interface ShipmentItemPreview {
  name: string;
  sku?: string | null;
  units: number;
  selling_price: string;
}

export interface ShipmentPreview {
  can_ship: boolean;
  blocking_reason?: string | null;
  brand_id?: string | null;
  brand_slug?: string | null;
  brand_name?: string | null;
  payment_method?: string | null;
  pickup_location?: string | null;
  ship_to: ShipToPreview;
  orders: PreviewOrder[];
  excluded: PreviewOrder[];
  items: ShipmentItemPreview[];
  item_count: number;
  sub_total: string;
  suggested_weight_kg: string;
  weight_estimated: boolean;
  suggested_length_cm: string;
  suggested_breadth_cm: string;
  suggested_height_cm: string;
  warnings: string[];
}

export interface CourierOption {
  courier_company_id: number;
  courier_name: string;
  rate?: string | null;
  estimated_delivery_days?: string | null;
  etd?: string | null;
  cod?: number | null;
  is_surface?: boolean | null;
  rating?: number | null;
  recommended: boolean;
}

export interface ServiceabilityResponse {
  couriers: CourierOption[];
  recommended_courier_company_id?: number | null;
}

export interface ShipmentOrderRef {
  id: string;
  order_number?: string | null;
  customer_name?: string | null;
  amount: string;
  card_design?: string | null;
  status: string;
}

export interface Shipment {
  provider?: "shiprocket" | "dtdc";
  id: string;
  shipment_number: string;
  status: ShipmentStatus;
  payment_method: string;
  brand_id: string;
  brand_slug?: string | null;
  brand_name?: string | null;
  brand_color?: string | null;
  ship_to: ShipToPreview;
  total_weight_kg?: string | null;
  length_cm?: string | null;
  breadth_cm?: string | null;
  height_cm?: string | null;
  sub_total?: string | null;
  item_count: number;
  shiprocket_order_id?: number | null;
  shiprocket_shipment_id?: number | null;
  awb_code?: string | null;
  courier_company_id?: number | null;
  courier_name?: string | null;
  pickup_location_nickname?: string | null;
  pickup_token_number?: string | null;
  label_url?: string | null;
  manifest_url?: string | null;
  invoice_url?: string | null;
  sr_status_id?: number | null;
  sr_status_label?: string | null;
  tracking_events?: any[] | null;
  edd?: string | null;
  last_tracked_at?: string | null;
  pickup_scheduled_date?: string | null;
  last_error?: string | null;
  created_at: string;
  updated_at: string;
  orders: ShipmentOrderRef[];
}

export interface ReadyToShipGroup {
  group_key: string;
  brand_id: string;
  brand_slug?: string | null;
  brand_name?: string | null;
  payment_method: string;
  ship_to: ShipToPreview;
  order_ids: string[];
  order_numbers: string[];
  customer_name?: string | null;
  order_count: number;
  total_amount: string;
}

export interface ReadyToShipResponse {
  groups: ReadyToShipGroup[];
  total_groups: number;
  total_orders: number;
}

// ---- Office label printing ----
export type PrintJobStatus =
  | 'queued'
  | 'claimed'
  | 'printing'
  | 'printed'
  | 'failed'
  | 'cancelled';

export interface PrintJob {
  id: string;
  shipment_id: string;
  status: PrintJobStatus;
  printer_name?: string | null;
  attempts: number;
  last_error?: string | null;
  created_at: string;
  claimed_at?: string | null;
  printed_at?: string | null;
}

export interface PrinterStatus {
  online: boolean;
  printer_name?: string | null;
  last_seen?: string | null;
}

// ---- Logistics cockpit stats ----
export interface ShipmentExceptionCounts {
  failed: number;
  rto: number;
  pickup_overdue: number;
  in_transit_stale: number;
}

export interface ShipmentDeliveryPerf {
  delivered_30d: number;
  avg_delivery_days?: number | null;
  on_time_pct?: number | null;
  rto_rate_pct?: number | null;
}

export interface ShipmentStats {
  counts_by_status: Record<string, number>;
  exceptions: ShipmentExceptionCounts;
  in_flight_value: string;
  delivery_perf: ShipmentDeliveryPerf;
}

export interface WalletInfo {
  balance_amount: string;
  currency: string;
  low_balance: boolean;
}
