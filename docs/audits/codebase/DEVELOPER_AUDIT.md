# CarbonCraft Developer Audit Document

**Generated:** December 2025
**Stack:** Next.js 16 | React 19 | TypeScript 5 | Tailwind CSS 4
**Purpose:** Premium metal credit card customization e-commerce platform

---

## Table of Contents

1. [Quick Start](#1-quick-start)
2. [Project Structure](#2-project-structure)
3. [Architecture Overview](#3-architecture-overview)
4. [Component System](#4-component-system)
5. [API Routes](#5-api-routes)
6. [Data Flow Patterns](#6-data-flow-patterns)
7. [State Management](#7-state-management)
8. [Styling System](#8-styling-system)
9. [Validation & Security](#9-validation--security)
10. [Analytics & Monitoring](#10-analytics--monitoring)
11. [Payment Integration](#11-payment-integration)
12. [Configuration](#12-configuration)
13. [Performance Optimizations](#13-performance-optimizations)
14. [Developer Workflow](#14-developer-workflow)
15. [Common Tasks](#15-common-tasks)
16. [Troubleshooting](#16-troubleshooting)

---

## 1. Quick Start

### Prerequisites
- Node.js 18.17+
- npm 9.x+
- Access to Laravel backend (optional for development)

### Installation

```bash
# Clone and install
cd NextJS_frontend
npm install

# Copy environment variables
cp .env.example .env.local

# Start development server
npm run dev
```

### Environment Variables (Minimum Required)

```env
# .env.local
NEXT_PUBLIC_SITE_URL=http://localhost:3000
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_test_XXXXXXXXXX
RAZORPAY_KEY_SECRET=your_secret_key
API_BASE_URL=http://localhost:8000/api/v1
```

### Available Scripts

| Command | Description |
|---------|-------------|
| `npm run dev` | Start development server (port 3000) |
| `npm run build` | Production build |
| `npm run start` | Start production server |
| `npm run lint` | Run ESLint |

---

## 2. Project Structure

```
NextJS_frontend/
├── app/                          # Next.js App Router
│   ├── layout.tsx               # Root layout (fonts, providers, analytics)
│   ├── page.tsx                 # Homepage
│   ├── globals.css              # Global styles & Tailwind theme
│   ├── error.tsx                # Global error boundary
│   ├── loading.tsx              # Global loading skeleton
│   ├── robots.ts                # Dynamic robots.txt
│   ├── sitemap.ts               # Dynamic sitemap.xml
│   │
│   ├── api/                     # API Route Handlers
│   │   ├── payment/
│   │   │   ├── create-order/    # POST: Create Razorpay order
│   │   │   └── verify/          # POST: Verify payment signature
│   │   ├── orders/
│   │   │   └── create/          # POST: Create order in backend
│   │   ├── products/            # GET: Product data for AI crawlers
│   │   ├── health/              # GET: Health check endpoint
│   │   ├── files/
│   │   │   └── upload/          # POST: File upload proxy
│   │   └── token-order/
│   │       └── submit/          # POST: Token-based order submission
│   │
│   ├── products/                # Product listing page
│   ├── product/[slug]/          # Dynamic product detail page
│   ├── order/[token]/           # Token-based order page
│   ├── order-confirmation/      # Order success page
│   ├── faq/                     # FAQ page
│   ├── contact/                 # Contact page
│   ├── schedule/                # Calendly scheduling
│   ├── security/                # Security info page
│   ├── privacy-policy/          # Privacy policy
│   ├── terms-of-service/        # Terms of service
│   └── refund-policy/           # Refund policy
│
├── components/                   # React Components
│   ├── home/                    # Homepage sections
│   │   ├── HeroSection.tsx
│   │   ├── BestsellerSection.tsx
│   │   ├── HowItWorks.tsx
│   │   ├── TrustSection.tsx
│   │   ├── SecuritySection.tsx
│   │   ├── HomeFAQ.tsx
│   │   ├── Testimonials.tsx
│   │   ├── FinalCTA.tsx
│   │   └── StickyCTA.tsx
│   │
│   ├── order/                   # Order form components
│   │   ├── StreamlinedOrderForm.tsx  # Main multi-step form
│   │   ├── OrderConfirmation.tsx
│   │   ├── FileUpload.tsx
│   │   ├── AudioRecorder.tsx
│   │   └── types.ts
│   │
│   ├── product/                 # Product display components
│   │   ├── ProductGallery.tsx
│   │   ├── ProductInfo.tsx
│   │   ├── ProductFAQ.tsx
│   │   ├── TrustSignals.tsx
│   │   ├── OrderButton.tsx
│   │   └── QuantitySelector.tsx
│   │
│   ├── products/                # Products page components
│   │   ├── ProductCard.tsx
│   │   ├── ProductGrid.tsx
│   │   ├── ProductFilters.tsx
│   │   └── ProductsPageClient.tsx
│   │
│   ├── layout/                  # Layout components
│   │   ├── Header.tsx           # Navigation + mobile menu
│   │   └── Footer.tsx
│   │
│   ├── ui/                      # UI utilities
│   │   ├── Timeline.tsx         # Framer Motion timeline
│   │   └── TrustpilotWidget.tsx
│   │
│   ├── providers/               # Context providers
│   │   └── Providers.tsx        # LazyMotion + ExpandedProvider
│   │
│   └── analytics/               # Analytics components
│       ├── AnalyticsProvider.tsx
│       ├── GoogleAnalytics.tsx
│       └── MetaPixel.tsx
│
├── context/                      # React Context
│   └── ExpandedContext.tsx      # Mobile menu state
│
├── lib/                          # Utilities & Configuration
│   ├── api-config.ts            # API endpoints configuration
│   ├── analytics.ts             # GA4 + Meta Pixel tracking
│   ├── gtag.ts                  # Google Analytics helpers
│   ├── vitals.ts                # Core Web Vitals tracking
│   ├── validations.ts           # Zod validation schemas
│   ├── rate-limit.ts            # Rate limiting utility
│   ├── products.ts              # Product data & types
│   ├── products.json            # Static product data
│   ├── image-sizes.ts           # Image optimization config
│   ├── motion.ts                # Framer Motion lazy loading
│   └── utils.ts                 # Helper functions (cn, etc.)
│
├── public/                       # Static assets
│   ├── images/                  # Product images, logos
│   ├── animations/              # Lottie JSON animations
│   └── llms.txt                 # AI crawler information
│
├── middleware.ts                 # CSP headers middleware
├── instrumentation.ts            # Sentry initialization
├── next.config.ts               # Next.js configuration
├── sentry.client.config.ts      # Sentry client config
├── sentry.server.config.ts      # Sentry server config
├── sentry.edge.config.ts        # Sentry edge config
├── tsconfig.json                # TypeScript configuration
├── package.json                 # Dependencies
├── DEPLOYMENT.md                # Deployment guide
└── PERFORMANCE-BASELINE.md      # Performance metrics
```

---

## 3. Architecture Overview

### 3.1 Tech Stack

| Layer | Technology | Version |
|-------|------------|---------|
| Framework | Next.js (App Router) | 16.0.6 |
| UI Library | React | 19.2.0 |
| Language | TypeScript | 5.x |
| Styling | Tailwind CSS | 4.1.17 |
| Animations | Framer Motion | 12.23.25 |
| Validation | Zod | 4.1.13 |
| Payment | Razorpay | 2.9.6 |
| Error Tracking | Sentry | Latest |

### 3.2 Component Hierarchy

```
RootLayout (app/layout.tsx)
├── <head>
│   ├── Fonts (Playfair, Inter, Montserrat)
│   ├── Preconnects & DNS Prefetch
│   └── Structured Data (Organization, WebSite)
│
└── <body>
    └── Providers
        └── LazyMotion (Framer Motion)
            └── ExpandedProvider (Mobile menu state)
                └── AnalyticsProvider
                    ├── Header
                    ├── <main>{children}</main>
                    ├── Footer
                    ├── GoogleAnalytics
                    ├── MetaPixel
                    └── WebVitalsMonitor
```

### 3.3 Page Types

| Type | Example | Rendering |
|------|---------|-----------|
| Static (○) | `/faq`, `/contact` | Pre-rendered at build |
| SSG (●) | `/product/[slug]` | Generated at build with params |
| Dynamic (ƒ) | `/api/*`, `/order/[token]` | Server-rendered on request |

---

## 4. Component System

### 4.1 Component Patterns

**Server Components (Default)**
```typescript
// app/products/page.tsx
export default function ProductsPage() {
  // Can use async/await, access server-only APIs
  return <ProductsPageClient />;
}
```

**Client Components**
```typescript
// components/home/HeroSection.tsx
"use client";

import { useState, useEffect } from "react";
import { m } from "framer-motion";

export default function HeroSection() {
  const [mounted, setMounted] = useState(false);
  // Client-side logic here
}
```

### 4.2 Animation Pattern

Uses `m` component from framer-motion (via LazyMotion):

```typescript
import { m } from "framer-motion";
import { domMax } from "framer-motion/dom";

// In component:
<m.div
  initial={{ opacity: 0, y: 20 }}
  whileInView={{ opacity: 1, y: 0 }}
  viewport={{ once: true }}
  transition={{ duration: 0.5 }}
>
  {content}
</m.div>
```

### 4.3 Image Pattern

```typescript
import Image from "next/image";
import { IMAGE_SIZES } from "@/lib/image-sizes";

<Image
  src={product.images.main}
  alt={product.name}
  fill
  sizes={IMAGE_SIZES.productCard}
  className="object-cover"
  placeholder="blur"
  blurDataURL={BLUR_DATA_URL}
/>
```

---

## 5. API Routes

### 5.1 Route Structure

All API routes follow this pattern:

```typescript
// app/api/[route]/route.ts
import { NextResponse } from "next/server";
import { getClientIP, checkRateLimit, rateLimiters } from "@/lib/rate-limit";
import { validateRequest, someSchema } from "@/lib/validations";

export async function POST(request: Request) {
  // 1. Rate limiting
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.order, 5, ip);
  if (!allowed) return response;

  try {
    // 2. Parse and validate request
    const body = await request.json();
    const validation = validateRequest(someSchema, body);
    if (!validation.success) {
      return NextResponse.json(
        validationErrorResponse(validation.errors),
        { status: 400 }
      );
    }

    // 3. Business logic
    const result = await doSomething(validation.data);

    // 4. Return response
    return NextResponse.json({ success: true, data: result });
  } catch (error) {
    console.error("Error:", error);
    return NextResponse.json(
      { error: "Internal server error" },
      { status: 500 }
    );
  }
}
```

### 5.2 Available Endpoints

| Method | Endpoint | Rate Limit | Purpose |
|--------|----------|------------|---------|
| POST | `/api/payment/create-order` | 10/min | Create Razorpay order |
| POST | `/api/payment/verify` | 10/min | Verify payment signature |
| POST | `/api/orders/create` | 5/min | Create order in backend |
| POST | `/api/token-order/submit` | 5/min | Submit token-based order |
| POST | `/api/files/upload` | 3/min | Upload files |
| GET | `/api/products` | - | Get product data |
| GET | `/api/health` | - | Health check |

### 5.3 Error Response Format

```json
{
  "error": "Validation failed",
  "message": "Please check your input and try again",
  "details": [
    "customerName: Name must be at least 2 characters",
    "whatsappNumber: Invalid phone number format"
  ]
}
```

---

## 6. Data Flow Patterns

### 6.1 Payment Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                        PAYMENT FLOW                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  User clicks "Buy Now"                                          │
│         │                                                        │
│         ▼                                                        │
│  StreamlinedOrderForm opens                                     │
│         │                                                        │
│         ▼                                                        │
│  User fills form (name, phone, options)                         │
│         │                                                        │
│         ▼                                                        │
│  POST /api/payment/create-order                                 │
│  ┌─────────────────────────────────────┐                        │
│  │ Request:                            │                        │
│  │ { amount: 2999, currency: "INR" }   │                        │
│  │                                     │                        │
│  │ Response:                           │                        │
│  │ { id, amount, currency, key_id }    │                        │
│  └─────────────────────────────────────┘                        │
│         │                                                        │
│         ▼                                                        │
│  Razorpay Checkout Modal opens                                  │
│         │                                                        │
│         ▼                                                        │
│  User completes payment                                         │
│         │                                                        │
│         ▼                                                        │
│  Razorpay callback returns:                                     │
│  { razorpay_order_id, razorpay_payment_id, razorpay_signature } │
│         │                                                        │
│         ▼                                                        │
│  POST /api/payment/verify                                       │
│  ┌─────────────────────────────────────┐                        │
│  │ HMAC-SHA256 verification:           │                        │
│  │ hash(order_id|payment_id) == sig    │                        │
│  └─────────────────────────────────────┘                        │
│         │                                                        │
│         ▼                                                        │
│  POST /api/orders/create                                        │
│  ┌─────────────────────────────────────┐                        │
│  │ Creates order in Laravel backend    │                        │
│  │ Returns: order_id, order_number     │                        │
│  └─────────────────────────────────────┘                        │
│         │                                                        │
│         ▼                                                        │
│  Redirect to /order-confirmation                                │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 6.2 Product Data Flow

```
Products Source (lib/products.json)
         │
         ▼
getAllProducts() → Product[]
         │
         ├──→ getProductsByCategory("metal" | "plastic" | "tapnpay")
         │
         ├──→ getProductBySlug(slug) → Product | undefined
         │
         └──→ getCategoryForProduct(product) → Category
```

### 6.3 Analytics Event Flow

```typescript
// User action triggers tracking
trackViewProduct(product);

// Sends to both platforms
function trackViewProduct(product: Product) {
  // GA4: view_item event
  trackEvent("view_item", {
    currency: "INR",
    value: product.final_price,
    items: [{ item_id, item_name, ... }]
  });

  // Meta Pixel: ViewContent event
  trackPixelEvent("ViewContent", {
    content_type: "product",
    content_ids: [product._id],
    value: product.final_price,
    currency: "INR"
  });
}
```

---

## 7. State Management

### 7.1 Context Pattern

**ExpandedContext** - Mobile menu state

```typescript
// context/ExpandedContext.tsx
interface ExpandedContextType {
  expanded: boolean;
  setExpanded: Dispatch<SetStateAction<boolean>>;
}

// Usage in component:
const { expanded, setExpanded } = useExpanded();
```

### 7.2 Component State Examples

**Header Navigation**
```typescript
const [menuOpen, setMenuOpen] = useState(false);
const [messageIndex, setMessageIndex] = useState(0);

// Announcement carousel
useEffect(() => {
  const interval = setInterval(() => {
    setMessageIndex((prev) => (prev + 1) % messages.length);
  }, 3000);
  return () => clearInterval(interval);
}, []);
```

**Order Form**
```typescript
const [formData, setFormData] = useState({
  service: "diy",
  color: "black",
  namePosition: "front",
  requirements: "",
});

const [paymentOption, setPaymentOption] = useState("full-payment");
const [isProcessing, setIsProcessing] = useState(false);
```

### 7.3 No Global State Library

This project intentionally avoids Redux/Zustand/Recoil to:
- Keep bundle size minimal
- Reduce complexity for the app's scope
- Leverage React's built-in state management

---

## 8. Styling System

### 8.1 Tailwind CSS v4 Configuration

```css
/* app/globals.css */
@import "tailwindcss";

@theme {
  /* Brand Colors */
  --color-brand-gold: #DDBE64;
  --color-brand-gold-light: #E8D08A;
  --color-brand-gold-dark: #C5A84A;

  /* Gray Scale */
  --color-gray-50: #fafafa;
  --color-gray-900: #0a0a0a;

  /* Text Colors */
  --color-text-primary: #FFFFFF;
  --color-text-secondary: #D1D5DB;
  --color-text-muted: #9CA3AF;

  /* Font Families */
  --font-display: var(--font-display), serif;
  --font-body: var(--font-body), sans-serif;
  --font-ui: var(--font-ui), sans-serif;
}
```

### 8.2 Custom CSS Classes

```css
/* Premium button with gold gradient */
.btn-premium {
  @apply relative overflow-hidden rounded-full px-6 py-3
         bg-gradient-to-r from-brand-gold to-brand-gold-light
         text-black font-ui font-semibold
         transition-all duration-300
         hover:shadow-[0_0_30px_rgba(221,190,100,0.4)]
         hover:scale-105;
}

/* Glassmorphic effect */
.glass {
  @apply bg-white/10 backdrop-blur-md
         border border-white/20 rounded-2xl;
}

/* Gold gradient text */
.text-gradient-gold {
  @apply bg-gradient-to-r from-brand-gold via-brand-gold-light to-brand-gold
         bg-clip-text text-transparent;
}
```

### 8.3 Responsive Utilities

```css
/* Mobile-only content */
.hide-desktop {
  @media (min-width: 769px) {
    display: none !important;
  }
}

/* Desktop-only content */
.hide-mobile {
  @media (max-width: 768px) {
    display: none !important;
  }
}
```

### 8.4 Class Merging Utility

```typescript
// lib/utils.ts
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// Usage:
<div className={cn(
  "base-classes",
  isActive && "active-classes",
  className
)} />
```

---

## 9. Validation & Security

### 9.1 Zod Validation Schemas

```typescript
// lib/validations.ts

// Phone number validation
const phoneNumberSchema = z
  .string()
  .min(10, "Phone number must be at least 10 digits")
  .max(15, "Phone number must be at most 15 digits")
  .regex(/^[+]?[\d\s-]+$/, "Invalid phone number format");

// Order creation schema
export const createOrderSchema = z.object({
  customerName: z.string()
    .min(2, "Name must be at least 2 characters")
    .max(100)
    .regex(/^[a-zA-Z\s'-]+$/, "Name can only contain letters"),
  whatsappNumber: phoneNumberSchema,
  email: z.string().email().optional(),
  service: z.enum(["diy", "full-service", "premium"]),
  selectedColor: z.enum(["black", "gold", "silver", "rose-gold"]),
  namePosition: z.enum(["front", "back", "both", "none"]),
  requirements: z.string().max(1000).optional(),
  // ... more fields
});
```

### 9.2 Rate Limiting

```typescript
// lib/rate-limit.ts

// Pre-configured limiters
export const rateLimiters = {
  payment: rateLimit({ interval: 60000 }),  // 10/min
  order: rateLimit({ interval: 60000 }),    // 5/min
  upload: rateLimit({ interval: 60000 }),   // 3/min
};

// Usage in API route
const ip = getClientIP(request);
const { allowed, response } = checkRateLimit(
  rateLimiters.payment,
  10,  // max requests
  ip
);
if (!allowed) return response;
```

### 9.3 Security Headers (next.config.ts)

| Header | Value | Purpose |
|--------|-------|---------|
| Strict-Transport-Security | max-age=31536000 | Force HTTPS |
| X-Frame-Options | SAMEORIGIN | Prevent clickjacking |
| X-Content-Type-Options | nosniff | Prevent MIME sniffing |
| Referrer-Policy | strict-origin-when-cross-origin | Control referrer |
| Permissions-Policy | camera=(), microphone=(self) | Limit browser features |

### 9.4 CSP Middleware

```typescript
// middleware.ts
const cspDirectives = {
  "script-src": [
    "'self'",
    "'unsafe-inline'",  // Required for Next.js
    "checkout.razorpay.com",
    "*.google-analytics.com",
    "*.facebook.net",
  ],
  "style-src": ["'self'", "'unsafe-inline'", "fonts.googleapis.com"],
  "img-src": ["'self'", "https:", "data:", "blob:"],
  // ... more directives
};
```

---

## 10. Analytics & Monitoring

### 10.1 Google Analytics 4

**Key Events Tracked:**
| Event | Trigger | Data |
|-------|---------|------|
| `view_item` | Product page view | product_id, price |
| `add_to_cart` | Order form open | product_id, price |
| `begin_checkout` | Payment initiated | cart_value |
| `purchase` | Order complete | order_id, total |
| `generate_lead` | Form submission | form_name |

### 10.2 Meta Pixel

**Standard Events:**
- `ViewContent` - Product viewed
- `AddToCart` - Added to cart
- `InitiateCheckout` - Checkout started
- `Purchase` - Order completed

### 10.3 Core Web Vitals

```typescript
// lib/vitals.ts
// Tracks: LCP, CLS, INP, FCP, TTFB

initWebVitals();  // Called in AnalyticsProvider

// Thresholds
const THRESHOLDS = {
  LCP: { good: 2500, needsImprovement: 4000 },
  CLS: { good: 0.1, needsImprovement: 0.25 },
  INP: { good: 200, needsImprovement: 500 },
};
```

### 10.4 Sentry Error Tracking

```typescript
// sentry.client.config.ts
Sentry.init({
  dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
  tracesSampleRate: 0.1,          // 10% of transactions
  replaysOnErrorSampleRate: 1.0,  // 100% of errors
  ignoreErrors: [
    "NetworkError",
    "AbortError",
    "ResizeObserver loop",
  ],
});
```

---

## 11. Payment Integration

### 11.1 Razorpay Setup

**Test Credentials (Development):**
```env
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_test_XXXXXXXXXX
RAZORPAY_KEY_SECRET=your_test_secret
```

**Live Credentials (Production):**
```env
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_live_XXXXXXXXXX
RAZORPAY_KEY_SECRET=your_live_secret
```

### 11.2 Payment Flow Code

```typescript
// 1. Create order
const response = await fetch("/api/payment/create-order", {
  method: "POST",
  body: JSON.stringify({ amount: 2999, currency: "INR" }),
});
const { id, amount, currency, key_id } = await response.json();

// 2. Open Razorpay checkout
const options = {
  key: key_id,
  amount: amount,
  currency: currency,
  order_id: id,
  handler: async function(response) {
    // 3. Verify payment
    const verification = await fetch("/api/payment/verify", {
      method: "POST",
      body: JSON.stringify({
        razorpay_order_id: response.razorpay_order_id,
        razorpay_payment_id: response.razorpay_payment_id,
        razorpay_signature: response.razorpay_signature,
      }),
    });

    if (verification.success) {
      // 4. Create order
      await fetch("/api/orders/create", { ... });
    }
  },
};

const razorpay = new Razorpay(options);
razorpay.open();
```

### 11.3 Signature Verification

```typescript
// app/api/payment/verify/route.ts
import crypto from "crypto";

const expectedSignature = crypto
  .createHmac("sha256", RAZORPAY_KEY_SECRET)
  .update(`${razorpay_order_id}|${razorpay_payment_id}`)
  .digest("hex");

const isValid = expectedSignature === razorpay_signature;
```

---

## 12. Configuration

### 12.1 Environment Variables

**Public (Browser-accessible):**
```env
NEXT_PUBLIC_SITE_URL=https://carboncraft.in
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_live_xxx
NEXT_PUBLIC_GA_MEASUREMENT_ID=G-XXXXXXXXXX
NEXT_PUBLIC_META_PIXEL_ID=XXXXXXXXXX
NEXT_PUBLIC_ENABLE_ANALYTICS=true
NEXT_PUBLIC_SENTRY_DSN=https://xxx@sentry.io/xxx
```

**Server-only (Never exposed to browser):**
```env
RAZORPAY_KEY_SECRET=your_secret
LARAVEL_API_KEY=your_api_key
API_BASE_URL=https://dashboard.carboncraft.in/api/v1
SENTRY_AUTH_TOKEN=your_token
```

### 12.2 API Configuration

```typescript
// lib/api-config.ts
export const API_ENDPOINTS = {
  PRODUCTS: `${API_BASE_URL}/products`,
  CREATE_ORDER: `${API_BASE_URL}/orders/create`,
  UPLOAD_FILES: `${API_BASE_URL}/files/upload`,
};
```

### 12.3 Product Pricing

```typescript
// lib/products.ts
const PRICING = {
  metal: { base: 4599, sale: 2999, discount: 37 },
  plastic: { base: 2599, sale: 999, discount: 62 },
  tapnpay: { base: 11599, sale: 7999, discount: 31 },
};
```

---

## 13. Performance Optimizations

### 13.1 Image Optimization

```typescript
// lib/image-sizes.ts
export const IMAGE_SIZES = {
  productCard: "(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw",
  productDetail: "(max-width: 768px) 100vw, 50vw",
  hero: "100vw",
};

export const BLUR_DATA_URL = "data:image/jpeg;base64,/9j/4AAQ...";
```

### 13.2 Framer Motion Lazy Loading

```typescript
// lib/motion.ts
export const loadFeatures = () =>
  import("framer-motion").then((mod) => mod.domMax);

// components/providers/Providers.tsx
<LazyMotion features={loadFeatures} strict>
  {children}
</LazyMotion>
```

### 13.3 Font Optimization

```typescript
// app/layout.tsx
const playfairDisplay = Playfair_Display({
  variable: "--font-display",
  subsets: ["latin"],
  weight: ["400", "600", "700"],  // Only needed weights
  display: "swap",                // Prevent FOIT
});
```

### 13.4 Build Output

| Metric | Value |
|--------|-------|
| Total Static Assets | ~1.8 MB |
| Largest JS Chunk | ~212 KB |
| Static Pages | 15 |
| SSG Pages | 85 |
| Dynamic Routes | 7 |

---

## 14. Developer Workflow

### 14.1 Creating a New Page

```typescript
// 1. Create page file
// app/new-page/page.tsx

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "New Page",
  description: "Description for SEO",
  alternates: { canonical: "/new-page" },
};

export default function NewPage() {
  return (
    <div className="min-h-screen bg-black">
      {/* Page content */}
    </div>
  );
}
```

### 14.2 Creating a New API Route

```typescript
// app/api/new-route/route.ts

import { NextResponse } from "next/server";
import { getClientIP, checkRateLimit, rateLimiters } from "@/lib/rate-limit";
import { validateRequest, newSchema } from "@/lib/validations";

export async function POST(request: Request) {
  // Rate limiting
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.order, 5, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();
    const validation = validateRequest(newSchema, body);

    if (!validation.success) {
      return NextResponse.json(
        { error: "Validation failed" },
        { status: 400 }
      );
    }

    // Business logic here

    return NextResponse.json({ success: true });
  } catch (error) {
    return NextResponse.json(
      { error: "Internal server error" },
      { status: 500 }
    );
  }
}
```

### 14.3 Creating a New Component

```typescript
// components/feature/NewComponent.tsx
"use client";

import { useState } from "react";
import { m } from "framer-motion";
import { cn } from "@/lib/utils";

interface NewComponentProps {
  title: string;
  className?: string;
}

export default function NewComponent({ title, className }: NewComponentProps) {
  const [isActive, setIsActive] = useState(false);

  return (
    <m.div
      initial={{ opacity: 0, y: 20 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true }}
      className={cn("p-6 bg-gray-900 rounded-xl", className)}
    >
      <h2 className="text-2xl font-display text-white">{title}</h2>
    </m.div>
  );
}
```

### 14.4 Adding Analytics Tracking

```typescript
// In component:
import { trackEvent, trackPixelEvent } from "@/lib/analytics";

function handleAction() {
  // Track in GA4
  trackEvent("action_name", {
    category: "User Engagement",
    value: 100,
  });

  // Track in Meta Pixel
  trackPixelEvent("CustomEvent", {
    content_name: "Action",
  });
}
```

---

## 15. Common Tasks

### 15.1 Adding a New Product

1. Add product to `lib/products.json`:
```json
{
  "_id": "unique_id",
  "id": 100,
  "name": "product_name",
  "price": 4599,
  "final_price": 2999,
  "discount_p": 37,
  "images": {
    "main": "/images/products/product_name/main.webp",
    "variants": [...]
  }
}
```

2. Add images to `public/images/products/product_name/`

3. Rebuild: `npm run build`

### 15.2 Updating Pricing

Edit `lib/products.ts`:
```typescript
// Metal Cards pricing
products.push({
  price: 4599,      // Original price
  final_price: 2999, // Sale price
  discount_p: 37,    // Discount percentage
});
```

### 15.3 Adding a New Form Field

1. Update Zod schema in `lib/validations.ts`:
```typescript
export const createOrderSchema = z.object({
  // existing fields...
  newField: z.string().min(1, "Required"),
});
```

2. Update form component:
```typescript
const [formData, setFormData] = useState({
  // existing fields...
  newField: "",
});
```

3. Update API route to handle new field.

### 15.4 Modifying CSP Headers

Edit `middleware.ts`:
```typescript
const cspDirectives = {
  "script-src": [
    // existing sources...
    "new-domain.com",
  ],
};
```

---

## 16. Troubleshooting

### 16.1 Common Issues

**Build Fails with TypeScript Error**
```bash
# Check TypeScript errors
npx tsc --noEmit

# Common fix: Update type definitions
npm update @types/react @types/node
```

**Rate Limit Hit During Development**
```typescript
// Temporarily increase limit in lib/rate-limit.ts
// or clear LRU cache by restarting dev server
```

**CSP Blocking External Resource**
1. Check browser console for CSP errors
2. Add domain to appropriate directive in `middleware.ts`
3. Restart dev server

**Payment Verification Failing**
1. Verify secret key in environment variables
2. Check signature format: `order_id|payment_id`
3. Ensure HMAC uses SHA256

### 16.2 Debug Commands

```bash
# Check environment variables
printenv | grep NEXT

# Analyze bundle size
npm run build -- --analyze

# Check for TypeScript errors
npx tsc --noEmit

# Lint code
npm run lint
```

### 16.3 Useful Endpoints for Testing

| Endpoint | Purpose |
|----------|---------|
| `/api/health` | System health check |
| `/api/products` | Product data verification |
| `/api/products?format=text` | Plain text product list |

---

## Additional Resources

- [Next.js 16 Documentation](https://nextjs.org/docs)
- [Tailwind CSS v4 Documentation](https://tailwindcss.com/docs)
- [Razorpay API Documentation](https://razorpay.com/docs/api/)
- [Framer Motion Documentation](https://www.framer.com/motion/)
- [Zod Documentation](https://zod.dev/)

---

## Contact

For questions about this codebase:
- Technical Issues: Check this documentation first
- Deployment Help: See `DEPLOYMENT.md`
- Performance: See `PERFORMANCE-BASELINE.md`

---

*Last Updated: December 2025*
