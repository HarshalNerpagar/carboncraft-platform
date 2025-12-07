# CarbonCraft Next.js Website Audit Report

**Generated:** December 2, 2025
**Framework:** Next.js 16.0.6 (App Router)
**React Version:** 19.2.0
**Tailwind CSS:** 4.1.17

---

## Executive Summary

| Category | Score | Status |
|----------|-------|--------|
| Project Structure | 8/10 | Good |
| Next.js Best Practices | 7/10 | Needs Improvement |
| Performance | 8/10 | Good |
| SEO | 9/10 | Excellent |
| Security | 6/10 | Needs Attention |
| Code Quality | 7/10 | Needs Improvement |
| Dependencies | 9/10 | Excellent |
| Configuration | 8/10 | Good |
| Deployment Readiness | 7/10 | Needs Improvement |

**Overall Score: 7.7/10**

---

## 1. Project Structure Analysis

### 1.1 File Organization

**Structure Overview:**
```
NextJS_frontend/
├── app/                    # App Router pages and API routes
│   ├── api/               # API routes (5 endpoints)
│   ├── product/[slug]/    # Dynamic product pages
│   ├── order/[token]/     # Token-based order flow
│   └── [static pages]     # Contact, FAQ, Security, etc.
├── components/            # Reusable components
│   ├── analytics/         # GA4 + Meta Pixel
│   ├── home/             # Homepage sections
│   ├── layout/           # Header, Footer
│   ├── order/            # Order form components
│   ├── product/          # Product detail components
│   ├── products/         # Products listing components
│   ├── providers/        # Context providers
│   └── ui/               # Shared UI components
├── context/              # React context
├── lib/                  # Utilities and configurations
└── public/               # Static assets
```

**Assessment:** Well-organized with clear separation of concerns.

### 1.2 Code Statistics

| Metric | Count |
|--------|-------|
| Total Lines of Code | ~10,025 |
| TypeScript Files (.tsx/.ts) | 45 |
| Pages | 14 |
| API Routes | 5 |
| Components | 37 |

**Largest Files (>300 lines):**

| File | Lines | Action Needed |
|------|-------|---------------|
| `components/order/StreamlinedOrderForm.tsx` | 902 | Consider splitting into smaller components |
| `app/order/[token]/TokenOrderClient.tsx` | 681 | Consider splitting form steps into separate components |
| `components/order/OrderConfirmation.tsx` | 415 | Acceptable |
| `components/home/Testimonials.tsx` | 393 | Acceptable |
| `app/terms-of-service/page.tsx` | 347 | Legal content - acceptable |

### 1.3 Component Distribution

| Type | Count |
|------|-------|
| Server Components | 14 |
| Client Components ("use client") | 20 |
| API Routes | 5 |

---

## 2. Next.js Specific Audit

### 2.1 App Router Usage

**Pages Implementation:**

| Page | Status | Notes |
|------|--------|-------|
| `/` (Home) | Server Component | Properly structured with imported client components |
| `/products` | Server Component | Uses `ProductsPageClient` for interactivity |
| `/product/[slug]` | Server Component + generateStaticParams | Excellent ISG implementation |
| `/contact` | Server Component | Good |
| `/faq` | Server Component | Good |
| `/schedule` | Server Component | Uses client `CalendlyEmbed` |
| `/order/[token]` | Server Component | Dynamic route with proper loading states |
| `/order-confirmation` | Server Component | Good |
| Static Pages | Server Components | Good |

**Missing Files:**

| Route | `loading.tsx` | `error.tsx` | `not-found.tsx` |
|-------|---------------|-------------|-----------------|
| `/` | Yes | No | No |
| `/products` | No | No | No |
| `/product/[slug]` | Yes | No | Yes |
| `/order/[token]` | Yes | No | Yes |
| Others | No | No | No |

**Recommendation:** Add `error.tsx` boundaries to all routes and `loading.tsx` to remaining routes.

### 2.2 Server vs Client Components

