/** Lead desk integration checks against synthetic local-only API responses. */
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
  throw new Error(`Timed out: ${label}`);
}
let browser;
try {
  await until(async () => {
    try {
      return (await fetch(base)).ok;
    } catch {
      return false;
    }
  }, "local preview");
  browser = await chromium.launch({ headless: true, args: ["--no-sandbox"] });
  async function fixture({
    mobile = false,
    role = "agent",
    empty = false,
  } = {}) {
    const page = await browser.newPage({
      viewport: mobile
        ? { width: 390, height: 844 }
        : { width: 1440, height: 1050 },
    });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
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
    const lead = {
      conversation_id: "conversation-test",
      customer_name: "Synthetic Lead",
      phone: "Test phone",
      queue: "ready",
      priority_score: 80,
      priority_reasons: ["Asked to place an order", "Selected full service"],
      status: "handoff",
      assigned_agent_id: null,
      assigned_agent_name: null,
      stage: "handoff",
      language: "en",
      service: "full_service",
      design: "Ace",
      last_activity_at: new Date().toISOString(),
      button_selections: 5,
      link_opens: 2,
      flow_version: "test-v1",
      cohort: "ads",
    };
    const state = { requests: [], mutations: [], failOverview: false, lead };
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.includes("/admin/")) {
        const path = url.pathname.split("/admin").pop();
        state.requests.push(url);
        let data = {};
        let status = 200;
        if (path === "/auth/refresh") data = { agent };
        else if (path === "/brands") data = { brands: [brand] };
        else if (path === "/auth/agents") data = { agents: [agent] };
        else if (path === "/qualification/overview") {
          status = state.failOverview ? 503 : 200;
          data = {
            generated_at: new Date().toISOString(),
            tracking_since: new Date().toISOString(),
            rollout: { enabled: true, version: "test-v1", cohort: "all" },
            totals: {
              people: empty ? 0 : 1,
              awaiting_team: empty ? 0 : 1,
              ready: empty ? 0 : 1,
              button_selections: empty ? 0 : 5,
              link_open_people: empty ? 0 : 1,
              handoffs: empty ? 0 : 1,
              verified_advance_people: 0,
              accepted_messages: empty ? 0 : 8,
              delivered_messages: empty ? 0 : 7,
              read_messages: empty ? 0 : 4,
              failed_messages: 0,
            },
            queues: { ready: empty ? 0 : 1 },
            versions: ["test-v1"],
            cohorts: ["ads"],
            steps: empty
              ? []
              : [
                  {
                    key: "explore",
                    label: "Explore CarbonCraft",
                    sent: 1,
                    selected: 5,
                    people: 1,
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
                  },
                ],
          };
        } else if (path === "/qualification/leads")
          data = {
            items: empty ? [] : [lead],
            total: empty ? 0 : 1,
            limit: 30,
            offset: 0,
          };
        else if (path === "/qualification/leads/conversation-test")
          data = {
            lead,
            events: [
              {
                id: "event-test",
                event_type: "selected",
                label: "Selected full service",
                occurred_at: new Date().toISOString(),
              },
            ],
          };
        else if (
          /\/qualification\/leads\/conversation-test\/(claim|release|resolve)$/.test(
            path,
          )
        ) {
          const action = path.split("/").pop();
          state.mutations.push(action);
          if (action === "claim") {
            lead.assigned_agent_id = agent.id;
            lead.assigned_agent_name = agent.name;
          }
          if (action === "release") {
            lead.assigned_agent_id = null;
            lead.assigned_agent_name = null;
          }
          if (action === "resolve") {
            lead.status = "resolved";
            lead.queue = "resolved";
          }
        } else if (path === "/conversations/counts")
          data = { all: 1, unassigned: 1, ad_slugs: [] };
        else if (path === "/conversations")
          data = { items: [], total: 0, page: 1, total_pages: 1 };
        else if (path === "/conversations/conversation-test")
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
            created_at: new Date().toISOString(),
            last_customer_message_at: new Date().toISOString(),
          };
        else if (path.endsWith("/messages"))
          data = { items: [], total: 0, page: 1, total_pages: 1 };
        else if (path.endsWith("/tags")) data = { tags: [] };
        else if (path.includes("quick-replies"))
          data = { categories: [], replies: [] };
        return route.fulfill({ status, json: data });
      }
      if (url.origin === base) return route.continue();
      return route.abort();
    });
    await page.goto(`${base}/lead-desk`);
    await page.getByRole("heading", { name: "Lead desk" }).waitFor();
    return { page, errors, state };
  }
  const desktop = await fixture();
  await desktop.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await desktop.page.getByRole("heading", { name: "Synthetic Lead" }).waitFor();
  await desktop.page
    .getByRole("button", { name: "Claim lead", exact: true })
    .click();
  await desktop.page.getByRole("button", { name: "Assigned to you" }).waitFor();
  assert.deepEqual(desktop.state.mutations, ["claim"]);
  await desktop.page
    .getByRole("button", { name: "Release", exact: true })
    .click();
  await desktop.page
    .getByRole("button", { name: "Claim lead", exact: true })
    .waitFor();
  assert.deepEqual(desktop.state.mutations, ["claim", "release"]);
  await desktop.page
    .getByRole("tab", { name: "Conversation", exact: true })
    .click();
  await until(
    () =>
      desktop.state.requests.some((url) =>
        url.pathname.endsWith("/conversations/conversation-test/messages"),
      ),
    "embedded conversation messages",
  );
  assert.equal(new URL(desktop.page.url()).pathname, "/lead-desk");
  await desktop.page
    .getByRole("tab", { name: "Flow analytics", exact: true })
    .click();
  await desktop.page
    .getByRole("heading", { name: "Choices customers make" })
    .waitFor();
  await desktop.page.getByText("Prices & services", { exact: true }).waitFor();
  await desktop.page.getByText("estimated opens", { exact: true }).waitFor();
  await desktop.page.getByRole("heading", { name: "Captured advances" }).waitFor();
  await desktop.page.getByRole("heading", { name: "Message delivery" }).waitFor();
  await desktop.page.selectOption("#lead-days", "30");
  await desktop.page.selectOption("#lead-cohort", "other");
  await desktop.page.selectOption("#lead-version", "test-v1");
  await until(
    () =>
      desktop.state.requests.some(
        (url) =>
          url.pathname.endsWith("/qualification/overview") &&
          url.searchParams.get("days") === "30" &&
          url.searchParams.get("cohort") === "other" &&
          url.searchParams.get("version") === "test-v1",
      ),
    "cohort filters",
  );
  assert.deepEqual(desktop.errors, []);
  await desktop.page.screenshot({
    path: "/tmp/lead-desk-analytics-desktop.png",
    fullPage: true,
  });

  const mobile = await fixture({ mobile: true });
  await mobile.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await mobile.page.getByRole("heading", { name: "Synthetic Lead" }).waitFor();
  assert.equal(
    await mobile.page
      .getByRole("region", { name: "Lead work queue" })
      .isVisible(),
    false,
  );
  assert.ok(
    await mobile.page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
    "mobile layout should not overflow",
  );
  await mobile.page.screenshot({
    path: "/tmp/lead-desk-mobile.png",
    fullPage: true,
  });
  await mobile.page
    .getByRole("button", { name: "Back to queue", exact: true })
    .click();
  await mobile.page.getByRole("button", { name: /Synthetic Lead/ }).waitFor();
  assert.deepEqual(mobile.errors, []);

  const viewer = await fixture({ role: "viewer" });
  await viewer.page.getByRole("button", { name: /Synthetic Lead/ }).click();
  await viewer.page.getByRole("heading", { name: "Synthetic Lead" }).waitFor();
  assert.equal(
    await viewer.page
      .getByRole("button", { name: "Claim lead", exact: true })
      .count(),
    0,
  );
  await viewer.page
    .getByRole("tab", { name: "Conversation", exact: true })
    .click();
  await viewer.page.getByText(/Your viewer role can inspect/).waitFor();
  assert.deepEqual(viewer.state.mutations, []);

  const empty = await fixture({ empty: true });
  await empty.page
    .getByRole("heading", { name: "Your new leads will appear here" })
    .waitFor();
  empty.state.failOverview = true;
  await empty.page.selectOption("#lead-days", "90");
  await empty.page
    .getByText(
      "Flow totals could not be loaded. These are unavailable, not zero.",
    )
    .waitFor();
  assert.equal(await empty.page.getByText("N/A", { exact: true }).count(), 4);
  assert.deepEqual(empty.errors, []);
  console.log(
    "PASS: Lead desk claim/release, embedded chat, analytics semantics, cohort filters, mobile detail/back, viewer read-only, empty/error states. No live requests.",
  );
} finally {
  if (browser) await browser.close();
  server.kill("SIGTERM");
}
