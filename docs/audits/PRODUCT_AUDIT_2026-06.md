# CarbonCraft / Podsub — Product Audit & Diagnosis
**Date:** 2026-06-20 · **Branch audited:** `cleanup/remove-dead-code` (= production) · **Method:** 5 parallel deep-dive agents (backend, dashboard, website, dead-code sweep, cross-cutting correctness)

---

## 0. Executive Summary

The system is **functional and the recent payment-fraud fixes are real**, but the audit surfaced:
- **2 critical security holes** still open (unauthenticated WhatsApp webhook; a residual client-controlled-price gap on the website tier).
- **A cluster of concurrency/data-integrity bugs** (non-atomic locks, missing IntegrityError handling) that cause duplicate customers, duplicate order numbers, and crashed webhook batches under load.
- **An AI "self-learning" subsystem that is partly broken and partly dangerous** — and may not even be wired into the live AI.
- **~8,000+ lines of dead code** across backend + dashboard + website (this branch is literally named for cleaning it up).
- **Significant drift between CLAUDE.md and reality** (AI architecture, service count, VPS specs).

**Recommended sequence:** (1) lock down git/tracking, (2) fix the critical security holes, (3) fix the concurrency/data-integrity bugs, (4) decide the fate of the learning subsystem, (5) delete dead code, (6) polish UX/robustness.

---

## 1. Git & Code-Tracking Status  ✅ better than feared

| Fact | Status |
|------|--------|
| All committed app code on GitHub? | **YES** — `origin/cleanup/remove-dead-code` == local HEAD (`8494353`). Nothing committed is unpushed. |
| Production branch | `cleanup/remove-dead-code`, **NOT** `master`. |
| `master` | **85 commits stale.** Do not deploy from it. CLAUDE.md's "git pull origin master" is wrong. |
| Uncommitted changes | `config/Caddyfile` (+232) and `docker-compose.yml` (+4) — **multi-product cockpit infra** (neozap-portal, metalexpress.in, hermes/veyu.ai, remora.in). Production-live but untracked. |
| Junk | 3 × `*.bak.*` files (2026-05-06 "cockpit" backups) == git HEAD content. Safe to delete. |

**Decisions needed (see end):** what to do with the uncommitted infra, and whether to reconcile `master`.

---

## 2. CRITICAL findings

### C1 — WhatsApp webhook has NO signature verification 🔴
`backend/app/api/webhooks/whatsapp.py:99-150`. The POST handler validates JSON shape only; never checks Meta's `X-Hub-Signature-256` HMAC. It's also exempt from API-key middleware and rate limiting. **Anyone who knows the URL can inject fake "customer" messages and fake payment-status updates** → triggers AI spend, fake orders, and can flip order status to CONFIRMED.
**Fix:** HMAC-SHA256 verify against the Meta app secret on every POST; reject mismatch.

### C2 — Residual client-controlled price on the website tier 🔴 (verify)
The backend fraud-fix (re-fetch amount from Razorpay API, `payment_service.py:467`) correctly stops "pay ₹1 against a ₹2,999 order." **But** `order.amount` itself is seeded from the client (`website/orders.py:225` ← `paymentDetails.price`), and the Next.js route `website/app/api/payment/create-order/route.ts:44` creates the Razorpay order for a client-supplied amount. So a crafted client could set *both* a low order amount and a low payment and pass validation.
**Caveat / to verify:** the backend *does* range-check against `PRODUCT_PRICE_CATALOG` on order creation (`website/orders.py:443-470`). Need to confirm which create-order path is actually live and whether the catalog check fully anchors the price. **Fix:** derive price server-side from a trusted catalog by product id/SKU; ignore client `price`/`total` everywhere.

### C3 — Teacher-Student loop can ship an unvalidated AI-written system prompt to prod 🔴 (gated)
`teacher_ai_service.py:1194-1211` sets `is_active=True` the moment the model says `should_update` — no emptiness/safety-rule check (e.g. "never ask for CVV/OTP"), no canary, no human gate. The advertised **auto-rollback never runs** (not scheduled, `scheduler.py:296-378`) and **would crash if it did** (writes to a non-existent `metadata` column, `prompt_rollback_service.py:401-421`). **Gated on:** whether `PromptVersion` output is actually consumed by the live claude-agent — *this must be verified first.* If wired, this is the most dangerous silent defect in the system.

---

## 3. HIGH findings (real bugs)

