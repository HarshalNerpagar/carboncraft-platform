// Isolated D01 money-path tests. TypeScript is transpiled in memory; every payment,
// analytics and storage dependency is local. No customer, gateway or Meta requests.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const root = path.resolve(__dirname, "..");
function loader() {
  const modules = new Map();
  function load(file) {
    const abs = path.resolve(root, file);
    if (modules.has(abs)) return modules.get(abs).exports;
    const module = { exports: {} }; modules.set(abs, module);
    const code = ts.transpileModule(fs.readFileSync(abs, "utf8"), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
    }).outputText;
    const localRequire = (name) => name.startsWith(".")
      ? load(path.resolve(path.dirname(abs), name + ".ts"))
      : require(name);
    new Function("require", "module", "exports", code)(localRequire, module, module.exports);
    return module.exports;
  }
  return load;
}
function storage() {
  const map = new Map();
  return { getItem: k => map.get(k) ?? null, setItem: (k, v) => map.set(k, String(v)), removeItem: k => map.delete(k) };
}
const query = "?experiment=D01&arm=prospecting&utm_source=meta&utm_medium=paid_social&utm_campaign=cc-web-d01&utm_content=ace-control&campaign_id=120000000000001&adset_id=120000000000002&ad_id=120000000000003";
const eventId = "cc-first-paid-12345678-1234-1234-1234-123456789abc";
function browser(search = query) {
  const pixels = [];
  global.window = { localStorage: storage(), sessionStorage: storage(), location: { search, pathname: "/design/ace-of-spades-feather" }, fbq: (...x) => pixels.push(x) };
  global.document = { referrer: "" };
  Object.defineProperty(global, "navigator", { configurable: true, value: { sendBeacon: () => true } });
  return pixels;
}

test("first paid touch survives catalogue navigation, reload and retargeting without being overwritten", () => {
  const a = loader()("lib/acquisition.ts"); const s = storage(); const now = Date.now();
  const first = a.captureAcquisition(s, query, "/design/ace-of-spades-feather", now);
  assert.equal(first.ad_id, "120000000000003"); assert.equal(first.arm, "prospecting");
  const reload = loader()("lib/acquisition.ts");
  assert.deepEqual(reload.captureAcquisition(s, "", "/checkout", now + 1000), first);
  assert.deepEqual(reload.captureAcquisition(s, query.replace("prospecting", "retargeting"), "/designs", now + 2000), first);
  assert.equal(reload.captureAcquisition(s, "", "/designs", now + a.ACQUISITION_WINDOW_MS + 1), undefined);
  assert.equal(s.getItem(a.ACQUISITION_KEY), null);
});

test("legacy D01 links work; unresolved IDs, unknown metadata and sensitive paths are not retained", () => {
  const a = loader()("lib/acquisition.ts");
  const acq = a.acquisitionFromUrl("?campaign=cc-web-d01&cc_arm=retargeting&cc_ad_id=120000000000003&cc_adset_id={{adset.id}}&email=private@example.invalid&fbclid=secret", "/designs");
  assert.equal(acq.experiment, "D01"); assert.equal(acq.arm, "retargeting"); assert.equal(acq.ad_id, "120000000000003");
  assert.equal(acq.adset_id, undefined); assert.equal(acq.email, undefined); assert.equal(acq.fbclid, undefined);
  assert.equal(a.acquisitionFromUrl(query, "/checkout/details/private-token"), undefined);
  assert.equal(a.acquisitionFromUrl("?campaign=D01&arm=prospecting", "/designs"), undefined);
  assert.equal(a.normalizeAcquisition({ ...acq, first_touch_at: "broken" }), undefined);
  assert.equal(a.normalizeAcquisition({ ...acq, provenance: "whatsapp_native" }), undefined);
});

test("expired session UTMs rotate; empty initial attribution can capture a later tagged visit", () => {
  const a = loader()("lib/acquisition.ts"); const s = storage(); const now = Date.now();
  const direct = a.analyticsSession(s, "", now);
  const paid = a.analyticsSession(s, query, now + 1000);
  assert.equal(direct.id, paid.id); assert.equal(paid.utm.utm_campaign, "cc-web-d01");
  const later = a.analyticsSession(s, "?utm_source=youtube&utm_medium=organic&utm_campaign=next", now + 31 * 60_000);
  assert.notEqual(later.id, paid.id); assert.equal(later.utm.utm_campaign, "next");
  assert.equal(later.utm.utm_content, undefined);
});

