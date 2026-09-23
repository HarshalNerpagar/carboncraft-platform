/** Lead desk browser checks. Synthetic data only; every external request blocked. */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
const root = fileURLToPath(new URL("../", import.meta.url));
const base = "http://127.0.0.1:5195";
const server = spawn(
  process.execPath,
  [
    "node_modules/vite/bin/vite.js",
    "--host",
    "127.0.0.1",
    "--port",
    "5195",
    "--strictPort",
  ],
  {
    cwd: root,
    env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` },
    stdio: "ignore",
  },
);
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(check, label) {
  for (let i = 0; i < 200; i++) {
    if (await check()) return;
    await delay(75);
  }
  throw Error(`Timed out: ${label}`);
}
let browser;
try {
  await until(async () => {
    try {
      return (await fetch(base)).ok;
    } catch {
      return false;
    }
  }, "preview");
  browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
  async function fixture({
    mobile = false,
    role = "agent",
    empty = false,
  } = {}) {
    const page = await browser.newPage({
      viewport: mobile
        ? { width: 390, height: 844 }
        : { width: 1560, height: 1000 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.routeWebSocket(/.*/, () => {});
    const brand = {
      id: "brand-test",
      slug: "carboncraft",
      name: "CarbonCraft",
      color: "#333",
    };
    const agent = {
      id: "agent-test",
      name: "Test agent",
      role,
      is_active: true,
    };
    const time = new Date().toISOString();
    const first = {
      conversation_id: "conversation-test",
      customer_name: "Synthetic Lead",
      phone: "Test phone",
      queue: "ready",
      priority_score: 80,
      priority_reasons: ["Asked to place an order"],
      status: "handoff",
      assigned_agent_id: null,
      assigned_agent_name: null,
      stage: "ready_order",
      language: "en",
      service: "full_service",
      design: "Ace",
      colour: "black",
      product_family: "classic",
      last_activity_at: time,
      button_selections: 5,
      link_opens: 2,
      flow_version: "test-v1",
      cohort: "ads",
      response_state: "needs_reply",
      waiting_since: new Date(Date.now() - 12 * 60000).toISOString(),
      last_human_reply_at: null,
      last_customer_preview: "I like the black card. How do I book it?",
    };
    const second = {
      ...first,
      conversation_id: "conversation-two",
      customer_name: "Second Synthetic",
      queue: "advice",
      priority_reasons: ["Customer asked to talk to the team"],
      design: null,
      last_customer_preview: "Please explain the process.",
    };
    const state = {
      requests: [],
      mutations: [],
      failOverview: false,
      failClaim: false,
      failSend: false,
      sends: [],
      first,
      second,
    };
    function cohort(url) {
      return (empty ? [] : [first, second]).filter((l) => {
        const owner = url.searchParams.get("owner");
        const search = url.searchParams.get("search");
        return (
          (!owner ||
            owner === "all" ||
            (owner === "mine"
              ? l.assigned_agent_id === agent.id
              : !l.assigned_agent_id)) &&
          (!search ||
            `${l.customer_name} ${l.phone}`
              .toLowerCase()
              .includes(search.toLowerCase()))
        );
      });
    }
    function queueMatches(l, q) {
      return (
        !q ||
        q === "all" ||
        (q === "priority"
          ? ["needs_reply", "recovery"].includes(l.response_state)
          : q === "waiting"
            ? l.response_state === "waiting_customer"
            : q === "recovery"
              ? l.response_state === "recovery"
              : l.queue === q)
      );
    }
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.includes("/admin/")) {
        const path = url.pathname.split("/admin").pop();
        state.requests.push(url);
        let data = {},
          status = 200;
        if (path === "/auth/refresh") data = { agent };
        else if (path === "/brands") data = { brands: [brand] };
        else if (path === "/auth/agents") data = { agents: [agent] };
        else if (path === "/qualification/overview") {
          status = state.failOverview ? 503 : 200;
          const rows = cohort(url),
            counts = Object.fromEntries(
              [
                "priority",
                "ready",
                "advice",
                "support",
                "waiting",
                "recovery",
                "exploring",
                "resolved",
                "stopped",
              ].map((q) => [q, rows.filter((l) => queueMatches(l, q)).length]),
            );
          data = {
            generated_at: time,
            tracking_since: time,
            rollout: { enabled: true, version: "test-v1", cohort: "all" },
            totals: {
              people: rows.length,
              conversations: rows.length,
              awaiting_team: counts.priority,
              ready: counts.ready,
              button_selections: empty ? 0 : 10,
              link_open_people: empty ? 0 : 2,
              handoffs: empty ? 0 : 2,
              verified_advance_people: 0,
              accepted_messages: empty ? 0 : 8,
              delivered_messages: empty ? 0 : 7,
              read_messages: empty ? 0 : 4,
              failed_messages: 3,
              provider_rejected_messages: 2,
              local_validation_failures: 1,
              ambiguous_messages: 1,
              receipt_failed_messages: 0,
              pending_messages: 0,
              cancelled_messages: 1,
            },
            queues: counts,
            versions: ["test-v1"],
            cohorts: ["ads"],
            steps: empty
              ? []
              : [
                  {
                    key: "explore",
                    label: "Explore CarbonCraft",
                    sent: 2,
                    selected: 5,
                    people: 2,
                  },
                ],
            actions: empty
              ? []
              : [
                  {
                    key: "price",
                    label: "Prices & services",
                    selections: 2,
                    people: 1,
                  },
                ],
            links: empty
              ? []
              : [
                  {
                    key: "catalogue",
                    label: "Design catalogue",
                    opens: 2,
                    people: 1,
                    accepted_recipients: 2,
                  },
                ],
          };
        } else if (path === "/qualification/leads") {
          const rows = cohort(url).filter((l) =>
            queueMatches(l, url.searchParams.get("queue")),
          );
          data = { items: rows, total: rows.length, limit: 30, offset: 0 };
        } else if (
          /^\/qualification\/leads\/conversation-(test|two)$/.test(path)
        ) {
          const lead = path.endsWith("two") ? second : first;
          data = {
            lead,
            events: [
              {
                id: "event-test",
                event_type: "selected",
                label: "Selected full service",
                occurred_at: time,
              },
            ],
          };
        } else if (
          /^\/qualification\/leads\/conversation-(test|two)\/(claim|release|resolve)$/.test(
            path,
          )
        ) {
          const lead = path.includes("conversation-two") ? second : first,
            action = path.split("/").pop();
          state.mutations.push(action);
          if (action === "claim" && state.failClaim) {
            status = 409;
            data = { detail: "Another agent owns this conversation" };
          } else if (action === "claim") {
            lead.assigned_agent_id = agent.id;
            lead.assigned_agent_name = agent.name;
          } else if (action === "release") {
            lead.assigned_agent_id = null;
            lead.assigned_agent_name = null;
          } else if (action === "resolve") {
            lead.status = "resolved";
            lead.queue = "resolved";
            lead.response_state = "resolved";
          }
        } else if (path === "/conversations/counts")
          data = { all: 2, unassigned: 2, ad_slugs: [] };
        else if (path === "/conversations")
          data = { items: [], total: 0, page: 1, total_pages: 1 };
        else if (/^\/conversations\/conversation-(test|two)$/.test(path)) {
          const lead = path.endsWith("two") ? second : first;
          data = {
            id: lead.conversation_id,
            customer: {
              id: "customer-test",
              name: lead.customer_name,
              phone: lead.phone,
              lead_status: "new_lead",
              lead_score: 0,
            },
            brand,
            channel: "whatsapp",
            status: "active",
            tags: [],
            created_at: time,
            last_customer_message_at: time,
            assigned_to_id: lead.assigned_agent_id,
          };
        } else if (
          path.endsWith("/messages") &&
          route.request().method() === "POST"
        ) {
          const lead = path.includes("conversation-two") ? second : first;
          const payload = route.request().postDataJSON();
          state.sends.push(payload.content);
          if (state.failSend) {
            status = 500;
            data = { detail: "Synthetic provider failure" };
          } else {
            lead.response_state = "waiting_customer";
            lead.last_human_reply_at = new Date().toISOString();
            lead.waiting_since = null;
            data = {
              id: "accepted-human-reply",
              conversation_id: lead.conversation_id,
              sender_type: "agent",
              content: payload.content,
              created_at: lead.last_human_reply_at,
              whatsapp_message_id: "synthetic-provider-id",
            };
          }
        } else if (path.endsWith("/messages")) {
          const lead = path.includes("conversation-two") ? second : first;
          data = {
            items: [
              {
                id: "synthetic-inbound",
                conversation_id: lead.conversation_id,
                sender_type: "customer",
                message_type: "text",
                content: lead.last_customer_preview,
                created_at: time,
              },
            ],
            total: 1,
            page: 1,
            total_pages: 1,
          };
        } else if (path.endsWith("/tags")) data = { tags: [] };
        else if (path.includes("quick-replies"))
          data = { categories: [], replies: [] };
        return route.fulfill({ status, json: data });
      }
      if (url.origin === base) return route.continue();
      return route.abort();
    });
    await page.goto(`${base}/lead-desk`);
    await page
      .getByRole("heading", { name: "Lead desk", exact: true })
      .waitFor();
    return { page, errors, state };
  }
  const desktop = await fixture(),
    p = desktop.page;
  await p.getByRole("button", { name: /Priority queue Needs a reply/ }).click();
  await until(
    () =>
      desktop.state.requests.some(
        (u) =>
          u.pathname.endsWith("/qualification/leads") &&
          u.searchParams.get("queue") === "priority",
      ),
    "clickable priority filter",
  );
  await p.getByRole("button", { name: /Synthetic Lead/ }).click();
  await until(
    () =>
      desktop.state.requests.some((u) =>
        u.pathname.endsWith("/conversations/conversation-test/messages"),
      ),
    "direct conversation without extra tab",
  );
  const draft = p.locator("textarea").first();
  assert.deepEqual(
    desktop.state.mutations,
    [],
    "opening chat must not claim it",
  );
  assert.equal(
    await draft.isDisabled(),
    false,
    "unassigned lead allows composing before first-reply assignment",
  );
  await p.getByRole("button", { name: "Claim lead", exact: true }).click();
  await p
    .getByRole("button", { name: "Assigned to you", exact: true })
    .waitFor();
  await draft.fill("Draft stays with customer A");
  await p.getByRole("button", { name: "Refresh Lead desk" }).click();
  await delay(300);
  assert.equal(await draft.inputValue(), "Draft stays with customer A");
  await p.getByRole("button", { name: /Second Synthetic/ }).click();
  await p
    .getByRole("region", { name: "Selected lead" })
    .getByRole("heading", { name: "Second Synthetic", exact: true })
    .waitFor();
  await p.locator("textarea").first().waitFor();
  assert.equal(await p.locator("textarea").first().inputValue(), "");
  await p.getByRole("button", { name: /Synthetic Lead/ }).click();
  await until(
    async () =>
      (await p.locator("textarea").first().inputValue()) ===
      "Draft stays with customer A",
    "draft restoration",
  );
  await p
    .getByRole("button", { name: "Choices & activity", exact: true })
    .click();
  await p
    .getByRole("complementary", { name: "Customer choices and activity" })
    .waitFor();
  await p.getByText("Product family", { exact: true }).waitFor();
  await p.getByRole("button", { name: "Close customer context" }).click();
  assert.equal(
    await p.locator("textarea").first().inputValue(),
    "Draft stays with customer A",
  );
  assert.deepEqual(
    desktop.state.mutations,
    ["claim"],
    "refresh, switching and context must not add mutations",
  );
  assert.deepEqual(desktop.state.mutations, ["claim"]);
  await p.getByRole("button", { name: "Release", exact: true }).click();
  await p.getByRole("button", { name: "Claim lead", exact: true }).waitFor();
  assert.deepEqual(desktop.state.mutations, ["claim", "release"]);
  assert.equal(
    await p.locator("textarea").first().isDisabled(),
    false,
    "release keeps composer available",
  );
  await p.screenshot({
    path: "/tmp/lead-desk-workspace-desktop.png",
    fullPage: true,
  });
  desktop.state.failClaim = true;
  await p.getByRole("button", { name: "Claim lead", exact: true }).click();
  await p.getByText(/Could not update this lead/).waitFor();
  desktop.state.failClaim = false;
  await p.selectOption("#lead-owner", "unassigned");
  await p
    .getByRole("textbox", { name: "Search leads by name or phone" })
    .fill("Second");
  await until(
    () =>
      desktop.state.requests.some(
        (u) =>
          u.pathname.endsWith("/qualification/overview") &&
          u.searchParams.get("owner") === "unassigned" &&
          u.searchParams.get("search") === "Second",
      ),
    "overview uses owner and search",
  );
  await until(
    () =>
      desktop.state.requests.some(
        (u) =>
          u.pathname.endsWith("/qualification/leads") &&
          u.searchParams.get("owner") === "unassigned" &&
          u.searchParams.get("search") === "Second",
      ),
    "list uses owner and search",
  );
  assert.equal(new URL(p.url()).searchParams.get("lead"), "conversation-test");
  await p
    .getByRole("textbox", { name: "Search leads by name or phone" })
    .fill("");
  await p.selectOption("#lead-owner", "all");
  await p.getByRole("button", { name: "Claim lead", exact: true }).click();
  await p
    .getByRole("button", { name: "Assigned to you", exact: true })
    .waitFor();
  await p
    .getByRole("region", { name: "Lead work queue" })
    .getByRole("button", { name: /Synthetic Lead/ })
    .waitFor();
  desktop.state.failSend = true;
  await p.locator("textarea").first().press("Enter");
  await until(
    () => desktop.state.sends.length === 1,
    "failed send attempt reached API",
  );
  await delay(150);
  assert.equal(
    await p.locator("textarea").first().inputValue(),
    "Draft stays with customer A",
    "failed send retains draft",
  );
  assert.equal(
    desktop.state.first.response_state,
    "needs_reply",
    "failed send cannot clear reply obligation",
  );
  desktop.state.failSend = false;
  const sentAt = Date.now();
  await p.locator("textarea").first().press("Enter");
  await until(
    async () =>
      (await p
        .getByRole("region", { name: "Lead work queue" })
        .getByRole("button", { name: /Synthetic Lead/ })
        .count()) === 0,
    "answered removed from priority",
  );
  assert.ok(
    Date.now() - sentAt < 5000,
    "accepted send invalidates priority immediately, without waiting for polling",
  );
  assert.equal(desktop.state.sends.length, 2);
  assert.equal(
    await p.locator("textarea").first().inputValue(),
    "",
    "accepted send clears only that customer's draft",
  );
  await p.locator("textarea").first().fill("Draft stays with customer A");
  await p.getByRole("button", { name: /Waiting on customer The team/ }).click();
  await p.getByRole("button", { name: /Synthetic Lead/ }).waitFor();
  await p.getByRole("button", { name: /Synthetic Lead/ }).click();
  await p.getByRole("tab", { name: "Flow analytics", exact: true }).click();
  await p.getByRole("heading", { name: "Choices customers make" }).waitFor();
  await p.getByText("50% of recipients", { exact: true }).waitFor();
  await p.getByText("Rejected by provider", { exact: true }).waitFor();
  await p.getByText("Delivery unresolved", { exact: true }).waitFor();
  await p.getByRole("button", { name: /Cohort filters/ }).click();
  await p.selectOption("#lead-days", "30");
  await p.selectOption("#lead-cohort", "other");
  await p.selectOption("#lead-version", "test-v1");
  await until(
    () =>
      desktop.state.requests.some(
        (u) =>
          u.pathname.endsWith("/qualification/overview") &&
          u.searchParams.get("days") === "30" &&
          u.searchParams.get("cohort") === "other" &&
          u.searchParams.get("version") === "test-v1",
      ),
    "cohort filters",
  );
  await p.screenshot({
    path: "/tmp/lead-desk-analytics-desktop.png",
    fullPage: true,
  });
  await p.getByRole("tab", { name: "Work queue", exact: true }).click();
  assert.equal(
    await p.locator("textarea").first().inputValue(),
    "Draft stays with customer A",
    "analytics navigation preserves draft",
  );
  await p.reload();
  await p.getByRole("region", { name: "Selected lead" }).waitFor();
  assert.equal(new URL(p.url()).searchParams.get("queue"), "waiting");
  assert.equal(new URL(p.url()).searchParams.get("owner"), "all");
  desktop.state.first.assigned_agent_id = "other-agent";
  desktop.state.first.assigned_agent_name = "Another teammate";
  await p.getByRole("button", { name: "Refresh Lead desk" }).click();
  await p.getByText("Another teammate", { exact: true }).first().waitFor();
  assert.equal(
    await p.locator("textarea").first().isDisabled(),
    false,
    "teammates can compose without transferring ownership",
  );
  await p.locator("textarea").first().fill("Urgent update from a teammate");
  await p.locator("textarea").first().press("Enter");
  await until(async () => (await p.locator("textarea").first().inputValue()) === "", "teammate reply accepted");
  assert.equal(desktop.state.first.assigned_agent_id, "other-agent", "reply preserves owner");
  assert.deepEqual(desktop.errors, []);
  const mobile = await fixture({ mobile: true });
  await mobile.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await mobile.page.locator("textarea").first().waitFor();
  assert.equal(
    await mobile.page
      .getByRole("region", { name: "Lead work queue" })
      .isVisible(),
    false,
  );
  assert.equal(
    await mobile.page.locator("textarea").first().isDisabled(),
    false,
  );
  await mobile.page
    .getByRole("button", { name: "Claim lead", exact: true })
    .click();
  await mobile.page
    .getByRole("button", { name: "Assigned to you", exact: true })
    .waitFor();
  await mobile.page.locator("textarea").first().fill("Mobile draft");
  assert.ok(
    await mobile.page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    "no mobile horizontal overflow",
  );
  const box = await mobile.page
    .getByRole("region", { name: "Selected lead" })
    .boundingBox();
  assert.equal(Math.round(box.height), 844, "mobile chat fills viewport");
  await mobile.page.screenshot({
    path: "/tmp/lead-desk-workspace-mobile.png",
    fullPage: true,
  });
  await mobile.page
    .getByRole("button", { name: "Back to queue", exact: true })
    .click();
  await mobile.page.getByRole("button", { name: /Synthetic Lead/ }).waitFor();
  await mobile.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await until(
    async () =>
      (await mobile.page.locator("textarea").first().inputValue()) ===
      "Mobile draft",
    "mobile back restores draft",
  );
  assert.deepEqual(mobile.errors, []);
  const viewer = await fixture({ role: "viewer" });
  await viewer.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await viewer.page.getByText(/Your viewer role can inspect/).waitFor();
  assert.equal(
    await viewer.page
      .getByRole("button", { name: "Claim lead", exact: true })
      .count(),
    0,
  );
  assert.equal(await viewer.page.locator("textarea").count(), 0);
  assert.deepEqual(viewer.state.mutations, []);
  const empty = await fixture({ empty: true });
  await empty.page
    .getByRole("heading", { name: "No conversations need a reply" })
    .waitFor();
  empty.state.failOverview = true;
  await empty.page.getByRole("button", { name: /Cohort filters/ }).click();
  await empty.page.selectOption("#lead-days", "90");
  await empty.page
    .getByText(
      "Flow totals could not be loaded. These are unavailable, not zero.",
    )
    .waitFor();
  assert.equal(await empty.page.getByText("N/A", { exact: true }).count(), 4);
  assert.deepEqual(empty.errors, []);
  console.log(
    "PASS: clickable priority, direct chat, owner/search count filters, claim/release/conflict and shared replies, accepted/failed send queue movement, stable open chat, customer-specific draft restoration, context, URL persistence, analytics denominators/errors, mobile full-height/back, viewer role, empty/error states. Synthetic APIs only.",
  );
} finally {
  if (browser) await browser.close();
  server.kill("SIGTERM");
}