| Component | Current | Recommended | Reason |
|-----------|---------|-------------|--------|
| `HeroSection.tsx` | Client | **Could be Server** | Only uses `useEffect` for device detection that could use CSS media queries |
| `TrustSection.tsx` | Client | **Could be Server** | Only mounts state - unnecessary |
| `BestsellerSection.tsx` | Client | Client | Carousel needs interactivity |
| `Testimonials.tsx` | Client | Client | Slider needs interactivity |
| `Header.tsx` | Client | Client | Mobile menu needs state |
| `Footer.tsx` | Server | Server | Correct |
| `ProductGallery.tsx` | Client | Client | Gallery needs interactivity |
| `StreamlinedOrderForm.tsx` | Client | Client | Form needs full interactivity |
| `FAQAccordion.tsx` | Client | Client | Accordion needs state |
| `HomeFAQ.tsx` | Client | Client | Accordion |
| `FinalCTA.tsx` | Client | Client | Framer Motion animations |

**Issues Found:**
- `HeroSection.tsx` and `TrustSection.tsx` use `useEffect` + `setState` patterns that cause hydration mismatches
- These components could potentially be server components with CSS-based responsive logic

### 2.3 Data Fetching Patterns

**Current Patterns:**

| Pattern | Usage | Assessment |
|---------|-------|------------|
| Static Generation | Product pages via `generateStaticParams()` | Excellent |
| Server Components | Most pages | Good |
| Client-side fetching | Order forms, payment verification | Appropriate |
| API Routes | Payment, orders, file upload | Good architecture |

**Fetch Caching:**
- No explicit `fetch()` calls with caching configuration found
- Products loaded from static JSON file (`lib/products.json`)
- Good use of ISG for product pages

### 2.4 Metadata Implementation

| Page | Static Metadata | Dynamic Metadata | OG Image | Twitter Card |
|------|-----------------|------------------|----------|--------------|
| Layout (Root) | Yes | N/A | Yes | Yes |
| Home | Inherited | N/A | Yes | Yes |
| Products | Yes | N/A | Yes | No explicit |
| Product/[slug] | N/A | Yes (generateMetadata) | Yes | No explicit |
| FAQ | Yes | N/A | No | No |
| Contact | Missing | N/A | - | - |
| Schedule | Missing | N/A | - | - |
| Security | Missing | N/A | - | - |

**Issues:**
- Several pages missing dedicated metadata exports
- Twitter cards not consistently configured per page
- Some pages rely entirely on root layout metadata

### 2.5 Image Optimization

**Findings:**

| Aspect | Status | Details |
|--------|--------|---------|
| `next/image` usage | Good | All images use `<Image>` component |
| `sizes` prop | Mixed | Some missing responsive sizes |
| `priority` prop | Good | Hero images marked priority |
| Remote patterns | Configured | `carboncraft.in`, `dashboard.carboncraft.in`, `trustpilot.com` |
| Formats | Excellent | AVIF + WebP enabled in config |

**Issue Found:**
- `MetaPixel.tsx:29` uses `<img>` instead of `<Image>` (ESLint warning)

### 2.6 Font Optimization

**Implementation:**
```typescript
// layout.tsx - Excellent font setup
const playfairDisplay = Playfair_Display({
  variable: "--font-display",
  subsets: ["latin"],
  display: "swap",  // Prevents FOIT
});

const inter = Inter({
  variable: "--font-body",
  subsets: ["latin"],
  display: "swap",
});

const montserrat = Montserrat({
  variable: "--font-ui",
  subsets: ["latin"],
  display: "swap",
});
```

**Assessment:** Excellent font configuration with proper subsetting and swap display.

### 2.7 Script Loading

| Script | Method | Strategy | Assessment |
|--------|--------|----------|------------|
| Google Analytics | `next/script` | `afterInteractive` | Good |
| Meta Pixel | `next/script` | `afterInteractive` | Good |
| Razorpay | `next/script` | `lazyOnload` | Excellent |
| JSON-LD | `dangerouslySetInnerHTML` | Inline | Acceptable |

---

## 3. Performance Audit

### 3.1 Build Analysis

