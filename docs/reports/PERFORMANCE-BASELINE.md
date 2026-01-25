# CarbonCraft Performance Baseline

Generated: December 2025

## Build Output Summary

| Metric | Value |
|--------|-------|
| Total Static Assets | 1.8 MB |
| Largest JS Chunk | 212 KB |
| Total Pages | 107 |
| Static Pages | 15 |
| SSG Pages | 85 (product/[slug]) |
| Dynamic Pages | 7 (API routes) |

## Route Analysis

### Static Pages (○)
Pre-rendered at build time:
- `/` - Homepage
- `/products` - Product catalog
- `/faq` - FAQ page
- `/contact` - Contact page
- `/privacy-policy`, `/terms-of-service`, `/refund-policy`
- `/security`, `/schedule`
- `/order-confirmation`
- `/robots.txt`, `/sitemap.xml`

### SSG Pages (●)
Generated at build time with dynamic routes:
- `/product/[slug]` - 85 product pages

### Dynamic Pages (ƒ)
Server-rendered on demand:
- `/api/health` - Health check endpoint
- `/api/products` - Products API
- `/api/payment/*` - Payment endpoints
- `/api/orders/*` - Order endpoints
- `/order/[token]` - Token-based order page

## Bundle Size Breakdown

### Largest Chunks
| Size | Description |
|------|-------------|
| 212 KB | Main app bundle (framer-motion, React) |
| 132 KB | Secondary chunk |
| 112 KB | React core libraries |
| 92 KB | Component bundle |
| 84 KB | Page-specific code |

### Optimization Applied
- ✅ LazyMotion for framer-motion (reduced ~50KB)
- ✅ Optimized package imports (lucide-react, framer-motion)
- ✅ Console.log removal in production
- ✅ Modern image formats (WebP, AVIF)
- ✅ Font subsetting with display:swap

## Core Web Vitals Targets

| Metric | Target | Threshold |
|--------|--------|-----------|
| LCP (Largest Contentful Paint) | < 2.5s | Good |
| CLS (Cumulative Layout Shift) | < 0.1 | Good |
| INP (Interaction to Next Paint) | < 200ms | Good |
| FCP (First Contentful Paint) | < 1.8s | Good |
| TTFB (Time to First Byte) | < 800ms | Good |

## Lighthouse Score Targets

| Category | Target Score |
|----------|-------------|
| Performance | > 80 |
| Accessibility | > 90 |
| Best Practices | > 90 |
| SEO | > 90 |

## Testing Commands

### Run Local Performance Test
```bash
# Start production server
npm run build && npm run start

# Run Lighthouse (requires lighthouse CLI)
lighthouse http://localhost:3000 --view
```

### Run PageSpeed Insights
Test live site at:
- https://pagespeed.web.dev/analysis?url=https://carboncraft.in

### Monitor Core Web Vitals
Web Vitals are automatically sent to GA4 in production.
View in GA4: Reports > Life Cycle > Engagement > Events > web_vitals

## Caching Strategy

| Resource Type | Cache Duration |
|---------------|----------------|
| Static JS/CSS (/_next/static) | 1 year (immutable) |
| Images (/images/*) | 1 year (immutable) |
| Fonts (/fonts/*) | 1 year (immutable) |
| HTML pages | Dynamic (no-cache) |
| API responses | Varies by endpoint |
| robots.txt, sitemap.xml | 1 day (stale-while-revalidate) |

## Preconnect Domains

Configured in layout.tsx:
- fonts.googleapis.com
- fonts.gstatic.com
- carboncraft.in

## DNS Prefetch Domains

- dashboard.carboncraft.in
- www.googletagmanager.com
- connect.facebook.net
- widget.trustpilot.com

## Security Headers

All configured in next.config.ts:
- ✅ Strict-Transport-Security (HSTS)
- ✅ X-Content-Type-Options: nosniff
- ✅ X-Frame-Options: SAMEORIGIN
- ✅ Referrer-Policy: strict-origin-when-cross-origin
- ✅ Permissions-Policy (camera, microphone, geolocation disabled)
- ✅ X-XSS-Protection (legacy)

## Monitoring Setup

### Error Tracking
- Sentry configured for client and server
- Source maps uploaded in production
- PII filtered from error reports

### Web Vitals
- Captured via web-vitals library
- Sent to GA4 as custom events
- Logged to console in development

### Uptime Monitoring
- Health endpoint: `/api/health`
- Returns status, timestamp, and system checks

## Performance Improvement Opportunities

### Quick Wins
1. Add blur placeholders to all images
2. Lazy load below-fold images
3. Defer non-critical JavaScript

### Future Optimizations
1. Implement ISR for product pages
2. Add service worker for offline support
3. Consider edge caching for API routes
4. Implement streaming SSR for dynamic pages

## Baseline Measurements

### To be filled after live deployment:

| Page | LCP | CLS | INP | Lighthouse |
|------|-----|-----|-----|------------|
| Homepage | - | - | - | - |
| Products | - | - | - | - |
| Product Detail | - | - | - | - |
| FAQ | - | - | - | - |
| Contact | - | - | - | - |

### How to Update

After deployment, run PageSpeed Insights on each key page and update the table above.

```bash
# Run PageSpeed API for multiple pages
for page in "" "products" "product/new_york" "faq" "contact"; do
  echo "Testing: $page"
  curl "https://www.googleapis.com/pagespeedonline/v5/runPagespeed?url=https://carboncraft.in/$page&strategy=mobile" | jq '.lighthouseResult.categories.performance.score'
done
```

---

Last updated: December 2025
