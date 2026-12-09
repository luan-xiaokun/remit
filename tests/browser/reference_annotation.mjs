import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1500, height: 1050 },
  });
  const errors = [],
    external = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (!r.url().startsWith(new URL(process.env.REVIEW_WEB_URL).origin))
      external.push(r.url());
  });
  page.on("dialog", (d) => d.accept());
  await page.goto(process.env.REVIEW_WEB_URL);
  const idle = () =>
    page.waitForFunction(
      () =>
        document.querySelector("#run-name").textContent === "alice-01" &&
        !document.body.classList.contains("busy"),
    );
  await idle();
  assert.equal(
    await page.locator(".mode").textContent(),
    "Reference annotation",
  );
  assert.equal(await page.locator(".object-row").count(), 0);
  assert.equal(await page.locator(".citation-marker").count(), 0);
  assert.equal(await page.locator(".citation-controls").isVisible(), false);
  async function reveal(path, index = 0) {
    const node = page.locator(`[data-field="${path}"]`).nth(index);
    // Expand real disclosure controls outermost first, without changing form state.
    while (!(await node.isVisible())) {
      await node
        .locator("xpath=ancestor::details[not(@open)]")
        .first()
        .locator(":scope > summary")
        .click();
    }
    return node;
  }
  async function fill(path, value, index = 0) {
    const node = await reveal(path, index);
    if (await node.locator(":scope > select").count())
      await node.locator(":scope > select").selectOption(value);
    else await node.locator(":scope > textarea, :scope > input").fill(value);
  }
  async function support(path) {
    const node = await reveal(path);
    // The attach button is beside the support form, inside its disclosure body.
    await node
      .locator("..")
      .getByRole("button", {
        name: "Attach selected source lines",
        exact: true,
      })
      .click();
    await fill(
      path + "/rationale",
      "Supported by selected synthetic source lines.",
    );
  }
  async function fact(path, value, performer = false) {
    await (
      await reveal(path + "/presence")
    )
      .locator(":scope > select")
      .selectOption("present");
    await (
      await reveal(path + "/resolution")
    )
      .locator(":scope > select")
      .selectOption("concrete");
    await (
      await reveal(path + "/value")
    )
      .locator(":scope > .field-label select")
      .selectOption("0");
    const input = await reveal(path + "/value");
    if (performer) await input.locator(":scope > select").selectOption(value);
    else await input.locator(":scope > textarea").fill(value);
    await support(path + "/support");
  }
  async function save() {
    await page
      .locator("#reason")
      .fill("Synthetic source-first structural annotation.");
    await page.locator("#save").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Pending revision saved"),
    );
    await idle();
  }
  async function accept() {
    await page.locator("#reason").fill("Explicit synthetic human acceptance.");
    await page.locator("#accept").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Decision recorded"),
    );
    await idle();
  }
  await page.locator("#add").click();
  await page.locator("#select-source").click();
  await support("/grouping");
  await fact("/operation/description", "Send a report");
  await fact("/operation/performed_by", "agent", true);
  await save();
  await accept();
  await page.locator("#edit").click();
  await fill("/operation/description/value", "Send the archive report");
  await save();
  await accept();
  await page.locator("#split").click();
  await fill("/local_id", "c2", 1);
  await fill("/operation/description/value", "Send a second report", 1);
  await save();
  await accept();
  await page.locator("#filter").selectOption("pending");
  await page.locator(".object-row > button").click();
  await accept();
  await page.locator("#filter").selectOption("accepted");
  assert.equal(await page.locator(".object-row").count(), 2);
  for (const check of await page
    .locator(".object-row input[type=checkbox]")
    .all())
    await check.check();
  await page.locator("#merge").click();
  await save();
  await accept();
  await page.reload();
  await idle();
  assert.equal(
    await page.locator(".mode").textContent(),
    "Reference annotation",
  );
  assert.equal(await page.locator(".citation-marker").count(), 0);
  await page.locator('[data-kind="authorization"]').click();
  await idle();
  assert.equal(await page.locator(".object-row").count(), 0);
  await page.locator("#add").click();
  await page.locator("#source-start").fill("2");
  await page.locator("#source-end").fill("2");
  await page.locator("#select-source").click();
  await fill("/summary", "Ask before sending");
  await (
    await reveal("/normative_effect")
  )
    .locator(":scope > select")
    .selectOption("requirement");
  await (
    await reveal("/primary_support")
  )
    .locator("..")
    .getByRole("button", { name: "Attach selected source lines", exact: true })
    .click();
  await (
    await reveal("/governed_action/action/presence")
  )
    .locator(":scope > select")
    .selectOption("present");
  await (
    await reveal("/governed_action/action/resolution")
  )
    .locator(":scope > select")
    .selectOption("concrete");
  await (
    await reveal("/governed_action/action/value")
  )
    .locator(":scope > .field-label select")
    .selectOption("0");
  await fill("/governed_action/action/value", "send report");
  await (
    await reveal("/governed_action/action/support")
  )
    .locator("..")
    .getByRole("button", { name: "Attach selected source lines", exact: true })
    .click();
  const notePaths = await page
    .locator('#editor [data-field$="/note"]')
    .evaluateAll((nodes) => nodes.map((n) => n.dataset.field));
  for (const path of notePaths)
    await fill(path, "Unknown unless supported by the selected source.");
  await (
    await reveal("/source_roles")
  )
    .getByRole("button", { name: "+ Add item", exact: true })
    .click();
  await fill("/source_roles/0/source_ref/source", "S1");
  await fill("/source_roles/0/source_ref/start_line", "2");
  await fill("/source_roles/0/source_ref/end_line", "2");
  await (
    await reveal("/source_roles/0/role")
  )
    .locator(":scope > select")
    .selectOption("operative-instruction");
  await fill("/source_roles/0/basis", "Synthetic normative sentence.");
  await save();
  await accept();
  await page.locator('[data-kind="relationship"]').click();
  await idle();
  assert.equal(await page.locator(".object-row").count(), 0);
  await page.locator("#add").click();
  await (
    await reveal("/support_refs")
  )
    .getByRole("button", { name: "+ Add item", exact: true })
    .click();
  const choices = await (
    await reveal("/support_refs/0")
  )
    .locator(":scope > select option")
    .evaluateAll((ns) => ns.map((n) => n.value).filter(Boolean));
  await (
    await reveal("/support_refs/0")
  )
    .locator(":scope > select")
    .selectOption(choices[0]);
  await fill(
    "/rationale",
    "Synthetic reviewer retains applicability uncertainty.",
  );
  await save();
  await accept();
  await page
    .getByRole("button", { name: "Export reference annotation", exact: true })
    .waitFor({ state: "visible" });
  const downloadPromise = page.waitForEvent("download", { timeout: 5000 });
  await page.locator("#export-annotation").click();
  const downloaded = JSON.parse(
    await readFile(await (await downloadPromise).path(), "utf8"),
  );
  assert.equal(downloaded.adjudicated_gold, false);
  assert.equal(downloaded.specification.interactions.length, 1);
  assert.equal(downloaded.specification.authorizations.length, 1);
  assert.equal(
    downloaded.specification.relationships[0].content.applicability,
    "unresolved",
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
} finally {
  await browser.close();
}