```
Build completed successfully in 16.8s

Route (app)
├ ○ /                        (Static)
├ ○ /contact                 (Static)
├ ○ /faq                     (Static)
├ ○ /products                (Static)
├ ● /product/[slug]          (SSG - 85 paths)
├ ƒ /order/[token]           (Dynamic)
├ ƒ /api/*                   (Dynamic)
└ ○ [other static pages]
```

**Assessment:** Good balance of static and dynamic routes.

### 3.2 Bundle Composition

**Dependencies by Impact:**

| Package | Type | Bundle Impact | Necessary? |
|---------|------|---------------|------------|
| `framer-motion` | Animation | ~60KB | Yes - core animations |
| `react-icons` | Icons | Variable | Could use tree-shaking |
| `razorpay` | Payment | Server-only | Yes |
| `clsx` | Utility | ~1KB | Yes |
| `tailwind-merge` | Utility | ~5KB | Yes |
| `class-variance-authority` | Utility | ~3KB | Yes |

**Optimization Applied:**
```typescript
// next.config.ts
experimental: {
  optimizePackageImports: ["lucide-react", "framer-motion"],
}
```

Note: `lucide-react` is in optimizePackageImports but not in dependencies.

### 3.3 Code Splitting

**Dynamic Imports:** None found

**Recommendation:** Consider dynamic imports for:
```typescript
// StreamlinedOrderForm - large component (902 lines)
const StreamlinedOrderForm = dynamic(
  () => import('@/components/order/StreamlinedOrderForm'),
  { loading: () => <OrderFormSkeleton /> }
);

// Testimonials - heavy component with JSON data
const Testimonials = dynamic(
  () => import('@/components/home/Testimonials'),
  { ssr: false }
);
```

### 3.4 Render Performance Issues

**ESLint Errors (setState in useEffect):**

| File | Issue | Impact |
|------|-------|--------|
| `HeroSection.tsx:12` | `setIsMobileDevice()` in useEffect | Causes extra render |
| `TrustSection.tsx:11` | `setIsMounted(true)` in useEffect | Causes extra render |
| `Header.tsx:76` | `closeMenu()` in useEffect | Causes extra render |
| `OrderConfirmationClient.tsx:61` | `setOrderData()` in useEffect | Causes extra render |

**Fix Example:**
```typescript
// Instead of:
const [isMobileDevice, setIsMobileDevice] = useState(false);
useEffect(() => {
  setIsMobileDevice(window.innerWidth <= 768);
}, []);

// Use CSS or initial value:
const isMobileDevice = typeof window !== 'undefined' && window.innerWidth <= 768;
// Or use useSyncExternalStore for hydration-safe approach
```

### 3.5 Core Web Vitals Preparation

| Metric | Potential Issues | Recommendations |
|--------|------------------|-----------------|
| **LCP** | Hero image is priority, good | Consider preloading critical images |
| **CLS** | Images have explicit dimensions | Add skeleton loaders for dynamic content |
| **INP** | Multiple event handlers | Debounce scroll handlers, use `useCallback` |

---

## 4. SEO Audit

### 4.1 Technical SEO

| Feature | Status | Implementation |
|---------|--------|----------------|
| sitemap.xml | Yes | `app/sitemap.ts` - Dynamic generation |
| robots.txt | Yes | `app/robots.ts` - Properly configured |
| Canonical URLs | Yes | Set per page via metadata |
| Redirects | Yes | 6 SEO-friendly 301 redirects in `next.config.ts` |
| Structured Data | Yes | Multiple schemas implemented |

### 4.2 Structured Data Implementation

| Schema Type | Page | Status |
|-------------|------|--------|
| Organization | Root Layout | Implemented |
| WebSite | Home | Implemented |
| Product | Product/[slug] | Implemented |
| ItemList | Products | Implemented |
| FAQPage | FAQ | Implemented |
| BreadcrumbList | - | Not implemented |

**Missing:**
- BreadcrumbList schema on product pages
- LocalBusiness schema (if applicable)
- Review schema (aggregate reviews present, individual missing)

### 4.3 Meta Tags Audit