| # | Finding | Location | Fix |
|---|---------|----------|-----|
| H1 | **10 unauthenticated admin endpoints** (incl. mutating POSTs) under `/admin/training/*` | `backend/app/api/admin/training.py:2085-2282` | Add `Depends(require_admin)` (siblings already have it) |
| H2 | **2nd unauthenticated payment-status webhook** | `backend/app/api/admin/whatsapp_payments.py:677` | Require internal key / Meta signature |
| H3 | **Three divergent phone normalizers** → duplicate customers | `utils/phone.py:8`, `whatsapp_service.py:189`, `whatsapp.py:740` (inline `[-10:]`) | Delete duplicates; call `normalize_phone_for_db()` everywhere |
| H4 | **`acquire_lock` not atomic** (docstring claims UPSERT, code is SELECT-then-INSERT; `pg_insert` imported but unused) → race / unhandled IntegrityError | `conversation_lock_service.py:60-153` | Real `ON CONFLICT DO UPDATE` |
| H5 | **No IntegrityError handling on `save_message`** → concurrent dup crashes whole webhook batch | `whatsapp_service.py:336-347` | Catch → treat as duplicate |
| H6 | **No IntegrityError handling on `get_or_create_customer`** → first-contact race crashes | `whatsapp_service.py:130-187` | Catch → re-SELECT |
| H7 | **Order-number race** (`MAX()+1` no lock) → duplicate order numbers | `order_service.py:30-60` | DB sequence / advisory lock / unique+retry |
| H8 | **Lost AI response on claude-agent failure — no retry** (`retry_queue_service` exists but unused) | `whatsapp.py:836-856` | Enqueue failed dispatch for retry |
| H9 | **Migration failures swallowed** (`alembic upgrade head \|\| log`) → deploy continues on half-migrated schema | `scripts/update.sh:56`, `scripts/deploy.sh:121` | `set -e`, abort on failure |
| H10 | **Hardcoded `http://localhost:8000` fallbacks** in dashboard prod code (violates project rule; also bypasses auth interceptor via raw `fetch`) | `OrderDetails.tsx:136,955`, `LiveProgressFeed.tsx:53,115`, `LearningCycleProgress.tsx:214,264` | Use `config.ts` apiUrl + shared axios client |
| H11 | **Learning subsystem variant-stats split-brain** — rollback/selection read `successes/failures` columns Thompson never writes → random selection forever, rollback never fires | `variant_selector.py:295-356` vs `thompson_sampler.py:332-352` | Unify stats source (or retire subsystem) |
| H12 | **CSP allows `unsafe-eval` + `unsafe-inline`** in production script-src | `website/middleware.ts:18-20` | Drop `unsafe-eval`; nonces for inline |

---

## 4. MEDIUM findings (selected)

- **WebSocket permission check fails OPEN on DB error** — agent could see others' conversations during a DB blip. `websocket/routes.py:130-133`. → fail closed.
- **Payment-verify failure still returns HTTP 200 success** (order flagged, client shows "paid"). `website/orders.py:282-300`.
- **Blocking sync file I/O in async handlers** (media up/download, greeting assets) blocks the event loop. `whatsapp_client.py:282/300`, `whatsapp.py:269/506`, `conversations.py:1326/1682`. → `aiofiles`/`run_in_executor`.
- **No user-facing error feedback in the dashboard** — failures are `console.error` only (no toast lib). Send/save/assign silently fail to the agent.
- **Broken dynamic import in live scheduler** → `scripts.training_orchestrator` doesn't exist; weekly cycle throws ImportError. `scheduler.py:19`.
- **Payment CHECK-constraint migration** (`20260413...`) will fail to apply if legacy rows violate it (plausible after the ₹1 fraud). Pre-clean data first.
- **Containers lack memory limits**; `deploy.resources` is ignored under Compose v1 → OOM risk. `POSTGRES_PASSWORD` not mandatory (blank-password risk). `docker-compose.yml`.
- **In-memory rate limiting** on website tier (per-instance, resets on deploy, spoofable XFF). `website/lib/rate-limit.ts`. Redis is already in the stack.
- **WebSocket in-memory connection manager** caps backend to 1 worker; no Redis pub/sub → blocks horizontal scaling.
- **Placeholder `+91-XXXXXXXXXX`** sent to real customers on AI failure. `whatsapp.py:850`. Placeholder WhatsApp number `919876543210` in website confirmation links. `website/lib/api-config.ts:64`.
- **API base-path inconsistency** in dashboard (`/admin` vs `/api/v1` vs stripped) and **two divergent website config files** (`lib/config.ts` dead, wrong prod host vs live `lib/api-config.ts`).
- **Redundant/overlapping message unique indexes** (`20251211` vs `20251212`); **double cache work** in dashboard WS handler (patch then invalidate → flicker).
- **PII logged on every order** (name/phone/full body) to stdout. `website/app/api/orders/create/route.ts:32,82`.

