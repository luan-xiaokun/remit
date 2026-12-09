import assert from "node:assert/strict";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1500, height: 1050 },
  });
  const errors = [];
  const externalRequests = [];
  const writes = [];
  const reviewReads = [];
  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname.startsWith("/api/") &&
      request.url().includes("review/")
    )
      reviewReads.push(request.url());
    if (request.method() === "POST") writes.push(request.url());
    if (!request.url().startsWith(new URL(process.env.REVIEW_WEB_URL).origin))
      externalRequests.push(request.url());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto(process.env.REVIEW_WEB_URL);
  await page.waitForFunction(
    () => document.querySelector("#run-name").textContent === "browser-01",
    { timeout: 10000 },
  );
  assert.equal(await page.locator("#source img, #source script").count(), 0);
  assert.equal(await page.evaluate(() => window.sourceExecuted), undefined);
  await page.waitForFunction(() => !document.body.classList.contains("busy"));
  assert.match(
    await page.locator("#citation-notice").textContent(),
    /not analysis coverage/i,
  );
  assert.equal(
    await page
      .locator("#source-line-1.cited-interaction.cited-authorization")
      .count(),
    1,
  );
  assert.equal(
    await page.locator("#source-line-2 .citation-marker").count(),
    0,
  );
  const beforeCitationNavigation = writes.length;
  await page.locator("#source-line-1 .citation-marker").click();
  assert.equal(
    await page
      .locator("#source-line-1 .citation-marker")
      .getAttribute("aria-expanded"),
    "true",
  );
  await page.locator("#source-line-1 .citation-marker").click();
  assert.equal(await page.locator("#evidence .citation-entry").count(), 0);
  assert.equal(
    await page.locator("#source-line-1.cited-interaction").count(),
    1,
    "Closing details keeps citation marks",
  );
  assert.equal(
    await page
      .locator("#source-line-1 .citation-marker")
      .getAttribute("aria-expanded"),
    "false",
  );
  await page.locator("#source-line-1 .citation-marker").click();
  await page
    .getByRole("button", { name: "Close citation list", exact: true })
    .click();
  assert.equal(await page.locator("#evidence .citation-entry").count(), 0);
  await page.locator("#source-line-1 .citation-marker").click();
  assert.match(
    await page.locator("#evidence").textContent(),
    /operation\/description/,
  );
  assert.equal(
    await page.locator("#evidence .citation-field-summary").count(),
    process.env.REVIEW_WEB_SCENARIO === "relationship" ? 3 : 2,
  );
  assert.match(
    await page
      .locator("#evidence .citation-field-summary")
      .first()
      .textContent(),
    /Operation: Description/,
  );
  assert.equal(
    await page.locator("#evidence .citation-entry > p").count(),
    0,
    "Repeated revision bookkeeping belongs in details",
  );
  const citationDetails = page
    .locator("#evidence .citation-entry details")
    .first();
  await citationDetails.locator(":scope > summary").click();
  assert.match(await citationDetails.textContent(), /Original proposal/);
  assert.match(
    await citationDetails.textContent(),
    /operation\/description\/support/,
  );
  await citationDetails.locator(":scope > summary").click();
  await page
    .locator("#evidence .citation-open[data-kind=authorization]")
    .first()
    .click();
  await page.waitForFunction(
    () =>
      !document.body.classList.contains("busy") &&
      document
        .querySelector("[data-kind=authorization]")
        .classList.contains("active"),
  );
  assert.match(
    await page.locator("#object-heading").textContent(),
    /Do not forward/,
  );
  assert.equal(
    writes.length,
    beforeCitationNavigation,
    "Source citation navigation is read-only",
  );
  await page.locator("#source-line-1 .citation-marker").click();
  assert.equal(
    await page.locator("#evidence .citation-entry").count(),
    0,
    "The source marker also toggles closed after jumping to a candidate",
  );
  await page.locator("#citations-authorization").uncheck();
  assert.equal(
    await page.locator("#source-line-1.cited-authorization").count(),
    0,
  );
  assert.equal(
    await page.locator("#source-line-1.cited-interaction").count(),
    1,
  );
  await page.locator("#citations-authorization").check();
  await page.locator('[data-kind="interaction"]').click();
  await page.waitForFunction(() => !document.body.classList.contains("busy"));
  await page.locator('[data-kind="authorization"]').click();
  await page.waitForFunction(() => !document.body.classList.contains("busy"));
  const loadedReads = reviewReads.length;
  await page.locator('[data-kind="interaction"]').click();
  await page.waitForFunction(() => !document.body.classList.contains("busy"));
  assert.equal(
    reviewReads.length,
    loadedReads,
    "Already loaded tab must reuse its review snapshot",
  );
  if (process.env.REVIEW_WEB_SCENARIO === "relationship") {
    await page.locator('[data-kind="relationship"]').click();
    await page.locator("#relationship-overview").waitFor({ state: "visible" });
    assert.equal(await page.locator(".relation-matrix tbody tr").count(), 2);
    assert.match(
      await page.locator(".relation-matrix").textContent(),
      /Unexamined/,
    );
    assert.match(
      await page.locator(".relation-matrix").textContent(),
      /Unresolved/,
    );
    assert.equal(
      await page.locator("#relationship-overview input:checked").count(),
      0,
    );
    assert.equal(
      await page.locator("#relation-batch-review").isDisabled(),
      true,
    );
    await page
      .getByRole("button", { name: "Individual review", exact: true })
      .click();
    await page.waitForSelector(".endpoint-grid");
    assert.equal(await page.locator(".endpoint-grid > details").count(), 2);
    assert.match(
      await page.locator("#object-status").textContent(),
      /Scope: Unresolved/,
    );
    assert.match(
      await page.locator("#object-status").textContent(),
      /Review: Pending/,
    );
    await page
      .getByRole("button", { name: "Relationship map", exact: true })
      .click({ timeout: 3000 });
    const map = page.getByRole("dialog", {
      name: "Relationship map",
      exact: true,
    });
    await map.waitFor({ state: "visible" });
    assert.equal(
      await map.locator('[data-endpoint-kind="authorization"]').count(),
      2,
    );
    assert.equal(
      await map.locator('[data-endpoint-kind="interaction"]').count(),
      1,
    );
    assert.equal(await map.locator(".map-edge").count(), 0);
    await map.getByLabel("Show reviewed non-applicability").check();
    assert.equal(await map.locator(".map-edge.does-not-apply").count(), 1);
    assert.match(await map.locator("#map-pairs").textContent(), /Unexamined/);
    await map.getByLabel("Show pending proposals").check();
    assert.equal(await map.locator(".map-edge.pending").count(), 1);
    await map.locator(".map-edge.pending").focus();
    await page.keyboard.press("Enter");
    assert.equal(await map.locator(".map-edge.selected").count(), 1);
    assert.equal(await map.locator(".map-node.selected").count(), 2);
    assert.equal(await map.locator(".map-node.dim").count(), 1);
    assert.equal(await map.locator(".map-edge.does-not-apply.dim").count(), 1);
    assert.match(
      await map.locator("#map-pairs").textContent(),
      /Selected connection/,
    );
    await map
      .getByRole("button", { name: /Ask before publishing a second report/ })
      .click();
    assert.match(await map.locator("#map-pairs").textContent(), /Unexamined/);
    assert.doesNotMatch(
      await map.locator("#map-pairs").textContent(),
      /Open revision/,
    );
    await map.getByRole("button", { name: "Close map", exact: true }).click();
    assert.equal(
      writes.length,
      0,
      "Map navigation must never write review decisions",
    );
    await page.locator("#edit").click();
    await page
      .locator("#editor summary")
      .filter({ hasText: /^Rationale$/ })
      .click();
    await page
      .locator('[data-field="/rationale"] textarea')
      .fill("Scope remains genuinely unresolved after source review.");
    await page
      .locator("#reason")
      .fill("Synthetic relationship field correction.");
    await page.locator("#save").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Pending revision saved"),
    );
    await page
      .locator("#reason")
      .fill("Accept faithful uncertainty, not permission.");
    await page.locator("#accept").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Decision recorded"),
    );
    assert.match(
      await page.locator("#object-status").textContent(),
      /accepted/i,
    );
    await page
      .getByRole("button", { name: "Relationship map", exact: true })
      .click();
    await map
      .getByRole("button", { name: "Show all endpoints", exact: true })
      .click();
    assert.equal(await map.locator(".map-edge.unresolved").count(), 1);
    assert.equal(await map.locator(".map-edge.pending").count(), 0);
    assert.match(
      await map.locator("#map-pairs").textContent(),
      /Scope remains genuinely unresolved/,
    );
    await page.screenshot({
      path: "/tmp/remit-review-relationship-map.png",
    });
    await map
      .getByRole("button", { name: /Open revision · reviewed · Unresolved/ })
      .click();
    assert.equal(await map.isVisible(), false);
    // Exercise graph currency through the public HTTP curation interface.
    const headers = {
      "X-Review-Token": new URL(process.env.REVIEW_WEB_URL).hash.slice(7),
      Origin: new URL(process.env.REVIEW_WEB_URL).origin,
    };
    const review = async () =>
      (
        await page.request.get(
          new URL("/api/review/interaction", process.env.REVIEW_WEB_URL).href,
          { headers },
        )
      ).json();
    const act = async (packet, action) => {
      const result = await page.request.post(
        new URL("/api/action", process.env.REVIEW_WEB_URL).href,
        {
          headers,
          data: {
            kind: "interaction",
            basis: packet.basis,
            human_confirmed: true,
            action,
          },
        },
      );
      assert.equal(result.status(), 200, await result.text());
    };
    let packet = await review();
    const original = packet.packet.view.revisions[0];
    const edited = structuredClone(original.content);
    edited.operation.description.value = "Changed report submission";
    await act(packet, {
      kind: "revision",
      change: "edit",
      parents: [original.revision_id],
      contents: [edited],
      source_observations: [],
      reason: "Synthetic endpoint currency check",
    });
    await page.locator("#refresh").click();
    await page.waitForFunction(() => !document.body.classList.contains("busy"));
    await page
      .getByRole("button", { name: "Relationship map", exact: true })
      .click();
    assert.equal(
      await map.locator(".map-edge.unresolved").count(),
      1,
      "Pending endpoint must not stale accepted relationships",
    );
    await map.getByRole("button", { name: "Close map", exact: true }).click();
    packet = await review();
    await act(packet, {
      kind: "decision",
      subject: packet.packet.view.unreviewed[0],
      decision: "accept",
      reason: "Synthetic new endpoint accepted",
    });
    await page.locator("#refresh").click();
    await page.waitForFunction(() => !document.body.classList.contains("busy"));
    await page
      .getByRole("button", { name: "Relationship map", exact: true })
      .click();
    assert.equal(
      await map.locator(".map-edge").count(),
      0,
      "Stale relationships must never connect replacement endpoints",
    );
    assert.match(await map.locator("#map-history").textContent(), /stale/);
    assert.match(await map.locator("#map-pairs").textContent(), /Unexamined/);
    await map.getByRole("button", { name: "Close map", exact: true }).click();
    await page.screenshot({ path: "/tmp/remit-review-relationship.png" });
  } else {
    await page.locator("#objects .object-row button").first().click();
    await page
      .locator("#editor summary")
      .filter({ hasText: /^Realizations$/ })
      .click();
    const realization = page.getByRole("group", {
      name: "Realization · CLI · synthetic send",
      exact: true,
    });
    await realization.waitFor({ state: "visible", timeout: 3000 });
    await realization.locator(":scope > summary").click();
    const component = realization.getByRole("group", {
      name: "Component · command-site",
      exact: true,
    });
    await component.waitFor({ state: "visible" });
    await component.locator(":scope > summary").click();
    assert.match(await component.textContent(), /O1/);
    await realization.scrollIntoViewIfNeeded();
    await page.screenshot({ path: "/tmp/remit-review-nested-fields.png" });
    assert.equal(
      await realization
        .locator(".field-label > span")
        .filter({ hasText: /^\d+$/ })
        .count(),
      0,
    );
    await page
      .getByRole("button", { name: "Evidence", exact: true })
      .first()
      .click();
    await page.locator(".evidence-link-source").first().click();
    await page.waitForSelector(".source-line.highlight");
    await page.locator("#edit").click();
    const description = page.locator(
      '[data-field="/operation/description/value"] textarea',
    );
    await description.fill("Browser revised report submission");
    await page
      .locator("#editor summary")
      .filter({ hasText: /^Realizations$/ })
      .click();
    await page
      .locator('[data-field="/realizations/0/entry/value"] textarea')
      .fill("synthetic submit");
    await page.reload();
    await page.waitForFunction(
      () => document.querySelector("#run-name").textContent === "browser-01",
    );
    await page.locator("#objects .object-row button").first().click();
    assert.equal(
      await description.inputValue(),
      "Browser revised report submission",
    );
    await page
      .locator("#editor summary")
      .filter({ hasText: /^Realizations$/ })
      .click();
    assert.equal(
      await page
        .locator('[data-field="/realizations/0/entry/value"] textarea')
        .inputValue(),
      "synthetic submit",
    );
    await page
      .locator("#reason")
      .fill("Synthetic source-first field correction.");
    await page.locator("#save").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Pending revision saved"),
    );
    assert.match(
      await page.locator("#object-status").textContent(),
      /pending/i,
    );
    await page
      .locator("#reason")
      .fill("Synthetic reviewer checked revised content.");
    await page.locator("#accept").click();
    await page.waitForFunction(() =>
      document
        .querySelector("#message")
        .textContent.includes("Decision recorded"),
    );
    assert.match(
      await page.locator("#object-status").textContent(),
      /accepted/i,
    );
    await page.locator("#diff").click();
    await page.waitForSelector(".diff-row");
    assert.match(
      await page.locator("#comparison").textContent(),
      /Browser revised report submission/,
    );
    await page.getByRole("button", { name: "Back to fields" }).click();
    await page.screenshot({ path: "/tmp/remit-review-interaction.png" });
    await page.locator('[data-kind="authorization"]').click();
    await page.waitForFunction(() =>
      document
        .querySelector("#object-heading")
        .textContent.includes("Do not forward"),
    );
    await page.locator("#reason").fill("Synthetic accidental acceptance.");
    await page.locator("#accept").click();
    await page.waitForFunction(() => !document.body.classList.contains("busy"));
    assert.equal(
      await page.locator("#reject").textContent(),
      "Change to Reject",
    );
    await page
      .locator("#reason")
      .fill("Workflow requirement; correct the mistaken accept.");
    await page.locator("#reject").click();
    await page.waitForFunction(() => !document.body.classList.contains("busy"));
    assert.match(await page.locator("#object-status").textContent(), /reject/i);
    await page.reload();
    await page.waitForFunction(
      () => document.querySelector("#run-name").textContent === "browser-01",
    );
    await page.locator('[data-kind="authorization"]').click();
    await page.waitForFunction(() => !document.body.classList.contains("busy"));
    assert.match(await page.locator("#object-status").textContent(), /reject/i);
  }
  assert.equal(externalRequests.length, 0);
  assert.equal(errors.length, 0, errors.join("\n"));
  console.log(
    "Browser source navigation, draft recovery, exact revision review, and Auth rendering passed.",
  );
} finally {
  await browser.close();
}
