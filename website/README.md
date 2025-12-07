# CarbonCraft Next.js Frontend

Premium metal credit card customization e-commerce platform, migrated from React (CRA) to Next.js 15 App Router.

## Tech Stack

- **Framework:** Next.js 16 (App Router)
- **Styling:** Tailwind CSS v4
- **Language:** TypeScript
- **Animations:** Framer Motion
- **Payments:** Razorpay
- **Backend:** Laravel Dashboard API

## Getting Started

```bash
# Install dependencies
npm install

# Run development server
npm run dev

# Build for production
npm run build

# Start production server
npm run start
```

Open [http://localhost:3000](http://localhost:3000) to view the site.

## Environment Variables

Copy `.env.example` to `.env.local` and configure:

```env
# API Configuration
API_BASE_URL=http://localhost:8000/api/v1
LARAVEL_API_KEY=your-api-key

# Razorpay
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_test_xxx
RAZORPAY_KEY_SECRET=your-secret

# Analytics
NEXT_PUBLIC_GA_MEASUREMENT_ID=G-xxx
NEXT_PUBLIC_META_PIXEL_ID=xxx

# Site
NEXT_PUBLIC_SITE_URL=https://carboncraft.in
```

## Project Structure

```
app/
├── layout.tsx              # Root layout with fonts, metadata, analytics
├── page.tsx                # Homepage
├── products/               # Product catalog
├── product/[slug]/         # Dynamic product pages (85 products)
├── order/[token]/          # Token-based order pages
├── faq/                    # FAQ with accordion
├── contact/                # Contact page
├── schedule/               # Video call scheduling
├── security/               # Security information
├── privacy-policy/         # Privacy policy
├── terms-of-service/       # Terms of service
├── refund-policy/          # Refund policy
├── order-confirmation/     # Order success page
├── sitemap.ts              # Dynamic sitemap (94 URLs)
├── robots.ts               # Dynamic robots.txt
└── api/                    # API routes
    ├── payment/            # Razorpay integration
    ├── orders/             # Order creation
    ├── token-order/        # Token order submission
    └── files/              # File upload

components/
├── home/                   # Homepage sections
├── product/                # Product components
├── order/                  # Order form components
├── layout/                 # Header, Footer
├── analytics/              # GA4, Meta Pixel
└── providers/              # Context providers

lib/
├── products.ts             # Product data & helpers
├── config.ts               # API configuration
├── analytics.ts            # Event tracking
└── gtag.ts                 # GA4 helpers
```

## Routes

### Static Pages (Pre-rendered)
- `/` - Homepage
- `/products` - Product catalog
- `/faq` - Frequently asked questions
- `/contact` - Contact information
- `/schedule` - Video call booking
- `/security` - Security information
- `/privacy-policy` - Privacy policy
- `/terms-of-service` - Terms of service
- `/refund-policy` - Refund policy
- `/order-confirmation` - Order success

### Dynamic Pages
- `/product/[slug]` - 85 product pages (SSG)
- `/order/[token]` - Token-based orders (SSR)

### SEO Files
- `/sitemap.xml` - 94 URLs
- `/robots.txt` - Crawler rules

### Redirects (301)
- `/productsPage` → `/products`
- `/privacyPolicy` → `/privacy-policy`
- `/termsOfService` → `/terms-of-service`
- `/refundPolicy` → `/refund-policy`
- `/scheduleAppt` → `/schedule`

## Features

- Server-side rendering for product pages
- Static generation for 85 product pages
- Razorpay payment integration
- Google Analytics 4 + Meta Pixel tracking
- E-commerce event tracking (view_item, add_to_cart, purchase)
- Dynamic sitemap with all products
- SEO-optimized metadata per page
- Structured data (Organization, Product, FAQ schemas)
- Responsive design (mobile-first)
- Framer Motion animations
- Image optimization with next/image

## Build Stats

- **Total Pages:** 105
- **Static Pages:** 97
- **Dynamic Routes:** 2
- **API Routes:** 5
- **Product Pages:** 85
- **Sitemap URLs:** 94

## Deployment

```bash
# Build
npm run build

# Start
npm run start
```

Compatible with:
- Vercel (recommended)
- Docker
- Any Node.js hosting

## Migration Notes

Migrated from React CRA to Next.js 15:
- react-router-dom → Next.js App Router
- react-helmet-async → Next.js Metadata API
- Custom image loading → next/image
- Client-side routing → Server Components + Client Components
- Static files → Dynamic sitemap/robots
