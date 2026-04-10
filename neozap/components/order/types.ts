import type { Product } from "@/lib/products";

export interface OrderFormData {
  service: "prepaid-metal" | "convert-credit";
  customerName: string;
  whatsappNumber: string;
  namePosition: "front" | "back";
  selectedColor: string;
  needsPickup: boolean;
  requirements: string;
  paymentOption: "full-payment" | "installments" | "cod";
}

export interface ServiceOption {
  id: "prepaid-metal" | "convert-credit";
  name: string;
  description: string;
  delivery: string;
  icon: string;
  popular: boolean;
  subtitle?: string;
  benefits?: string[];
  infoBox?: string;
}

export interface ColorOption {
  id: string;
  name: string;
  image: string;
}

export interface PaymentOption {
  id: "full-payment" | "installments" | "cod";
  name: string;
  description: string;
  timeline: Array<{
    step: string;
    action: string;
    icon: string;
  }>;
  price: number;
  payNow: number;
  payLater: number;
  total: number;
  savings: number;
  popular: boolean;
  icon: string;
  benefits: string[];
}

export interface BundlePricing {
  total: number;
  savings: number;
}

export interface StreamlinedOrderFormProps {
  isOpen: boolean;
  onClose: () => void;
  product: Product | null;
  quantity?: number;
  bundlePricing?: BundlePricing | null;
  totalPrice?: number;
}

export interface CompletedOrderData extends OrderFormData {
  product: Product | null;
  paymentDetails: PaymentOption;
  razorpayPaymentId: string;
  razorpayOrderId: string;
  razorpaySignature: string;
  paymentStatus: string;
  orderId: string;
  orderIdNumeric: string;
  deliveryDate?: string;
  timestamp: number;
}

export interface CheckoutFormData {
  fullName: string;
  phone: string;
  email: string;
  address: string;
  apartment: string;
  pincode: string;
  city: string;
  state: string;
  saveInfo: boolean;
  pickupSameAsDelivery: boolean;
  deliveryAddress: string;
  deliveryApartment: string;
  deliveryPincode: string;
  deliveryCity: string;
  deliveryState: string;
  paymentMethod: "online" | "cod";
}

// Service options
export const serviceOptions: ServiceOption[] = [
  {
    id: "prepaid-metal",
    name: "Get NeoZAP Prepaid Metal Card",
    subtitle: "Powered by RuPay",
    description: "A premium metal prepaid card with NFC tap-to-pay",
    delivery: "4-5 days",
    icon: "card",
    popular: true,
    benefits: [
      "🛍️ Pay on card machines & websites",
      "🎁 Benefits worth ₹60,000 in NeoZAP App",
      "🤑 Get 4% Gold cashback on your spends",
      "🍿 Get 2 FREE Movie Tickets",
    ],
    infoBox:
      "ℹ️ NFC payments are not compatible with metal cards.",
  },
  {
    id: "convert-credit",
    name: "Convert your existing card to Metal Card",
    description:
      "Send us your card, we handle everything professionally",
    delivery: "10-12 days",
    icon: "convert",
    popular: false,
    benefits: [
      "🍿 FREE Movie Tickets worth ₹300",
      "💳 Works like your existing payment card",
    ],
  },
];

// Color options
export const colorOptions: ColorOption[] = [
  {
    id: "black",
    name: "Matte Black",
    image: "/images/colors/black.png",
  },
  {
    id: "brass",
    name: "Brass",
    image: "/images/colors/brass.png",
  },
  {
    id: "carbon",
    name: "Carbon Fiber",
    image: "/images/colors/carbon_fiber.png",
  },
  {
    id: "rainbow",
    name: "Rainbow Chrome",
    image: "/images/colors/rainbow_chrome.png",
  },
  {
    id: "mirror-gold",
    name: "Mirror Gold",
    image: "/images/colors/mirror_gold.png",
  },
  {
    id: "mirror-black",
    name: "Mirror Black",
    image: "/images/colors/mirror_black.png",
  },
  {
    id: "brushed-gold",
    name: "Brushed Gold",
    image: "/images/colors/brushed_gold.png",
  },
  {
    id: "silver",
    name: "Silver",
    image: "/images/colors/silver.png",
  },
];

// Base payment options
export const getBasePaymentOptions = (): PaymentOption[] => [
  {
    id: "full-payment",
    name: "Full Payment",
    description: "Pay once, save most, get fastest service",
    timeline: [
      { step: "Today", action: "Pay ₹2,999", icon: "credit-card" },
      { step: "Production", action: "Card making starts immediately", icon: "zap" },
      { step: "4-12 days", action: "Receive your premium card", icon: "package" },
    ],
    price: 2999,
    payNow: 2999,
    payLater: 0,
    total: 2999,
    savings: 12000,
    popular: true,
    icon: "wallet",
    benefits: ["Maximum savings", "Fastest processing", "No follow-up payments"],
  },
  {
    id: "installments",
    name: "2 Installments",
    description: "Pay ₹1,000 now, rest before shipping",
    timeline: [
      { step: "Today", action: "Pay ₹1,000", icon: "credit-card" },
      { step: "Production", action: "Card making starts", icon: "zap" },
      { step: "Before dispatch", action: "Pay ₹2,499 to ship", icon: "clipboard" },
      { step: "4-12 days", action: "Receive your card", icon: "package" },
    ],
    price: 3499,
    payNow: 1000,
    payLater: 2499,
    total: 3499,
    savings: 11500,
    popular: false,
    icon: "calendar",
    benefits: ["Lower upfront cost", "Start production immediately", "Pay before shipping"],
  },
  {
    id: "cod",
    name: "Cash on Delivery",
    description: "Pay ₹1,000 now, rest on delivery",
    timeline: [
      { step: "Today", action: "Pay ₹1,000", icon: "credit-card" },
      { step: "Production", action: "Card making starts", icon: "zap" },
      { step: "Delivery day", action: "Pay ₹2,999 to delivery agent", icon: "truck" },
      { step: "4-12 days", action: "Receive your card", icon: "package" },
    ],
    price: 3999,
    payNow: 1000,
    payLater: 2999,
    total: 3999,
    savings: 11000,
    popular: false,
    icon: "truck",
    benefits: ["Lowest upfront payment", "Pay on delivery", "Most convenient"],
  },
];