test("all canonical WhatsApp help contexts receive only the known website arm marker", () => {
  const a = loader()("lib/acquisition.ts"); const acq = a.acquisitionFromUrl(query, "/designs");
  for (const context of ["Need compatibility help", "Checking payment", "Finish delivery details", "Order follow-up", ""]) {
    const original = "https://wa.me/918999010753?text=" + encodeURIComponent(context);
    const decorated = a.attributedWhatsAppUrl(original, acq);
    const text = new URL(decorated).searchParams.get("text");
    assert.ok(text.endsWith("[ad:web-d01-prospecting]")); assert.ok(!text.includes(acq.ad_id));
    assert.equal(a.attributedWhatsAppUrl(decorated, acq), decorated);
    assert.equal(a.attributedWhatsAppUrl(original, undefined), original);
  }
  assert.equal(a.attributedWhatsAppUrl("https://example.invalid/help", acq), "https://example.invalid/help");
  assert.equal(a.attributedWhatsAppUrl("https://wa.me/910000000000", acq), "https://wa.me/910000000000");
});

test("proxy validation preserves bounded acquisition in both payment requests", () => {
  const load = loader(); const a = load("lib/acquisition.ts"); const v = load("lib/checkout/validation.ts");
  const acquisition = a.acquisitionFromUrl(query, "/designs");
  const order = { service: "diy", paymentOption: "advance", tier: "classic", method: "self", product: { name: "Ace", price: 2999 }, paymentDetails: { price: 2999, total: 2999, payNow: 1000 }, acquisition: { ...acquisition, customer_email: "private@example.invalid" } };
  const stash = v.validateCreateRazorpayOrder({ amount: 100000, order });
  const finalize = v.validateOrderCreate({ ...order, razorpayPaymentId: "pay_test", razorpayOrderId: "order_test", razorpaySignature: "mock" });
  assert.equal(stash.ok, true); assert.equal(finalize.ok, true);
  assert.deepEqual(stash.data.order.acquisition, acquisition); assert.deepEqual(finalize.data.acquisition, acquisition);
  assert.equal(v.validateCreateRazorpayOrder({ amount: 100000, order: {} }).ok, false);
});

test("Razorpay success requires server payment verification and persists identical acquisition in stash/finalize", async () => {
  for (const response of [
    { success: true },
    { success: false, payment_verified: false },
    { success: true, payment_verified: true, verified_amount: 1000, first_paid_event_id: eventId, order_number: "CC-TEST" },
  ]) {
    browser(); const load = loader(); const calls = [];
    global.fetch = async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) });
      return { ok: true, json: async () => calls.length === 1 ? { ok: true, orderId: "order_mock", keyId: "rzp_mock", amount: 100000, currency: "INR" } : response };
    };
    window.Razorpay = class { constructor(options) { this.options = options; } open() { void this.options.handler({ razorpay_payment_id: "pay_mock", razorpay_order_id: "order_mock", razorpay_signature: "mock" }); } };
    const result = await load("lib/checkout/razorpay.ts").startCheckout({ amount: 100000, description: "Test", order: { kind: "catalog" } });
    assert.equal(result.status, response.first_paid_event_id ? "success" : "processing");
    assert.deepEqual(calls[0].body.order.acquisition, calls[1].body.acquisition);
    assert.equal(calls[1].body.acquisition.provenance, "website_click");
    if (result.status === "success") { assert.equal(result.verifiedAmount, 1000); assert.equal(result.firstPaidEventId, eventId); }
  }
});

test("pending/false success never emits Purchase; verified first payment deduplicates across reload; balance stays custom", () => {
  const calls = browser(); let load = loader(); let analytics = load("lib/analytics.ts");
  analytics.track({ name: "payment_pending" });
  analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: false, eventId });
  assert.equal(calls.filter(x => x[1] === "Purchase").length, 0);
  analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: true, eventId });
  analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: true, eventId });
  load = loader(); analytics = load("lib/analytics.ts");
  analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: true, eventId });
  analytics.track({ name: "balance_paid", value: 1999 });
  const purchases = calls.filter(x => x[1] === "Purchase");
  assert.equal(purchases.length, 1); assert.deepEqual(purchases[0], ["track", "Purchase", { value: 1000, currency: "INR" }, { eventID: eventId }]);
  assert.ok(calls.some(x => x[0] === "trackCustom" && x[1] === "balance_paid"));
});

