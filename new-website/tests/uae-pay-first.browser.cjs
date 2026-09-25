// Mocked callbacks only: no gateway, customer messages or live API writes.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const base = process.env.PREVIEW_URL || "http://localhost:3099";
(async () => {
  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox"],
  });
  for (const mode of ["success", "custom", "missing-token", "pending"]) {
    const page = await browser.newPage();
    let payBody, detailsBody;
    await page.addInitScript(() => {
      window.Razorpay = class {
        constructor(options) {
          this.options = options;
        }
        open() {
          this.options.handler({
            razorpay_payment_id: "synthetic_payment",
            razorpay_order_id: "synthetic_order",
            razorpay_signature: "synthetic_signature",
          });
        }
      };
    });
    await page.route("**/*", (r) => {
      const url = r.request().url();
      if (url.endsWith("/api/razorpay/order")) {
        payBody = r.request().postDataJSON();
        return r.fulfill({
          json: {
            ok: true,
            orderId: "synthetic_order",
            keyId: "test",
            amount: 4900,
            currency: "AED",
          },
        });
      }
      if (url.endsWith("/api/orders/create"))
        return r.fulfill({
          json:
            mode === "pending"
              ? { success: true, payment_verified: false }
              : {
                  success: true,
                  payment_verified: true,
                  verified_amount: 49,
                  verified_currency: "AED",
                  first_paid_event_id:
                    "cc-first-paid-12345678-1234-1234-1234-123456789abc",
                  order_number: "SYNTHETIC-" + mode,
                  order_token:
                    mode !== "missing-token" ? "synthetic_secret" : undefined,
                  customer_phone: "+971501234567",
                  customer_email: "test@example.invalid",
                },
        });
      if (url.endsWith("/api/orders/complete-details")) {
        detailsBody = r.request().postDataJSON();
        return r.fulfill({ json: { success: true } });
      }
      if (r.request().method() !== "GET" || !url.startsWith(base))
        return r.abort();
      return r.continue();
    });
    if (mode === "custom") {
      await page.addInitScript(() => sessionStorage.setItem("cc_custom_draft_ae", JSON.stringify({refs:[{ref:"12345678-1234-1234-1234-123456789abc",name:"design.png"}],note:"Minimal artwork"})));
    }
    await page.goto(base + "/ae/checkout?design=" + (mode === "custom" ? "custom" : "cc-n365"));
    assert.equal(await page.locator("input,select,textarea").count(), 0);
    await page
      .getByRole("button", {
        name: "Reserve this design for AED 49",
        exact: true,
      })
      .click();
    if (mode === "pending") {
      await page
        .getByText("We're checking your payment", { exact: false })
        .waitFor();
      assert(!page.url().includes("/details/"));
      assert(
        await page
          .getByRole("button", {
            name: "Reserve this design for AED 49",
            exact: true,
          })
          .isDisabled(),
      );
      assert.equal(await page.locator("input").count(), 0);
    } else {
      await page.waitForURL("**/ae/checkout/details/**");
      assert(!page.url().includes("synthetic_secret"));
      if (mode === "missing-token") {
        await page
          .getByText("Finish your order details", { exact: true })
          .waitFor();
        assert.equal(await page.locator("form").count(), 0);
        assert.equal(
          await page.getByText("Payment received", { exact: true }).count(),
          0,
        );
      } else {
        await page.getByText("Order confirmed", { exact: true }).waitFor();
        await page.reload();
        await page.getByLabel("Name to engrave", { exact: true }).fill("TEST");
        await page
          .getByLabel("Delivery name", { exact: true })
          .fill("Test Person");
        await page
          .getByLabel("Building, apartment and street")
          .fill("Synthetic address");
        await page.getByLabel("City", { exact: true }).fill("Dubai");
        await page.getByLabel("Emirate", { exact: true }).selectOption("Dubai");
        await page
          .getByRole("button", { name: "Save delivery details" })
          .click();
        await page.waitForURL("**/ae/checkout/done?**");
        assert.equal(detailsBody.shippingCountry, "AE");
        assert.equal(detailsBody.market, "AE");
        assert.equal(detailsBody.orderToken, "synthetic_secret");
        assert.equal(detailsBody.whatsappNumber, "+971501234567");
        assert(!("shippingPincode" in detailsBody));
      }
    }
    assert.equal(payBody.amount, 4900);
    assert.equal(payBody.order.paymentDetails.total, mode === "custom" ? 449 : 349);
    if (mode === "custom") {
      assert.equal(payBody.order.kind, "custom");
      assert.equal(payBody.order.customImageRefs.length, 1);
      assert.equal(payBody.order.requirements, "Minimal artwork");
      assert((await page.locator("body").innerText()).includes("AED 400 remains payable"));
    }
    assert(!("shippingAddress" in payBody.order));
    assert(!("nameOnCard" in payBody.order));
    await page.close();
  }
  await browser.close();
  console.log(
    "PASS pay-first callback→postpay details, token reload/missing-token safety, pending payment does not unlock details",
  );
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