| Page | Title | Description | OG Image | Issues |
|------|-------|-------------|----------|--------|
| `/` | Yes (template) | Yes (157 chars) | Yes | None |
| `/products` | Yes | Yes (174 chars) | Yes | None |
| `/product/[slug]` | Yes (dynamic) | Yes (dynamic) | Yes | None |
| `/faq` | Yes | Yes (135 chars) | No | Missing OG image |
| `/contact` | No | No | No | Missing metadata |
| `/schedule` | No | No | No | Missing metadata |
| `/security` | No | No | No | Missing metadata |
| `/privacy-policy` | No | No | No | Missing metadata |
| `/terms-of-service` | No | No | No | Missing metadata |
| `/refund-policy` | No | No | No | Missing metadata |

### 4.4 Internal Linking

- All navigation uses `next/link` - Good
- Prefetch enabled by default - Good
- No broken internal links detected

---

## 5. Security Audit

### 5.1 Environment Variables

**CRITICAL ISSUE: Hardcoded Credentials**

| File | Issue | Severity |
|------|-------|----------|
| `app/api/payment/create-order/route.ts:7-8` | Hardcoded Razorpay test credentials | **HIGH** |
| `app/api/payment/verify/route.ts:4` | Hardcoded Razorpay secret | **HIGH** |
| `lib/api-config.ts:18` | Hardcoded Laravel API key | **MEDIUM** |
| `lib/api-config.ts:22-23` | Hardcoded Razorpay credentials | **HIGH** |

**Code Example (INSECURE):**
```typescript
// app/api/payment/create-order/route.ts
const razorpay = new Razorpay({
  key_id: process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "rzp_test_R95YVUH3Ur7M7Z",
  key_secret: process.env.RAZORPAY_KEY_SECRET || "BQMqk3S68A2ZtXie766xBgFu",
});
```

**Fix:** Remove all hardcoded fallback credentials:
```typescript
const razorpay = new Razorpay({
  key_id: process.env.RAZORPAY_KEY_ID!,
  key_secret: process.env.RAZORPAY_KEY_SECRET!,
});

if (!process.env.RAZORPAY_KEY_ID || !process.env.RAZORPAY_KEY_SECRET) {
  throw new Error("Missing Razorpay credentials");
}
```

### 5.2 API Routes Security

| Route | Auth | Input Validation | Rate Limiting |
|-------|------|------------------|---------------|
| `/api/payment/create-order` | No | Basic (amount > 0) | No |
| `/api/payment/verify` | HMAC signature | Yes | No |
| `/api/orders/create` | API Key | Basic field check | No |
| `/api/token-order/submit` | Token-based | Minimal | No |
| `/api/files/upload` | No | No | No |

**Recommendations:**
1. Add rate limiting to all API routes
2. Add file type/size validation to upload route
3. Implement CSRF protection
4. Add request logging

### 5.3 Security Headers

**Configured in `next.config.ts`:**
```typescript
headers: [
  {
    source: "/:path*",
    headers: [
      { key: "X-DNS-Prefetch-Control", value: "on" },
      { key: "X-Frame-Options", value: "SAMEORIGIN" },
      { key: "X-Content-Type-Options", value: "nosniff" },
    ],
  },
]
```

**Missing Headers:**
- `Content-Security-Policy` - HIGH priority
- `Strict-Transport-Security` (HSTS)
- `Permissions-Policy`
- `Referrer-Policy`

### 5.4 Data Exposure

| Concern | Status | Notes |
|---------|--------|-------|
| Sensitive data in client bundles | Minor | API keys properly prefixed |
| localStorage usage | Yes | Stores order data locally - contains customer info |
| API response exposure | Minor | Order creation returns order_id |

---

## 6. Code Quality Audit

### 6.1 TypeScript

**Configuration:**
```json
{
  "strict": true,
  "skipLibCheck": true
}
```

**Issues:**
- No explicit `any` types found (good)
- Strict mode enabled (good)
- Some unused variables (see ESLint output)

### 6.2 ESLint Results

**Errors (4):**
| File | Error |
|------|-------|
| `OrderConfirmationClient.tsx:61` | setState in useEffect |
| `HeroSection.tsx:12` | setState in useEffect |
| `TrustSection.tsx:11` | setState in useEffect |
| `Header.tsx:76` | setState in useEffect |