test("verified balance response succeeds without acquiring another first-paid order", async () => {
  browser(); const load = loader(); let requests = 0;
  global.fetch = async () => ({ ok: true, json: async () => ++requests === 1
    ? { ok: true, orderId: "order_balance_mock", keyId: "rzp_mock", amount: 199900 }
    : { success: true, payment_verified: true, verified_amount: 1999, order_number: "CC-TEST" } });
  window.Razorpay = class { constructor(options) { this.options = options; } open() { void this.options.handler({ razorpay_payment_id: "pay_balance_mock", razorpay_order_id: "order_balance_mock", razorpay_signature: "mock" }); } };
  const result = await load("lib/checkout/razorpay.ts").startCheckout({ amount: 199900, description: "Balance", order: { kind: "balance", orderNumber: "CC-TEST" }, persistPath: "/api/orders/balance" });
  assert.equal(result.status, "success"); assert.equal(result.verifiedAmount, 1999);
  assert.equal(result.firstPaidEventId, undefined);
});

test("corrupt or blocked storage never fabricates acquisition or prevents payment verification", () => {
  const a = loader()("lib/acquisition.ts"); const broken = { getItem() { throw Error("blocked"); }, setItem() { throw Error("blocked"); }, removeItem() { throw Error("blocked"); } };
  assert.equal(a.captureAcquisition(broken, query, "/designs").arm, "prospecting");
  assert.equal(a.captureAcquisition(broken, "", "/designs"), undefined);
  assert.equal(a.analyticsSession(broken, query).utm.utm_source, "meta");
  const firstPaid = loader()("lib/first-paid.ts"); let sent = 0;
  firstPaid.sendFirstPaidPixelOnce(eventId, () => sent++, broken);
  firstPaid.sendFirstPaidPixelOnce(eventId, () => sent++, broken);
  assert.equal(sent, 1);
  assert.equal(firstPaid.isVerifiedFirstPayment({ success: true, payment_verified: true, verified_amount: -1, first_paid_event_id: eventId }), false);
});

test("events before Pixel bootstrap retain route context and flush once in order", () => {
  browser(); delete window.fbq;
  window.location.origin = "https://carboncraft.in";
  const load = loader(), analytics = load("lib/analytics.ts"), meta = load("lib/meta-pixel.ts");
  analytics.trackPageView(); analytics.trackPageView();
  analytics.track({ name: "view_design", slug: "ace-of-spades-feather" });
  window.location.pathname = "/checkout";
  analytics.trackPageView();
  analytics.track({ name: "checkout_started", plan: "deposit", slug: "ace-of-spades-feather" });
  const calls = []; window.fbq = (...args) => calls.push(args); meta.flushMetaEvents(); meta.flushMetaEvents();
  assert.deepEqual(calls.map(x => x[1]), ["PageView", "ViewContent", "PageView", "InitiateCheckout"]);
  assert.equal(calls[0][2].page_location, "https://carboncraft.in/design/ace-of-spades-feather");
  assert.equal(calls[2][2].page_path, "/checkout");
  assert.equal(calls[1][2].currency, "INR"); assert.equal(calls[3][2].currency, "INR");
  window.location.pathname = "/checkout/details/private-token";
  assert.equal(meta.pixelPageContext().page_path, "/checkout/details/[order]");
});

test("only checkout entry is InitiateCheckout; late verified Purchase stays single", () => {
  const calls = browser(); const load = loader(), analytics = load("lib/analytics.ts");
  for (const name of ["reserve_click", "checkout_started", "payment_started"]) analytics.track({ name, plan: "deposit", slug: "ace-of-spades-feather" });
  analytics.track({ name: "custom_book_click", tier: "classic", method: "self", images: 1 });
  assert.equal(calls.filter(x => x[1] === "InitiateCheckout").length, 1);
  delete window.fbq;
  for (let i = 0; i < 2; i++) analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: true, eventId });
  window.fbq = (...args) => calls.push(args); load("lib/meta-pixel.ts").flushMetaEvents();
  assert.equal(calls.filter(x => x[1] === "Purchase").length, 1);
});

test("a broken GA sink cannot drop Meta, and absent bootstrap buffering is bounded", () => {
  const calls = browser(); window.gtag = () => { throw Error("analytics unavailable"); };
  const load = loader(), analytics = load("lib/analytics.ts"), meta = load("lib/meta-pixel.ts");
  analytics.track({ name: "video_open", id: "tutorial", context: "help" });
  assert.ok(calls.some(x => x[0] === "trackCustom" && x[1] === "video_open"));
  delete window.fbq;
  analytics.track({ name: "payment_success", plan: "deposit", value: 1000, paymentVerified: true, eventId });
  for (let i = 0; i < 110; i++) analytics.track({ name: "view_design", slug: "ace-of-spades-feather" });
  const drained = []; window.fbq = (...args) => drained.push(args); meta.flushMetaEvents();
  assert.equal(drained.length, 100); assert.equal(drained.filter(x => x[1] === "Purchase").length, 1);
});


