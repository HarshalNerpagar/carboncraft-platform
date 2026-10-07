# ===========================================
# CarbonCraft Website (Next.js 16) Dockerfile
# ===========================================
# Cloned from the previous website service's proven 3-stage shape.
# Sharp ships as Next 16's own optional dependency (incl. musl prebuilds),
# so no manual rebuild step is needed on Alpine.

# Stage 1: Dependencies
FROM node:20-alpine AS deps
RUN apk add --no-cache libc6-compat

WORKDIR /app

COPY package*.json ./
RUN npm ci

# ===========================================
# Stage 2: Builder
# ===========================================
FROM node:20-alpine AS builder

WORKDIR /app

# NEXT_PUBLIC_* values are inlined at build time — pass them as build args.
ARG CATALOGUE_PREVIEW_BUILD
ENV CATALOGUE_PREVIEW_BUILD=${CATALOGUE_PREVIEW_BUILD}

ARG NEXT_PUBLIC_GA_ID
ARG NEXT_PUBLIC_META_PIXEL_ID
ARG NEXT_PUBLIC_RAZORPAY_KEY_ID

ENV NEXT_PUBLIC_GA_ID=${NEXT_PUBLIC_GA_ID}
ENV NEXT_PUBLIC_META_PIXEL_ID=${NEXT_PUBLIC_META_PIXEL_ID}
ENV NEXT_PUBLIC_RAZORPAY_KEY_ID=${NEXT_PUBLIC_RAZORPAY_KEY_ID}
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

# npm's prebuild validates production tracking config for Docker AND host builds.
# Runtime environment values cannot repair missing NEXT_PUBLIC build-time values.

RUN npm run build

# ===========================================
# Stage 3: Production Runner
# ===========================================
FROM node:20-alpine AS runner

WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
# Tell Next.js where to find Sharp for image optimization
ENV NEXT_SHARP_PATH=/app/node_modules/sharp
ENV NODE_OPTIONS="--max-old-space-size=1024"

RUN addgroup --system --gid 1001 nodejs && \
    adduser --system --uid 1001 nextjs

COPY --from=builder /app/public ./public

# Prerender/image cache dir must be writable by the runtime user
RUN mkdir -p .next/cache/images && chown -R nextjs:nodejs .next

# Sharp (+ its @img binaries) for image optimization
COPY --from=deps /app/node_modules/sharp ./node_modules/sharp
COPY --from=deps /app/node_modules/@img ./node_modules/@img

# Standalone build output (minimal server.js + traced node_modules)
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs

EXPOSE 3000

ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1:3000/api/health | grep -q '"status":"healthy"' || exit 1

CMD ["node", "server.js"]
