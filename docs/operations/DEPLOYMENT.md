# CarbonCraft Deployment Guide

This document provides instructions for deploying the CarbonCraft Next.js application to production.

## Prerequisites

- Node.js 18.17 or later
- npm 9.x or later
- Vercel account (recommended) or other hosting platform
- Sentry account for error monitoring
- Razorpay account for payments

## Environment Variables

### Required Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `API_BASE_URL` | Laravel Dashboard API URL | `https://dashboard.carboncraft.in/api/v1` |
| `LARAVEL_API_KEY` | API key for Laravel backend | `your-api-key` |
| `NEXT_PUBLIC_RAZORPAY_KEY_ID` | Razorpay public key | `rzp_live_XXXXXXXXXX` |
| `RAZORPAY_KEY_SECRET` | Razorpay secret key | `your-razorpay-secret` |
| `NEXT_PUBLIC_SITE_URL` | Production site URL | `https://carboncraft.in` |

### Analytics Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `NEXT_PUBLIC_GA_MEASUREMENT_ID` | Google Analytics 4 ID | `G-XXXXXXXXXX` |
| `NEXT_PUBLIC_META_PIXEL_ID` | Facebook Pixel ID | `XXXXXXXXXX` |
| `NEXT_PUBLIC_ENABLE_ANALYTICS` | Enable analytics | `true` |

### Monitoring Variables (Sentry)

| Variable | Description | Example |
|----------|-------------|---------|
| `NEXT_PUBLIC_SENTRY_DSN` | Sentry DSN (client) | `https://xxx@o123.ingest.sentry.io/123` |
| `SENTRY_DSN` | Sentry DSN (server) | Same as above |
| `SENTRY_ORG` | Sentry organization slug | `carboncraft` |
| `SENTRY_PROJECT` | Sentry project slug | `carboncraft-web` |
| `SENTRY_AUTH_TOKEN` | Sentry auth token | `sntrys_xxx` |

## Deployment to Vercel (Recommended)

### Initial Setup

1. **Connect Repository**
   ```bash
   # Install Vercel CLI
   npm i -g vercel

   # Login to Vercel
   vercel login

   # Link project
   vercel link
   ```

2. **Configure Environment Variables**
   - Go to Vercel Dashboard → Project → Settings → Environment Variables
   - Add all required variables for Production environment
   - Ensure sensitive keys are only added to Production

3. **Deploy**
   ```bash
   # Deploy to production
   vercel --prod
   ```

### Automatic Deployments

- Push to `main` branch triggers production deployment
- Push to other branches creates preview deployments
- Pull requests get preview URLs automatically

### Build Settings

| Setting | Value |
|---------|-------|
| Framework Preset | Next.js |
| Build Command | `npm run build` |
| Output Directory | `.next` |
| Install Command | `npm install` |
| Node.js Version | 18.x |

## Build Commands

```bash
# Install dependencies
npm install

# Development server
npm run dev

# Production build
npm run build

# Start production server (for non-Vercel deployments)
npm run start

# Lint code
npm run lint
```

## Post-Deployment Verification

### 1. Health Check
```bash
curl https://carboncraft.in/api/health
```
Expected response:
```json
{
  "status": "healthy",
  "timestamp": "2025-01-01T00:00:00.000Z",
  "checks": [...]
}
```

### 2. Core Pages
Verify these pages load correctly:
- [ ] Homepage: https://carboncraft.in/
- [ ] Products: https://carboncraft.in/products
- [ ] Product Detail: https://carboncraft.in/product/new_york
- [ ] FAQ: https://carboncraft.in/faq
- [ ] Contact: https://carboncraft.in/contact

### 3. API Endpoints
- [ ] `GET /api/health` - Returns 200
- [ ] `GET /api/products` - Returns product list
- [ ] `POST /api/payment/create-order` - Payment flow works

### 4. Analytics & Monitoring
- [ ] Google Analytics receiving data
- [ ] Meta Pixel firing events
- [ ] Sentry capturing errors (trigger test error)

### 5. SEO & Structured Data
- [ ] Verify robots.txt: https://carboncraft.in/robots.txt
- [ ] Verify sitemap: https://carboncraft.in/sitemap.xml
- [ ] Validate structured data: https://validator.schema.org/

### 6. Security Headers
Test at: https://securityheaders.com/?q=carboncraft.in

Expected headers:
- [x] Strict-Transport-Security
- [x] X-Content-Type-Options
- [x] X-Frame-Options
- [x] Referrer-Policy
- [x] Permissions-Policy

## Rollback Procedures

### Vercel Rollback

1. **Via Dashboard**
   - Go to Vercel Dashboard → Deployments
   - Find the previous stable deployment
   - Click "..." → "Promote to Production"

2. **Via CLI**
   ```bash
   # List recent deployments
   vercel ls

   # Promote specific deployment
   vercel promote <deployment-url>
   ```

### Code Rollback

```bash
# Find the commit to rollback to
git log --oneline -10

# Revert to specific commit
git revert HEAD~1

# Or reset to specific commit (destructive)
git reset --hard <commit-hash>
git push --force origin main
```

## Monitoring Setup

### Sentry Alerts

Configure alerts in Sentry Dashboard:

1. **Error Spike Alert**
   - Trigger: Error count > 10 in 5 minutes
   - Action: Email + Slack notification

2. **New Error Alert**
   - Trigger: First occurrence of new error
   - Action: Email notification

3. **Performance Alert**
   - Trigger: P95 latency > 3s
   - Action: Email notification

### Uptime Monitoring

Set up external monitoring with UptimeRobot or Better Uptime:

1. **Health Check Monitor**
   - URL: `https://carboncraft.in/api/health`
   - Method: GET
   - Interval: 1 minute
   - Alert: Email + SMS on failure

2. **Homepage Monitor**
   - URL: `https://carboncraft.in/`
   - Method: HEAD
   - Interval: 5 minutes

## Performance Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| LCP | < 2.5s | PageSpeed Insights |
| FID/INP | < 100ms | PageSpeed Insights |
| CLS | < 0.1 | PageSpeed Insights |
| Lighthouse Performance | > 80 | Lighthouse |
| First Load JS | < 100kB | Build output |

## Troubleshooting

### Build Failures

1. **TypeScript Errors**
   ```bash
   npm run lint
   npx tsc --noEmit
   ```

2. **Memory Issues**
   ```bash
   NODE_OPTIONS="--max-old-space-size=4096" npm run build
   ```

### Runtime Errors

1. Check Sentry for error details
2. Check Vercel Function Logs
3. Check `/api/health` endpoint

### Performance Issues

1. Run Lighthouse audit
2. Check Core Web Vitals in GA4
3. Analyze bundle with `@next/bundle-analyzer`

## Support

- **Technical Issues**: support@carboncraft.in
- **Deployment Help**: [Vercel Support](https://vercel.com/support)
- **Error Tracking**: [Sentry Dashboard](https://sentry.io/)

---

Last updated: December 2025