const d02Query = query.replaceAll("D01", "D02").replaceAll("cc-web-d01", "cc-web-d02");
const d02Creatives = ["ace-control", "trader-challenger", "lucky-number", "ace-discovery", "crown-discovery", "zodiac-cancer"];
test("D02 preserves creative and raw identity without reassigning an earlier D01 paid touch", () => {
  const a = loader()("lib/acquisition.ts"); const now = Date.now();
  for (const creative of d02Creatives) {
    const search = d02Query.replace("ace-control", creative);
    const s = storage(); const first = a.captureAcquisition(s, search, "/design/xau-usd-trader", now);
    assert.equal(first.experiment, "D02"); assert.equal(first.arm, "prospecting");
    assert.equal(first.utm_content, creative); assert.equal(first.ad_id, "120000000000003");
    assert.deepEqual(a.captureAcquisition(s, d02Query, "/designs", now + 1000), first);
    assert.deepEqual(a.captureAcquisition(s, "", "/checkout", now + 2000), first);
    assert.equal(a.acquisitionFromUrl(search.replace("experiment=D02", "campaign=cc-web-d02"), "/designs").experiment, "D02");
    assert.equal(a.acquisitionFromUrl(search.replace("experiment=D02", "experiment=CC-202609-D02"), "/designs").experiment, "D02");
  }
  const prior = storage(); const d01 = a.captureAcquisition(prior, query, "/designs", now);
  assert.deepEqual(a.captureAcquisition(prior, d02Query, "/design/xau-usd-trader", now + 1000), d01);
  assert.equal(a.captureAcquisition(prior, d02Query, "/design/xau-usd-trader", now + a.ACQUISITION_WINDOW_MS + 1).experiment, "D02");
  assert.equal(a.acquisitionFromUrl("?experiment=D02&arm=retargeting", "/designs"), undefined);
  assert.equal(a.acquisitionFromUrl("?experiment=D03&arm=prospecting", "/designs"), undefined);
  const generic = a.acquisitionFromUrl(d02Query.replace("D02", "D03"), "/designs");
  assert.equal(generic.experiment, undefined); assert.equal(generic.arm, undefined);
  assert.equal(generic.ad_id, "120000000000003");
});

test("D02 WhatsApp help tags distinguish known creative labels without claiming native referrals", () => {
  const a = loader()("lib/acquisition.ts");
  const original = "https://wa.me/918999010753?text=" + encodeURIComponent("Help with my card [ad:web-d01-retargeting]");
  for (const creative of [...d02Creatives, "unknown-creative", "private@example.invalid"]) {
    const acq = a.acquisitionFromUrl(d02Query.replace("ace-control", encodeURIComponent(creative)), "/designs");
    const decorated = a.attributedWhatsAppUrl(original, acq);
    const text = new URL(decorated).searchParams.get("text");
    const suffix = d02Creatives.includes(creative) ? "-" + creative : "";
    assert.equal(text, `Help with my card [ad:web-d02-prospecting${suffix}]`);
    assert.equal(a.attributedWhatsAppUrl(decorated, acq), decorated);
    assert.ok(!text.includes(acq.ad_id)); assert.equal(acq.provenance, "website_click");
    assert.equal(a.attributedWhatsAppUrl("https://wa.me/910000000000", acq), "https://wa.me/910000000000");
    assert.equal(a.attributedWhatsAppUrl(original, { ...acq, arm: "retargeting" }), original);
  }
});

test("D02 gateway stash and finalization retain the same validated creative, first touch and raw ad IDs", () => {
  const load = loader(); const a = load("lib/acquisition.ts"); const v = load("lib/checkout/validation.ts");
  for (const creative of d02Creatives) {
    const acquisition = a.acquisitionFromUrl(d02Query.replace("ace-control", creative), "/design/xau-usd-trader");
    const order = { service: "diy", paymentOption: "advance", tier: "classic", method: "self", product: { name: "Trader", price: 2999 }, paymentDetails: { price: 2999, total: 2999, payNow: 1000 }, acquisition };
    const stash = v.validateCreateRazorpayOrder({ amount: 100000, order });
    const finalize = v.validateOrderCreate({ ...order, razorpayPaymentId: "pay_test", razorpayOrderId: "order_test", razorpaySignature: "mock" });
    assert.equal(stash.ok, true); assert.equal(finalize.ok, true);
    assert.deepEqual(stash.data.order.acquisition, acquisition); assert.deepEqual(finalize.data.acquisition, acquisition);
  }
});

