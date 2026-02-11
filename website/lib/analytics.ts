// Analytics Event Tracking Functions
// Tracks events for Google Analytics 4 and Meta Pixel

import type { Product } from "@/lib/products";

// Type for Meta Pixel
declare global {
  interface Window {
    fbq: (
      command: "track" | "trackCustom" | "init",
      eventName: string,
      params?: Record<string, unknown>
    ) => void;
  }
}

// Generic event tracking for GA4
export function trackEvent(eventName: string, params?: Record<string, unknown>) {
  if (typeof window !== "undefined" && window.gtag) {
    window.gtag("event", eventName, params);
  }
}

// Generic event tracking for Meta Pixel
export function trackPixelEvent(
  eventName: string,
  params?: Record<string, unknown>
) {
  if (typeof window !== "undefined" && window.fbq) {
    window.fbq("track", eventName, params);
  }
}

// Track custom pixel event
export function trackCustomPixelEvent(
  eventName: string,
  params?: Record<string, unknown>
) {
  if (typeof window !== "undefined" && window.fbq) {
    window.fbq("trackCustom", eventName, params);
  }
}

// E-commerce: View Product
export function trackViewProduct(product: Product) {
  // GA4 view_item event
  trackEvent("view_item", {
    currency: "INR",
    value: product.final_price,
    items: [
      {
        item_id: product._id,
        item_name: product.name,
        item_category: "Metal Cards",
        price: product.final_price,
        quantity: 1,
      },
    ],
  });

  // Meta Pixel ViewContent event
  trackPixelEvent("ViewContent", {
    content_type: "product",
    content_ids: [product._id],
    content_name: product.name,
    value: product.final_price,
    currency: "INR",
  });
}

// E-commerce: Add to Cart
export function trackAddToCart(product: Product) {
  // GA4 add_to_cart event
  trackEvent("add_to_cart", {
    currency: "INR",
    value: product.final_price,
    items: [
      {
        item_id: product._id,
        item_name: product.name,
        item_category: "Metal Cards",
        price: product.final_price,
        quantity: 1,
      },
    ],
  });

  // Meta Pixel AddToCart event
  trackPixelEvent("AddToCart", {
    content_type: "product",
    content_ids: [product._id],
    content_name: product.name,
    value: product.final_price,
    currency: "INR",
  });
}

// E-commerce: Begin Checkout
export function trackBeginCheckout(product: Product, paymentMethod?: string) {
  // GA4 begin_checkout event
  trackEvent("begin_checkout", {
    currency: "INR",
    value: product.final_price,
    payment_type: paymentMethod,
    items: [
      {
        item_id: product._id,
        item_name: product.name,
        item_category: "Metal Cards",
        price: product.final_price,
        quantity: 1,
      },
    ],
  });

  // Meta Pixel InitiateCheckout event
  trackPixelEvent("InitiateCheckout", {
    content_type: "product",
    content_ids: [product._id],
    value: product.final_price,
    currency: "INR",
    num_items: 1,
  });
}

// E-commerce: Purchase Complete
export function trackPurchase(
  orderId: string,
  product: Product,
  totalAmount: number,
  paymentMethod?: string
) {
  // GA4 purchase event
  trackEvent("purchase", {
    transaction_id: orderId,
    currency: "INR",
    value: totalAmount,
    payment_type: paymentMethod,
    items: [
      {
        item_id: product._id,
        item_name: product.name,
        item_category: "Metal Cards",
        price: product.final_price,
        quantity: 1,
      },
    ],
  });

  // Meta Pixel Purchase event
  trackPixelEvent("Purchase", {
    content_type: "product",
    content_ids: [product._id],
    value: totalAmount,
    currency: "INR",
    num_items: 1,
  });
}

// E-commerce: Add Payment Info
export function trackAddPaymentInfo(paymentMethod: string, value: number) {
  trackEvent("add_payment_info", {
    currency: "INR",
    value,
    payment_type: paymentMethod,
  });

  trackPixelEvent("AddPaymentInfo", {
    value,
    currency: "INR",
  });
}

// Lead Generation: Form Submit
export function trackLeadGeneration(formName: string, value?: number) {
  trackEvent("generate_lead", {
    currency: "INR",
    value: value || 0,
    form_name: formName,
  });

  trackPixelEvent("Lead", {
    content_name: formName,
    value: value || 0,
    currency: "INR",
  });
}

// Contact: WhatsApp Click
export function trackWhatsAppClick(source: string) {
  trackEvent("contact", {
    method: "whatsapp",
    source,
  });

  trackCustomPixelEvent("WhatsAppClick", {
    source,
  });
}

// Navigation: Page View (for SPA navigation)
export function trackPageView(url: string, title?: string) {
  trackEvent("page_view", {
    page_path: url,
    page_title: title,
  });
}

// Engagement: Product Image View
export function trackImageView(productId: string, imageIndex: number) {
  trackEvent("view_item_image", {
    item_id: productId,
    image_index: imageIndex,
  });
}

// Engagement: Video Play
export function trackVideoPlay(productId: string, videoType: string) {
  trackEvent("video_start", {
    item_id: productId,
    video_type: videoType,
  });
}

// Engagement: Scroll Depth
export function trackScrollDepth(percentage: number) {
  trackEvent("scroll", {
    percent_scrolled: percentage,
  });
}

// Error Tracking
export function trackError(errorType: string, errorMessage: string) {
  trackEvent("exception", {
    description: `${errorType}: ${errorMessage}`,
    fatal: false,
  });
}

// Form Tracking: Step Completion
export function trackFormStep(formName: string, stepNumber: number, stepName: string) {
  trackEvent("form_step", {
    form_name: formName,
    step_number: stepNumber,
    step_name: stepName,
  });
}

// File Upload Tracking
export function trackFileUpload(fileType: string, fileCount: number) {
  trackEvent("file_upload", {
    file_type: fileType,
    file_count: fileCount,
  });
}

// Token Order Tracking
export function trackTokenOrderStart(token: string) {
  trackEvent("token_order_start", {
    token_id: token,
  });

  trackCustomPixelEvent("TokenOrderStart", {
    token_id: token,
  });
}

export function trackTokenOrderComplete(token: string, orderId: string, value: number) {
  trackEvent("token_order_complete", {
    token_id: token,
    order_id: orderId,
    value,
    currency: "INR",
  });

  trackPixelEvent("Purchase", {
    content_type: "token_order",
    content_ids: [token],
    value,
    currency: "INR",
  });
}