**Warnings (12):**
| File | Warning |
|------|---------|
| `orders/create/route.ts:83` | Unused variable: `backendError` |
| `OrderConfirmationClient.tsx:51` | Unused: `router` |
| `TokenOrderClient.tsx:26` | Unused: `router` |
| `Header.tsx:22` | Unused: `messageIndex` |
| `MetaPixel.tsx:29` | Use `next/image` instead of `<img>` |
| `StreamlinedOrderForm.tsx:8` | Unused import: `trackFormStep` |
| `StreamlinedOrderForm.tsx:12` | Unused import: `PaymentOption` |
| `OrderButton.tsx:18` | Unused: `productName` |
| `QuantitySelector.tsx:23` | Unused: `basePrice` |
| `ProductsPageClient.tsx:17,19` | Unused: `activeProducts`, `activeCategoryData` |
| `lib/config.ts:96` | Anonymous default export |

### 6.3 Console Statements

| File | Line | Type | Environment Check |
|------|------|------|-------------------|
| `lib/config.ts` | 89 | `console.log` | Development only |
| `api/orders/create/route.ts` | 81, 85, 95 | `console.log` | None |

**Note:** `next.config.ts` has `removeConsole` for production - good.

### 6.4 Code Duplication

**Identified Patterns:**

1. **Service options** duplicated in:
   - `components/order/types.ts`
   - `components/order/token-types.ts`

2. **Color options** duplicated in:
   - `components/order/types.ts`
   - `components/order/token-types.ts`

3. **API configuration** duplicated in:
   - `lib/config.ts`
   - `lib/api-config.ts`

**Recommendation:** Consolidate into single source of truth.

### 6.5 Accessibility

| Feature | Status | Notes |
|---------|--------|-------|
| Image alt text | Good | All images have alt attributes |
| Button accessibility | Good | Most buttons have aria-labels |
| Form labels | Good | Inputs have associated labels |
| Focus indicators | Good | Custom `:focus-visible` styles |
| Keyboard navigation | Partial | Modal escape key handling, but carousel missing keyboard nav |
| Skip links | Missing | No skip-to-content link |
| ARIA landmarks | Partial | Main content in `<main>`, needs more landmarks |

---

## 7. Dependencies Audit

### 7.1 Package Analysis

**Production Dependencies (10):**
| Package | Version | Status |
|---------|---------|--------|
| next | 16.0.6 | Current |
| react | 19.2.0 | Current |
| react-dom | 19.2.0 | Current |
| framer-motion | 12.23.25 | Current |
| react-icons | 5.5.0 | Current |
| razorpay | 2.9.6 | Current |
| clsx | 2.1.1 | Current |
| tailwind-merge | 3.4.0 | Current |
| class-variance-authority | 0.7.1 | Current |

**Dev Dependencies (8):**
| Package | Version | Status |
|---------|---------|--------|
| tailwindcss | 4.1.17 | Current |
| typescript | 5.x | Current |
| eslint | 9.x | Current |
| eslint-config-next | 16.0.6 | Current |
| @types/node | 20.x | Current |
| @types/react | 19.x | Current |
| @types/react-dom | 19.x | Current |
| @tailwindcss/postcss | 4.1.17 | Current |

### 7.2 Security Audit

```
npm audit: 0 vulnerabilities
```

**Assessment:** Excellent - no known vulnerabilities.

### 7.3 Bundle Impact

| Package | Estimated Size | Necessary |
|---------|---------------|-----------|
| framer-motion | ~60KB gzipped | Yes (animations) |
| react-icons | Variable (tree-shakable) | Yes |
| razorpay | Server-only | Yes |
| clsx + tailwind-merge + cva | ~9KB total | Yes |

---

## 8. Configuration Audit

### 8.1 next.config.ts

| Setting | Status | Notes |
|---------|--------|-------|
| Image optimization | Configured | AVIF + WebP, remote patterns set |
| Redirects | Configured | 6 SEO-friendly redirects |
| Security headers | Partial | Basic headers, missing CSP |
| optimizePackageImports | Configured | Includes unused `lucide-react` |
| removeConsole | Configured | Production only |