test("D02 discovery cells keep distinct first ad-set identities and replace old WhatsApp markers", () => {
  const a = loader()("lib/acquisition.ts"); const now = Date.now();
  const creatives = ["ace-discovery", "crown-discovery", "zodiac-cancer"];
  for (const [index, creative] of creatives.entries()) {
    const adset = String(120000000000100 + index); const ad = String(120000000000200 + index);
    const search = d02Query.replace("ace-control", creative).replace("120000000000002", adset).replace("120000000000003", ad);
    const s = storage(); const first = a.captureAcquisition(s, search, "/designs", now);
    assert.equal(first.adset_id, adset); assert.equal(first.ad_id, ad);
    assert.deepEqual(a.captureAcquisition(s, d02Query, "/design/cancer", now + 1000), first);
    assert.deepEqual(a.captureAcquisition(s, "", "/checkout", now + 2000), first);
    for (const previous of d02Creatives) {
      const original = "https://wa.me/918999010753?text=" + encodeURIComponent(`Help choosing [ad:web-d02-prospecting-${previous}]`);
      const decorated = a.attributedWhatsAppUrl(original, first);
      assert.equal(new URL(decorated).searchParams.get("text"), `Help choosing [ad:web-d02-prospecting-${creative}]`);
      assert.equal(a.attributedWhatsAppUrl(decorated, first), decorated);
    }
    const oldStorage = storage(); const oldTouch = a.captureAcquisition(oldStorage, d02Query, "/designs", now);
    assert.deepEqual(a.captureAcquisition(oldStorage, search, "/designs", now + 1000), oldTouch);
    assert.equal(a.captureAcquisition(oldStorage, search, "/designs", now + a.ACQUISITION_WINDOW_MS + 1).utm_content, creative);
  }
});

test("D02 dismissal makes no finalization request and cannot report a verified payment", async () => {
  const pixels = browser(d02Query); const load = loader(); const calls = [];
  global.fetch = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    return { ok: true, json: async () => ({ ok: true, orderId: "order_mock", keyId: "rzp_mock", amount: 100000 }) };
  };
  window.Razorpay = class { constructor(options) { this.options = options; } open() { this.options.modal.ondismiss(); } };
  const result = await load("lib/checkout/razorpay.ts").startCheckout({ amount: 100000, description: "Test", order: { kind: "catalog" } });
  assert.deepEqual(result, { status: "dismissed" }); assert.equal(calls.length, 1);
  assert.equal(calls[0].body.order.acquisition.experiment, "D02");
  load("lib/analytics.ts").track({ name: "payment_pending" });
  assert.equal(pixels.filter(x => x[1] === "Purchase").length, 0);
});


const p03Query = query.replaceAll("D01", "P03").replaceAll("cc-web-d01", "cc-web-p03");
test("P03 catalogue acquisition survives another design and checkout without taking over an earlier paid touch", () => {
  const a = loader()("lib/acquisition.ts"); const now = Date.now();
  for (const creative of ["ace-control", "trader-reference", "lucky-number"]) {
    const search = p03Query.replace("ace-control", creative);
    const s = storage(); const first = a.captureAcquisition(s, search, "/designs", now);
    assert.equal(first.experiment, "P03"); assert.equal(first.arm, "prospecting");
    assert.equal(first.utm_campaign, "cc-web-p03"); assert.equal(first.utm_content, creative);
    assert.equal(first.ad_id, "120000000000003"); assert.equal(first.landing_path, "/designs");
    const reload = loader()("lib/acquisition.ts");
    assert.deepEqual(reload.captureAcquisition(s, "", "/design/audi-sport", now + 1000), first);
    assert.deepEqual(reload.captureAcquisition(s, "", "/checkout", now + 2000), first);
    assert.equal(a.acquisitionFromUrl(search.replace("experiment=P03", "campaign=cc-web-p03"), "/designs").experiment, "P03");
    assert.equal(a.acquisitionFromUrl(search.replace("experiment=P03", "experiment=CC-202609-P03"), "/designs").experiment, "P03");
  }
  const prior = storage(); const d02 = a.captureAcquisition(prior, d02Query, "/design/xau-usd-trader", now);
  assert.deepEqual(a.captureAcquisition(prior, p03Query, "/designs", now + 1000), d02);
  assert.equal(a.captureAcquisition(prior, p03Query, "/designs", now + a.ACQUISITION_WINDOW_MS + 1).experiment, "P03");
  assert.equal(a.acquisitionFromUrl("?experiment=P03&arm=retargeting", "/designs"), undefined);
});

