#!/usr/bin/env node
// Read-only production/candidate probe. No browser analytics or payment requests leave it.
const { chromium } = require('playwright');
const EXPECTED_PIXEL = '957103396186636';
const EXPECTED_GA = 'G-LLXMY0GFRC';
function requestAllowed({ method, origin, pathname, resourceType, navigation }, expectedOrigin) {
  const hydrationLoader = resourceType === 'script' && /^\/cdn-cgi\/scripts\/[^/]+\/cloudflare-static\/rocket-loader\.min\.js$/.test(pathname);
  return method === 'GET' && origin === expectedOrigin && !pathname.startsWith('/api/') &&
    (navigation || pathname.startsWith('/_next/') || hydrationLoader);
}
function evaluateEvidence(e) {
  const errors = [];
  if (e.status !== 200) errors.push('route_not_200');
  if (!e.htmlPixel) errors.push('compiled_pixel_missing');
  if (e.fbq !== 'function') errors.push('pixel_queue_missing');
  if (e.init.length !== 1 || e.init[0] !== EXPECTED_PIXEL) errors.push('pixel_init_mismatch');
  if (e.pageViews !== 1) errors.push('page_view_missing_or_duplicate');
  if (!e.sdkAttempt) errors.push('sdk_load_not_attempted');
  if (e.pageErrors) errors.push('browser_runtime_error');
  if (e.previewBuild) errors.push('preview_artifact_not_production');
  if (!e.htmlGA || e.gtag !== 'function') errors.push('ga_compiled_or_runtime_missing');
  if (e.gaConfig?.length !== 1 || e.gaConfig[0] !== EXPECTED_GA || (!e.gaExternal && !e.gaAttempt)) errors.push('ga_init_or_load_mismatch');
  return errors;
}
async function probe(base, { queueTimeout = 10000 } = {}) {
  const origin = new URL(base).origin;
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  const results = [];
  try {
    for (const path of ['/', '/designs']) {
      const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
      await context.routeWebSocket('**/*', socket => socket.close());
      const page = await context.newPage();
      let sdkAttempt = false, gaAttempt = false, pageErrors = 0;
      page.on('pageerror', () => pageErrors++);
      await context.route('**/*', async route => {
        const request = route.request(), url = new URL(request.url());
        if (url.hostname === 'connect.facebook.net' && url.pathname.endsWith('/fbevents.js')) sdkAttempt = true;
        if (url.hostname === 'www.googletagmanager.com' && url.pathname === '/gtag/js' && url.searchParams.get('id') === EXPECTED_GA) gaAttempt = true;
        // Even same-origin analytics API and read-only event-beacons must not run.
        if (!requestAllowed({ method: request.method(), origin: url.origin, pathname: url.pathname,
          resourceType: request.resourceType(), navigation: request.isNavigationRequest() }, origin)) return route.abort();
        return route.continue();
      });
      let evidence;
      try {
        const response = await page.goto(origin + path, { waitUntil: 'domcontentloaded', timeout: 30000 });
        await page.waitForFunction(() => typeof window.fbq === 'function' && Array.from(window.fbq.queue || []).some(v => v[0] === 'track' && v[1] === 'PageView'), null, { timeout: queueTimeout }).catch(() => {});
        const runtime = await page.evaluate(({ expected, ga }) => {
          const queue = Array.from(window.fbq?.queue || []).map(v => Array.from(v));
          return { htmlPixel: document.documentElement.innerHTML.includes(expected), previewBuild: document.documentElement.innerHTML.includes('/catalogue-preview/_build'), fbq: typeof window.fbq,
            htmlGA: document.documentElement.innerHTML.includes(ga), gtag: typeof window.gtag,
            gaConfig: Array.from(window.dataLayer || []).filter(v => v[0] === 'config').map(v => v[1]),
            gaExternal: Array.isArray(window.google_tags_first_party) && window.google_tags_first_party.includes(ga),
            init: queue.filter(v => v[0] === 'init').map(v => v[1]),
            pageViews: queue.filter(v => v[0] === 'track' && v[1] === 'PageView').length };
        }, { expected: EXPECTED_PIXEL, ga: EXPECTED_GA });
        evidence = { path, status: response?.status(), ...runtime, sdkAttempt, gaAttempt, pageErrors };
        evidence.errors = evaluateEvidence(evidence);
      } catch (_) {
        evidence = { path, errors: ['probe_navigation_failed'] }; // No URLs with query strings, tokens or raw errors.
      }
      results.push(evidence);
      await context.close();
    }
  } finally { await browser.close(); }
  return { observed_at: new Date().toISOString(), origin, mode: 'read_only_external_network_blocked',
    meta_delivery_verified: false, passed: results.every(r => r.errors.length === 0), routes: results };
}
if (require.main === module) {
  const base = process.argv[2];
  if (!base || !/^https?:\/\//.test(base)) { console.error('Usage: node check-tracking.cjs BASE_URL'); process.exit(2); }
  probe(base).then(result => { console.log(JSON.stringify(result, null, 2)); process.exitCode = result.passed ? 0 : 1; })
    .catch(() => { console.error('Tracking probe failed; check installed browser dependencies.'); process.exitCode = 1; });
}
module.exports = { probe, evaluateEvidence, requestAllowed };
