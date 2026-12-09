import assert from "node:assert/strict";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  const writes = [],
    errors = [];
  page.on("request", (r) => {
    if (r.method() === "POST") writes.push(JSON.parse(r.postData()));
  });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(process.env.REVIEW_WEB_URL);
  await page.waitForFunction(
    () =>
      document.querySelector("#run-name").textContent === "browser-01" &&
      !document.body.classList.contains("busy"),
  );
  await page.locator("[data-kind=relationship]").click();
  await page.waitForFunction(
    () =>
      !document.querySelector("#relationship-overview").hidden &&
      !document.body.classList.contains("busy"),
  );
  assert.equal(
    await page.locator("#relationship-overview input:checked").count(),
    0,
  );
  assert.equal(writes.length, 0);
  assert.equal(await page.locator("#relation-batch-review").isDisabled(), true);
  assert.notEqual(
    await page
      .locator("#relation-batch-review")
      .evaluate((n) => getComputedStyle(n).cursor),
    "wait",
    "No selection is not an in-progress request",
  );
  assert.match(
    await page.locator(".relation-matrix").textContent(),
    /2 revisions/,
  );
  const checks = page.locator(".relation-review-row input[type=checkbox]");
  assert.equal(await checks.count(), 2);
  await checks.nth(0).check();
  await checks.nth(1).check();
  await page.locator("#relation-batch-review").click();
  const dialog = page.locator(".relation-confirm");
  assert.equal(await dialog.locator(".relation-confirm-list > p").count(), 2);
  await dialog
    .getByRole("button", { name: "Accept selected revisions", exact: true })
    .click();
  assert.equal(writes.length, 0, "No implicit human confirmation");
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  assert.equal(writes.length, 0);
  await page.locator("#relation-batch-review").click();
  await dialog
    .getByLabel("Shared human review reason (required)")
    .fill("Both synthetic scopes inspected.");
  await dialog.locator("input[type=checkbox]").check();
  await dialog
    .getByRole("button", { name: "Accept selected revisions", exact: true })
    .click();
  await dialog.waitFor({ state: "detached" });
  assert.equal(writes.length, 1, "One atomic batch, not N round trips");
  assert.equal(writes[0].action.subjects.length, 2);
  assert.equal(writes[0].human_confirmed, true);
  assert.equal(await page.locator("#relation-batch-review").isDisabled(), true);
  assert.match(
    await page.locator(".relation-matrix").textContent(),
    /accepted/,
  );
  assert.match(
    await page.locator(".relation-matrix").textContent(),
    /Unresolved/,
  );
  assert.match(
    await page.locator(".relation-matrix").textContent(),
    /Does not apply/,
  );
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