---

## 5. Dead code (≈8,000+ lines — the cleanup backlog)

**Backend (certain):** `services/alert_service_example.py`, `THOMPSON_INTEGRATION_EXAMPLE.py`, `test_thompson_sampler.py`, `sentiment_service.py`, `prompt_builder.py`, `utils/response_parser.py`, `schemas/media.py`, root `test_thompson_standalone.py` / `test_variant_selector.py`, the duplicate in-memory `RateLimitMiddleware` in `core/security.py:85-151`.
**Backend (likely / test-only):** `thompson_sampler.py`, `variant_selector.py`, `credit_assignment.py`, `self_play_trainer.py`→`persona_generator.py`, `prompt_rollback_service.py`→`alert_service.py`, `error_tracking_service.py`, `teacher_service.py` (superseded by `teacher_ai_service.py`), `scripts/migrate_from_laravel.py`. **→ Decide the learning subsystem's fate as one unit (see §6).**
**Dashboard (certain, ~3,800 lines):** `pages/Learning.tsx` (unrouted, superseded by `Training.tsx`), `components/AnalyticsWidget.tsx`, `components/training/LiveProgressFeed.tsx`, all of `components/inbox/`, all of `components/scoring/`, `hooks/useConversationFilters.ts`, `hooks/useConversationLock.ts`, `hooks/useOptimisticMutations.ts` (and its keys don't even match live queries). Plus duplicate hook defs (`useOrders`/`useProducts` in both `useApi.ts` and standalone files).
**Website (certain):** `lib/config.ts`, `lib/utils.ts`, `lib/gtag.ts`, `components/sample-catalog/SampleCatalogClient.tsx` (route redirects), `public/{file,globe,next,vercel,window}.svg` (starter leftovers), dead `app/shipping/[orderNumber]/ShippingFormClient.tsx` (minified artifact).
**Repo junk:** 3 `*.bak.*` (root/config), `card_editor_images/` (**12 MB, 0 refs**), loose `neozap/*.png|webm` at repo root (unreachable in Next.js; dupes of `public/`).
**Duplicated data:** `website/lib/new_products.json` vs `products_local.json` (two ~216-product catalogs) — consolidate, don't blind-delete.

> **Do NOT delete:** `watchdog/`, `claude-agent/`, `neozap/` (the dirs — all live products), `models/error_log.py`, App-Router special files, `shopify-loader.ts`.

---

## 6. Strategic questions (need your input before we fix)

1. **The AI "self-learning" / Teacher-Student subsystem** (Thompson sampling, variant A/B, self-play, auto-rollback) is large, partly broken (H11, C3), and possibly **not wired into the live claude-agent at all**. Options: (a) verify + repair it, (b) freeze it (disable scheduler jobs, keep code), or (c) rip it out entirely. This single decision removes or saves ~2,000+ lines and resolves C3/H11.
2. **`master` reconciliation** — fast-forward/merge `cleanup/remove-dead-code` into `master` so the repo's default branch matches production, or keep deploying from the feature branch?
3. **Uncommitted cockpit infra** — commit the Caddyfile/compose changes (track production truth) or keep them out of git?

---

## 7. Proposed remediation roadmap

- **Phase 0 — Tracking (today):** resolve git decisions; remove `.bak` junk; add `.gitignore` rules; commit infra if approved.
- **Phase 1 — Security (critical):** C1 webhook HMAC, H1/H2 endpoint auth, C2 price anchoring, WebSocket fail-closed, CSP hardening.
- **Phase 2 — Data integrity & concurrency:** H3 phone unification, H4 atomic locks, H5/H6 IntegrityError handling, H7 order numbers, H8 AI retry, H9 migration safety.
- **Phase 3 — Learning subsystem decision:** verify wiring, then repair/freeze/remove per §6.1.
- **Phase 4 — Dead-code removal:** the §5 list, fulfilling this branch's purpose (build-verify after each chunk).
- **Phase 5 — UX/robustness:** dashboard toasts/error surfacing, optimistic send, WS reconnect UX, blocking-I/O → async, logging hygiene, CLAUDE.md rewrite to match reality.

*All fixes follow the project's NO-PATCH-FIX rule: root cause only.*