test("P03 WhatsApp help keeps only a single bounded creative tag and never invents an ad referral", () => {
  const a = loader()("lib/acquisition.ts");
  for (const creative of ["ace-control", "trader-reference", "lucky-number", "unknown-creative"]) {
    const acq = a.acquisitionFromUrl(p03Query.replace("ace-control", creative), "/designs");
    const original = "https://wa.me/918999010753?text=" + encodeURIComponent("Help choosing a design [ad:web-d02-prospecting-ace-control]");
    const decorated = a.attributedWhatsAppUrl(original, acq);
    const suffix = creative === "unknown-creative" ? "" : `-${creative}`;
    assert.equal(new URL(decorated).searchParams.get("text"), `Help choosing a design [ad:web-p03-prospecting${suffix}]`);
    assert.equal(a.attributedWhatsAppUrl(decorated, acq), decorated);
    assert.equal(acq.provenance, "website_click");
    assert.ok(!new URL(decorated).searchParams.get("text").includes(acq.ad_id));
    assert.equal(a.attributedWhatsAppUrl("https://wa.me/910000000000", acq), "https://wa.me/910000000000");
  }
});

test("P03 gateway stash and finalization preserve catalogue origin when a different design is purchased", () => {
  const load = loader(); const a = load("lib/acquisition.ts"); const v = load("lib/checkout/validation.ts");
  for (const creative of ["ace-control", "trader-reference", "lucky-number"]) {
    const acquisition = a.acquisitionFromUrl(p03Query.replace("ace-control", creative), "/designs");
    const order = { service: "diy", paymentOption: "advance", tier: "classic", method: "self", product: { name: "Audi Sport", price: 2999 }, paymentDetails: { price: 2999, total: 2999, payNow: 1000 }, acquisition };
    const stash = v.validateCreateRazorpayOrder({ amount: 100000, order });
    const finalize = v.validateOrderCreate({ ...order, razorpayPaymentId: "pay_test", razorpayOrderId: "order_test", razorpaySignature: "mock" });
    assert.equal(stash.ok, true); assert.equal(finalize.ok, true);
    assert.deepEqual(stash.data.order.acquisition, acquisition); assert.deepEqual(finalize.data.acquisition, acquisition);
    assert.equal(finalize.data.product.name, "Audi Sport");
    assert.equal(finalize.data.acquisition.landing_path, "/designs");
  }
});


test("T01 cells preserve payment identity and distinct assistance tags without overwriting earlier touches", () => {
  const load = loader(); const a = load("lib/acquisition.ts"); const v = load("lib/checkout/validation.ts");
  for (const [i, creative] of ["ace", "trader", "crown", "cancer"].entries()) {
    const q = `?experiment=T01&arm=prospecting&utm_source=instagram&utm_medium=paid_social&utm_campaign=cc-web-t01&utm_content=${creative}&campaign_id=120000000000001&adset_id=${120000000000100+i}&ad_id=${120000000000200+i}`;
    const acq = a.acquisitionFromUrl(q, "/designs");
    assert.equal(acq.experiment, "T01"); assert.equal(acq.ad_id, String(120000000000200+i));
    const order = { service: "diy", paymentOption: "advance", tier: "classic", method: "self", product: { name: "Cancer", price: 2999 }, paymentDetails: { price: 2999, total: 2999, payNow: 1000 }, acquisition: acq };
    assert.deepEqual(v.validateCreateRazorpayOrder({ amount: 100000, order }).data.order.acquisition, acq);
    assert.deepEqual(v.validateOrderCreate({ ...order, razorpayPaymentId: "pay_test", razorpayOrderId: "order_test", razorpaySignature: "mock" }).data.acquisition, acq);
    const url = a.attributedWhatsAppUrl("https://wa.me/918999010753?text="+encodeURIComponent("Help [ad:web-d02-prospecting-zodiac-cancer]"), acq);
    assert.equal(new URL(url).searchParams.get("text"), `Help [ad:web-t01-prospecting-${creative}]`);
    assert.equal(a.attributedWhatsAppUrl(url, acq), url);
    const st = storage(); const prior = a.captureAcquisition(st, query, "/designs");
    assert.deepEqual(a.captureAcquisition(st, q, "/designs"), prior);
  }
});

