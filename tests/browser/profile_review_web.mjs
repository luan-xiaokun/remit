// Opt-in read-only timing probe. URL/token stay in the environment, never the report.
import assert from "node:assert/strict";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
const browser = await chromium.launch({ headless: true });
const results = [];
try {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 1100 },
  });
  const errors = [];
  const requests = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) =>
    requests.push({ method: r.method(), path: new URL(r.url()).pathname }),
  );
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  const metrics = async () =>
    Object.fromEntries(
      (await cdp.send("Performance.getMetrics")).metrics.map((m) => [
        m.name,
        m.value,
      ]),
    );
  const ready = () =>
    page.waitForFunction(
      () =>
        document.querySelector("#run-name").textContent !== "Loading review…" &&
        !document.body.classList.contains("busy"),
      null,
      { timeout: 120000 },
    );
  async function measure(name, action) {
    const before = await metrics();
    await page.evaluate(() => performance.clearResourceTimings());
    const start = performance.now();
    await action();
    await ready();
    const after = await metrics();
    const resources = await page.evaluate(() =>
      performance
        .getEntriesByType("resource")
        .filter((r) => r.name.includes("/api/"))
        .map((r) => ({
          path: new URL(r.name).pathname,
          duration_ms: Math.round(r.duration),
          wait_ms: Math.round(r.responseStart - r.requestStart),
          bytes: r.decodedBodySize,
        })),
    );
    const result = {
      action: name,
      elapsed_ms: Math.round(performance.now() - start),
      browser_task_ms: Math.round(
        1000 * (after.TaskDuration - before.TaskDuration),
      ),
      requests: resources,
      dom_nodes: after.Nodes,
    };
    results.push(result);
    console.log(JSON.stringify(result));
  }
  await page.goto(process.env.REVIEW_WEB_URL);
  await ready();
  for (const [name, kind] of [
    ["authorization-first", "authorization"],
    ["interaction-revisit", "interaction"],
    ["relationship-first", "relationship"],
    ["authorization-revisit", "authorization"],
    ["relationship-revisit", "relationship"],
  ])
    await measure(name, () => page.locator(`[data-kind="${kind}"]`).click());
  await measure("relationship-select", () =>
    page.locator("#objects .object-row button").nth(1).click(),
  );
  await measure("map-open", () => page.locator("#show-map").click());
  await measure("map-select-edge", () =>
    page
      .locator(".map-edge")
      .first()
      .focus()
      .then(() => page.keyboard.press("Enter")),
  );
  assert.equal(errors.length, 0, "Unexpected browser errors");
  assert.equal(
    requests.filter((r) => r.method === "POST").length,
    0,
    "Timing must not submit review decisions",
  );
  assert(
    results
      .filter((r) => r.action.endsWith("revisit"))
      .every((r) => r.elapsed_ms < 1500),
    "Warm tab switch exceeds 1.5 seconds",
  );
} finally {
  await browser.close();
}
