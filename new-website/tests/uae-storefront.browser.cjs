// Run against a local production preview; no external services or payments.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const base = process.env.PREVIEW_URL || "http://localhost:3098";
(async () => {
  const b = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
  const p = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.route("**/*", (r) =>
    r.request().url().startsWith(base) ? r.continue() : r.abort(),
  );
  await p.goto(base + "/ae");
  await p.getByRole("link", { name: "Explore the collection →" }).click();
  await p.waitForURL("**/ae/designs");
  await p.locator("a.card-visual").first().click();
  await p.waitForURL("**/ae/design/**");
  assert(await p.getByText("Classic · Self-transfer kit").isVisible());
  assert.equal(await p.getByRole("button", { name: /TapNpay/ }).count(), 0);
  await p.getByRole("link", { name: "View UAE order preview" }).click();
  await p.waitForURL("**/ae/checkout?**");
  assert(await p.getByText("Payments are not open yet.").isVisible());
  assert(
    await p
      .getByRole("button", { name: "UAE checkout coming soon" })
      .isDisabled(),
  );
  assert.equal(
    await p
      .getByText("Pay AED 49 to book; AED 300 before dispatch.", {
        exact: false,
      })
      .count(),
    1,
  );
  assert.equal(
    await p.locator('input[name="phone"]').getAttribute("placeholder"),
    "+971 50 123 4567",
  );
  await p.locator("aside img").evaluate((img) => img.decode());
  assert(await p.locator("aside img").evaluate((img) => img.naturalWidth > 0));
  assert(await p.getByText("The AED 49 advance is refundable until engraving starts.", {exact:false}).isVisible());
  await p.screenshot({ path: "/tmp/uae-checkout-mobile.png", fullPage: true });
  await p.goto(base + "/ae/checkout/done?order=unknown");
  assert(
    await p
      .getByText("We cannot verify an order from this page alone.", {
        exact: false,
      })
      .isVisible(),
  );
  await p.goto(base + "/design/cc-n365");
  assert(await p.getByRole("button", { name: /TapNpay/ }).isVisible());
  assert(await p.getByText("Free India shipping", { exact: true }).isVisible());
  assert.deepEqual(errors, []);
  console.log(
    "PASS mobile UAE browse → product → gated checkout; receipt fallback; India service/price unchanged; no JS errors",
  );
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