test("T01 creative label survives the supported first-party event metadata contract", async () => {
  browser(query.replaceAll('D01','T01').replaceAll('d01','t01').replace('ace-control','trader'));
  const blobs = [];
  Object.defineProperty(global, 'navigator', { configurable:true, value:{ sendBeacon:(_url,blob)=>{blobs.push(blob);return true;} } });
  const analytics=loader()('lib/analytics.ts');
  analytics.trackPageView();analytics.track({name:'checkout_started',plan:'deposit',slug:'cancer'});
  for(const blob of blobs){const row=JSON.parse(await blob.text()).events[0];assert.equal(row.utm_campaign,'cc-web-t01');assert.equal(row.meta.utm_content,'trader');}
  assert.equal(blobs.length,2);
});

test('GA4 queues early events, sends one page view per path, and deduplicates INR purchase separately from Meta',()=>{
 const pixels=browser();const calls=[];const load=loader();const a=load('lib/analytics.ts');
 a.trackPageView();a.trackPageView();
 a.track({name:'view_design',slug:'cc-n365'});
 a.track({name:'checkout_started',slug:'cc-n365',plan:'deposit'});
 a.track({name:'payment_success',plan:'deposit',value:1000,paymentVerified:false,eventId,slug:'cc-n365'});
 const paid={name:'payment_success',plan:'deposit',value:1000,paymentVerified:true,eventId,slug:'cc-n365'};
 a.track(paid);a.track(paid);
 window.gtag=(...args)=>calls.push(args);load('lib/google-analytics.ts').flushGoogleEvents();
 assert.equal(calls.filter(x=>x[1]==='page_view').length,1);
 assert.equal(calls.filter(x=>x[1]==='view_item').length,1);
 assert.equal(calls.filter(x=>x[1]==='begin_checkout').length,1);
 assert.equal(calls.filter(x=>x[1]==='purchase').length,1);
 assert.deepEqual(calls.find(x=>x[1]==='purchase')[2],{transaction_id:eventId,value:1000,currency:'INR',items:[{item_id:'cc-n365',quantity:1}]});
 assert.equal(pixels.filter(x=>x[1]==='Purchase').length,1);
 loader()('lib/analytics.ts').track(paid);
 assert.equal(calls.filter(x=>x[1]==='purchase').length,1);
 assert.equal(calls.filter(x=>x[1]==='payment_success').length,1);
 window.location.pathname='/designs/travel';a.trackPageView();
 assert.equal(calls.filter(x=>x[1]==='page_view').length,2);
});

test('a hosting-installed Google tag owns only the initial document view; app navigation still tracks once',()=>{
 const pixels=browser();const calls=[];window.__ccGaExternalPageView=true;window.gtag=(...x)=>calls.push(x);
 const a=loader()('lib/analytics.ts');a.trackPageView();a.trackPageView();
 assert.equal(calls.filter(x=>x[1]==='page_view').length,0);assert.equal(pixels.filter(x=>x[1]==='PageView').length,1);
 window.location.pathname='/designs/prestige';a.trackPageView();a.trackPageView();
 assert.equal(calls.filter(x=>x[1]==='page_view').length,1);assert.equal(pixels.filter(x=>x[1]==='PageView').length,2);
});


test("five-Reel Sales restart retains distinct assistance markers and first-touch IDs", () => {
  const a = loader()("lib/acquisition.ts");
  for (const key of ["ace-hv23", "crown-hv23", "millionaires-hv23", "bitcoin-hv23", "company-hv23"]) {
    const q = query.replaceAll("D01", "D02").replaceAll("d01", "d02").replace("ace-control", key);
    const s = storage(); const first = a.captureAcquisition(s, q, "/designs");
    assert.equal(first.utm_content, key);
    assert.equal(a.captureAcquisition(s, "", "/checkout").ad_id, first.ad_id);
    const help = a.attributedWhatsAppUrl("https://wa.me/918999010753?text=Help%20%5Bad%3Aweb-d02-prospecting-ace-control%5D", first);
    assert.equal(new URL(help).searchParams.get("text"), `Help [ad:web-d02-prospecting-${key}]`);
    assert.equal(a.attributedWhatsAppUrl(help, first), help);
  }
});