### 8.2 TypeScript Config

| Setting | Value | Assessment |
|---------|-------|------------|
| strict | true | Excellent |
| target | ES2017 | Good |
| moduleResolution | bundler | Good for Next.js |
| paths | `@/*` alias | Good |

### 8.3 Tailwind Config

**Using Tailwind CSS v4** with new configuration approach:
- CSS-first configuration in `globals.css`
- Theme tokens defined via `@theme` directive
- Content paths via `@source` directive

**Assessment:** Modern, well-organized configuration.

### 8.4 PostCSS Config

```javascript
module.exports = {
  plugins: {
    '@tailwindcss/postcss': {},
  },
};
```

**Assessment:** Minimal, correct for Tailwind v4.

---

## 9. Deployment Readiness

### 9.1 Build Health

| Check | Status |
|-------|--------|
| Build completes | Yes |
| TypeScript errors | 0 |
| ESLint errors | 4 |
| ESLint warnings | 12 |
| Build warnings | 0 |

### 9.2 Environment Configuration

**.env.example provided:** Yes

**Required Variables:**
| Variable | Client-Safe | Required |
|----------|-------------|----------|
| `NEXT_PUBLIC_RAZORPAY_KEY_ID` | Yes | Yes |
| `RAZORPAY_KEY_SECRET` | No | Yes |
| `API_BASE_URL` | No | Yes |
| `LARAVEL_API_KEY` | No | Yes |
| `NEXT_PUBLIC_SITE_URL` | Yes | Yes |
| `NEXT_PUBLIC_GA_MEASUREMENT_ID` | Yes | Optional |
| `NEXT_PUBLIC_META_PIXEL_ID` | Yes | Optional |

### 9.3 Production Checklist

| Item | Status | Notes |
|------|--------|-------|
| Environment variables documented | Yes | .env.example present |
| Hardcoded secrets removed | **No** | Critical issue |
| Console logs removed | Auto | via next.config |
| Error boundaries | Partial | Missing in most routes |
| Loading states | Partial | Missing in some routes |
| 404 handling | Partial | Only on dynamic routes |
| Analytics ready | Yes | GA4 + Meta Pixel |
| SSL/HTTPS | Assumed | Via hosting provider |

---

## 10. Recommendations Summary

### 10.1 Critical (Fix Immediately)

1. **Remove hardcoded credentials**
   - Files: `api/payment/create-order/route.ts`, `api/payment/verify/route.ts`, `lib/api-config.ts`
   - Impact: Security vulnerability
   - Effort: Low

2. **Fix ESLint errors (setState in useEffect)**
   - Files: `HeroSection.tsx`, `TrustSection.tsx`, `Header.tsx`, `OrderConfirmationClient.tsx`
   - Impact: Hydration issues, extra renders
   - Effort: Medium

### 10.2 High Priority (Fix Soon)

3. **Add Content Security Policy**
   - File: `next.config.ts`
   - Impact: Security hardening
   - Effort: Medium

4. **Add missing page metadata**
   - Files: Contact, Schedule, Security, Privacy, Terms, Refund pages
   - Impact: SEO improvement
   - Effort: Low

5. **Add error boundaries**
   - Files: Create `error.tsx` in each route
   - Impact: Better error handling
   - Effort: Low

6. **Add rate limiting to API routes**
   - Files: All API routes
   - Impact: Security, abuse prevention
   - Effort: Medium

### 10.3 Medium Priority (Should Fix)

7. **Split large components**
   - Files: `StreamlinedOrderForm.tsx` (902 lines), `TokenOrderClient.tsx` (681 lines)
   - Impact: Maintainability
   - Effort: High

8. **Add dynamic imports**
   - Components: `StreamlinedOrderForm`, `Testimonials`
   - Impact: Initial bundle size
   - Effort: Low

9. **Clean up unused code**
   - Remove unused variables and imports flagged by ESLint
   - Impact: Code cleanliness
   - Effort: Low

