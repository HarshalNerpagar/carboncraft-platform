// Token Order Types

export interface TokenData {
  id: string;
  token: string;
  customer_name?: string;
  customer_phone?: string;
  agent_name?: string;
  notes?: string;
  total_amount: number;
  advance_amount: number;
  status: "pending" | "completed" | "expired";
  expires_at: string;
  created_at: string;
}

export interface TokenOrderFormData {
  customer_name: string;
  whatsapp_number: string;
  service: "diy" | "full-service";
  selected_color: string;
  name_position: "front" | "back";
  requirements: string;
  needs_pickup: boolean;
}

export interface TokenOrderSuccess {
  order_number: string;
  total_amount: number;
  paid_amount: number;
  remaining_amount: number;
  delivery_date: string;
}

export interface TokenServiceOption {
  id: "diy" | "full-service";
  name: string;
  description: string;
  delivery: string;
  icon: string;
  popular: boolean;
}

export interface TokenColorOption {
  id: string;
  name: string;
  emoji: string;
}

// Service options for token orders
export const tokenServiceOptions: TokenServiceOption[] = [
  {
    id: "diy",
    name: "DIY Method",
    description: "We send you the metal card, you transfer the chip yourself",
    delivery: "4-5 days",
    icon: "🔧",
    popular: true,
  },
  {
    id: "full-service",
    name: "Full Service",
    description: "Send us your card, we handle everything professionally",
    delivery: "10-12 days",
    icon: "👨‍💼",
    popular: false,
  },
];

// Color options for token orders
export const tokenColorOptions: TokenColorOption[] = [
  { id: "black", name: "Matte Black", emoji: "⬛" },
  { id: "brass", name: "Brass", emoji: "🟡" },
  { id: "carbon", name: "Carbon Fiber", emoji: "⬜" },
  { id: "rainbow", name: "Rainbow Chrome", emoji: "🌈" },
  { id: "mirror-gold", name: "Mirror Gold", emoji: "✨" },
  { id: "mirror-black", name: "Mirror Black", emoji: "🖤" },
  { id: "brushed-gold", name: "Brushed Gold", emoji: "💛" },
  { id: "silver", name: "Silver", emoji: "⚪" },
];