test('portfolio entrants retain first identity and replace repeated new/old WhatsApp markers', () => {
 const a=loader()('lib/acquisition.ts');
 for(const key of ['name-crown-p27','scrooge-p27','portrait-p05','monopoly-p05']) {
   const q=query.replaceAll('D01','D02').replaceAll('d01','d02').replace('ace-control',key);
   const s=storage(), first=a.captureAcquisition(s,q,'/designs');
   assert.equal(first.utm_content,key);
   assert.deepEqual(a.captureAcquisition(s,query,'/designs'),first);
   for(const old of ['company-hv23','name-crown-p27','scrooge-p27','portrait-p05','monopoly-p05']) {
     const input='https://wa.me/918999010753?text='+encodeURIComponent(`Help [ad:web-d02-prospecting-${old}]`);
     const decorated=a.attributedWhatsAppUrl(input,first);
     assert.equal(new URL(decorated).searchParams.get('text'),`Help [ad:web-d02-prospecting-${key}]`);
     assert.equal(a.attributedWhatsAppUrl(decorated,first),decorated);
   }
 }
});

test('UAE public routes keep attribution without replacing an earlier India touch', () => {
 const a=loader()('lib/acquisition.ts'), s=storage();
 for(const route of ['/ae','/ae/designs','/ae/design/crown-7']) {
   assert.ok(a.acquisitionFromUrl(query,route));
 }
 for(const route of ['/ae/checkout','/ae/order/private-token','/ae/design/crown?secret=x']) {
   assert.equal(a.acquisitionFromUrl(query,route),undefined);
 }
 const india=a.captureAcquisition(s,query,'/designs');
 const later=a.captureAcquisition(s,query.replace('ace-control','uae-creative'),'/ae/designs');
 assert.deepEqual(later,india);
});

test('AED verified Purchase uses AED; missing UAE currency cannot become INR', () => {
 const pixels=browser(); window.location.pathname='/ae/checkout';
 const a=loader()('lib/analytics.ts');
 const event={name:'payment_success',plan:'deposit',value:349,paymentVerified:true,eventId};
 a.track(event);
 assert.equal(pixels.filter(x=>x[1]==='Purchase').length,0);
 a.track({...event,currency:'AED',market:'AE'});
 const purchases=pixels.filter(x=>x[1]==='Purchase');
 assert.equal(purchases.length,1);
 assert.deepEqual(purchases[0][2],{value:349,currency:'AED'});
});

test('UAE funded cells retain AE01 identity through catalogue navigation', () => {
  const m=loader()('lib/acquisition.ts'); const s=storage();
  const q='?experiment=AE01&arm=prospecting&utm_source=instagram&utm_medium=paid_social&utm_campaign=cc-web-ae01&campaign_id=120250812800830429&adset_id=120000000000002&ad_id=120000000000003';
  const first=m.captureAcquisition(s,q,'/ae');
  assert.equal(first.experiment,'AE01'); assert.equal(first.arm,'prospecting');
  assert.deepEqual(m.captureAcquisition(s,'','/ae/designs'),first);
});


test('October replacement creatives preserve raw ad IDs through gateway and finalization validation', () => {
 const load=loader(), a=load('lib/acquisition.ts'), v=load('lib/checkout/validation.ts');
 for(const creative of ['portrait-p05','monopoly-p05']) {
  const q='?campaign=cc-web-d02&arm=prospecting&utm_source=meta&utm_medium=paid_social&utm_campaign=cc-web-d02&utm_content='+creative+'&campaign_id=120250620846170429&adset_id=120000000000002&ad_id=120000000000003';
  const acquisition=a.acquisitionFromUrl(q,'/designs');
  assert.equal(acquisition.experiment,'D02');
  assert.equal(acquisition.utm_content,creative);
  assert.equal(acquisition.campaign_id,'120250620846170429');
  assert.equal(acquisition.adset_id,'120000000000002');
  assert.equal(acquisition.ad_id,'120000000000003');
  const order={service:'diy',paymentOption:'advance',tier:'classic',method:'self',product:{name:'Catalogue selection',price:2999},paymentDetails:{price:2999,total:2999,payNow:1000},acquisition};
  const stash=v.validateCreateRazorpayOrder({amount:100000,order});
  const final=v.validateOrderCreate({...order,razorpayPaymentId:'pay_test',razorpayOrderId:'order_test',razorpaySignature:'mock'});
  assert.equal(stash.ok,true);assert.equal(final.ok,true);
  assert.deepEqual(stash.data.order.acquisition,acquisition);
  assert.deepEqual(final.data.acquisition,acquisition);
 }
});