10. **Consolidate duplicate configurations**
    - Merge `lib/config.ts` and `lib/api-config.ts`
    - Merge order types files
    - Impact: Maintainability
    - Effort: Medium

### 10.4 Low Priority (Nice to Have)

11. **Add BreadcrumbList schema**
    - Impact: Rich search results
    - Effort: Low

12. **Add skip-to-content link**
    - Impact: Accessibility
    - Effort: Low

13. **Add keyboard navigation to carousels**
    - Impact: Accessibility
    - Effort: Medium

14. **Convert HeroSection/TrustSection to Server Components**
    - Impact: Performance
    - Effort: Medium

### 10.5 Quick Wins

| Fix | Effort | Impact | How |
|-----|--------|--------|-----|
| Remove unused `lucide-react` from optimizePackageImports | 1 min | Minor | Edit next.config.ts |
| Fix `<img>` in MetaPixel | 5 min | Minor | Replace with next/image or noscript |
| Add metadata to static pages | 30 min | High (SEO) | Add metadata exports |
| Remove unused variables | 15 min | Code quality | Follow ESLint warnings |
| Add `.env.local` to `.gitignore` | 1 min | Security | Edit .gitignore |

---

## Appendix A: File Inventory

### TypeScript/TSX Files by Directory

**app/** (30 files)
- API routes: 5
- Page components: 14
- Client components: 6
- Loading/Not-found: 5

**components/** (37 files)
- Analytics: 4
- Home: 9
- Layout: 2
- Order: 7
- Product: 6
- Products: 5
- Providers: 1
- UI: 1

**lib/** (6 files)
- analytics.ts
- api-config.ts
- config.ts
- gtag.ts
- products.ts
- utils.ts

**context/** (1 file)
- ExpandedContext.tsx

### Client Components ("use client")

1. `components/analytics/AnalyticsProvider.tsx`
2. `components/analytics/GoogleAnalytics.tsx`
3. `components/analytics/MetaPixel.tsx`
4. `components/home/BestsellerSection.tsx`
5. `components/home/FinalCTA.tsx`
6. `components/home/HeroSection.tsx`
7. `components/home/HomeFAQ.tsx`
8. `components/home/Testimonials.tsx`
9. `components/home/TrustSection.tsx`
10. `components/layout/Header.tsx`
11. `components/order/AudioRecorder.tsx`
12. `components/order/FileUpload.tsx`
13. `components/order/StreamlinedOrderForm.tsx`
14. `components/product/OrderButton.tsx`
15. `components/product/ProductGallery.tsx`
16. `components/products/ProductCard.tsx`
17. `components/ui/Timeline.tsx`
18. `app/order/[token]/TokenOrderClient.tsx`
19. `app/order-confirmation/OrderConfirmationClient.tsx`
20. `app/product/[slug]/ProductDetailClient.tsx`

---

## Appendix B: API Routes

| Route | Method | Purpose | Auth |
|-------|--------|---------|------|
| `/api/payment/create-order` | POST | Create Razorpay order | None |
| `/api/payment/verify` | POST | Verify payment signature | HMAC |
| `/api/orders/create` | POST | Create order in Laravel | API Key |
| `/api/token-order/submit` | POST | Submit token-based order | Token |
| `/api/files/upload` | POST | Upload files | None |

---

## Appendix C: Structured Data Schemas

### Organization (Root Layout)
```json
{
  "@type": "Organization",
  "name": "CarbonCraft",
  "url": "https://carboncraft.in",
  "logo": "https://carboncraft.in/images/logo.webp"
}
```

### Product (Product Pages)
```json
{
  "@type": "Product",
  "name": "[Product Name]",
  "brand": { "@type": "Brand", "name": "CarbonCraft" },
  "offers": { "@type": "Offer", "price": "[price]", "currency": "INR" }
}
```

### FAQPage (FAQ Page)
```json
{
  "@type": "FAQPage",
  "mainEntity": [{ "@type": "Question", "name": "...", "acceptedAnswer": {...} }]
}
```

---

*Report generated by Next.js Audit Tool*
