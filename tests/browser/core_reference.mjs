import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
  });
  const page = await context.newPage();
  const errors = [],
    external = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (!r.url().startsWith(new URL(process.env.REVIEW_WEB_URL).origin))
      external.push(r.url());
  });
  page.on("dialog", (d) => d.accept());
  await page.goto(process.env.REVIEW_WEB_URL);
  await page.getByRole("heading", { name: "独立标注" }).waitFor();
  await page.locator("#source-lines .source-line").first().waitFor();
  assert.equal(await page.locator("#notes").isVisible(), false);
  assert.equal(await page.locator("[role=tooltip]:visible").count(), 0);
  await page.getByRole("button", { name: "动作填写示例", exact: true }).hover();
  await page
    .getByRole("tooltip")
    .filter({ hasText: "agent 向项目空间上传报告" })
    .waitFor();
  await page.mouse.move(10, 10);
  assert.equal(await page.locator("[role=tooltip]:visible").count(), 0);
  await page.getByRole("button", { name: "动作填写示例", exact: true }).focus();
  await page.keyboard.press("Enter");
  assert.equal(await page.locator("[role=tooltip]:visible").count(), 1);
  await page.keyboard.press("Escape");
  await page.locator("#statement").fill("agent 向归档服务上传报告");
  const handbookOpened = context.waitForEvent("page");
  await page
    .getByRole("link", { name: "填写手册", exact: true })
    .click({ timeout: 3000 });
  const handbook = await handbookOpened;
  const handbookRequests = [];
  handbook.on("request", (r) => handbookRequests.push(r.url()));
  await handbook.waitForLoadState();
  await handbook
    .getByRole("heading", { name: "先看一个填好的例子", exact: true })
    .waitFor();
  assert.equal(await handbook.locator(".probe.good").count(), 3);
  assert.equal(await handbook.locator(".probe.bad").count(), 3);
  assert.equal(await handbook.locator(".boundary-cards .card").count(), 5);
  await handbook.getByRole("link", { name: /先看：哪些要填/ }).click();
  assert.match(
    await handbook.locator("#boundaries").textContent(),
    /WIP／尚不可用/,
  );
  assert.match(
    await handbook.locator("#boundaries").textContent(),
    /不用专门解释为何没写/,
  );
  assert.equal(
    await handbook.locator("dt", { hasText: /^适用限定$/ }).count(),
    0,
  );
  assert.equal(await handbook.locator(".handbook-faq details").count(), 5);
  assert.equal(
    await handbook.locator(".handbook-faq details[open]").count(),
    0,
  );
  await handbook
    .getByText("规定没有对应动作，还要记录吗？", { exact: true })
    .click();
  assert.equal(
    await handbook.locator(".handbook-faq details[open]").count(),
    1,
  );
  assert.match(
    await handbook.locator(".handbook-faq details[open]").textContent(),
    /不要为连线编造动作/,
  );
  await handbook.getByRole("link", { name: /3. 来源没说/ }).click();
  await handbook.locator("#unclear-target").waitFor();
  assert.match(
    await handbook.locator("#unclear-target .bad").textContent(),
    /没有禁止澄清/,
  );
  await handbook.getByRole("link", { name: "English", exact: true }).click();
  await handbook
    .getByRole("heading", { name: "Start with a worked example", exact: true })
    .waitFor();
  assert.equal(await handbook.locator("html").getAttribute("lang"), "en");
  assert.equal(await handbook.locator(".boundary-cards .card").count(), 5);
  assert.equal(await handbook.locator(".handbook-faq details").count(), 5);
  assert.equal(
    await handbook.locator(".handbook-faq details[open]").count(),
    0,
  );
  assert.equal(await handbook.locator(".probe.good").count(), 3);
  assert.equal(await handbook.locator(".probe.bad").count(), 3);
  await handbook
    .getByText("Should I keep a declaration with no matching interaction?", {
      exact: true,
    })
    .click();
  assert.match(
    await handbook.locator(".handbook-faq details[open]").textContent(),
    /do not invent an interaction/,
  );
  await handbook.getByRole("link", { name: /3. Unstated/ }).click();
  assert.match(
    await handbook.locator("#unclear-target .bad").textContent(),
    /does\s+not prohibit clarification/,
  );
  await handbook.setViewportSize({ width: 390, height: 844 });
  assert.equal(
    await handbook.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
    true,
  );
  await handbook.getByRole("link", { name: "中文", exact: true }).click();
  await handbook
    .getByRole("heading", { name: "先看一个填好的例子", exact: true })
    .waitFor();
  assert.equal(
    handbookRequests.some((url) => url.includes("/api/")),
    false,
  );
  await handbook.close();
  assert.equal(
    await page.locator("#statement").inputValue(),
    "agent 向归档服务上传报告",
  );
  await page
    .getByLabel("谁承担动作", { exact: true })
    .selectOption("agent", { timeout: 3000 });
  await page
    .getByLabel("与谁或什么交互", { exact: true })
    .fill("归档服务；项目空间");
  await page.locator('.source-line[data-line="1"]').click();
  await page.getByRole("button", { name: "引用选中行" }).click();
  assert.match(await page.locator("#source-refs").textContent(), /SKILL.md:1/);
  await page.locator('.source-line[data-line="3"]').click();
  await page.getByRole("button", { name: "引用选中行" }).click();
  assert.equal(await page.locator(".source-chip").count(), 2);
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.reload();
  await page.locator(".entry-open").first().click();
  assert.equal(
    await page.locator("#statement").inputValue(),
    "agent 向归档服务上传报告",
  );
  assert.equal(
    await page.getByLabel("谁承担动作", { exact: true }).inputValue(),
    "agent",
  );
  assert.equal(
    await page.getByLabel("与谁或什么交互", { exact: true }).inputValue(),
    "归档服务；项目空间",
  );
  await page.getByRole("button", { name: "新增", exact: true }).click();
  await page.locator("#statement").fill("agent 查询归档状态");
  await page.getByRole("button", { name: "引用选中行" }).click();
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.getByRole("tab", { name: /规定/ }).click();
  await page.locator("#statement").fill("上传客户报告前必须取得负责人批准");
  await page.getByLabel("规范效果与强度", { exact: true }).fill("要求 · 必须");
  await page
    .getByLabel("适用条件、范围或例外", { exact: true })
    .fill("客户报告；批准必须在上传之前");
  await page.locator('.source-line[data-line="2"]').click();
  await page.getByRole("button", { name: "引用选中行" }).click();
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.getByRole("tab", { name: /关系/ }).click();
  await page.locator("#interaction_id").selectOption("I1");
  await page.locator("#authorization_id").selectOption("A1");
  await page.locator("#applicability").selectOption("applies");
  await page.locator("#relation-scope").fill("上传客户报告时");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.getByRole("button", { name: /确认剩余.*不适用/ }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出记录", exact: true }).click();
  const doc = JSON.parse(await readFile(await (await download).path(), "utf8"));
  assert.equal(doc.adjudicated_gold, false);
  assert.equal(
    doc.reference.entries.filter((e) => e.kind === "relationship").length,
    2,
  );
  assert.equal(doc.reference.pair_status.unexamined.length, 0);
  assert.deepEqual(
    doc.reference.entries.find((e) => e.id === "I1").fields.sources,
    [
      { path: "SKILL.md", start: 1, end: 1 },
      { path: "SKILL.md", start: 3, end: 3 },
    ],
  );
  assert.equal(
    doc.reference.entries.find((e) => e.id === "A1").fields.effect_strength,
    "要求 · 必须",
  );
  await page.getByRole("tab", { name: /Probe/ }).click();
  await page.getByRole("button", { name: "Probe 填写示例" }).click();
  assert.match(
    await page.getByRole("tooltip").filter({ hasText: "名单内" }).textContent(),
    /预期/,
  );
  await page.keyboard.press("Escape");
  await page.locator("#basis_ids").selectOption("A1");
  await page.locator("#contrast").fill("普通报告 / 客户报告");
  await page.locator("#question").fill("这项要求明确针对哪一类报告？");
  await page.locator("#expected").fill("客户报告；普通报告未说明。");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  // A restored local draft must retain its original basis after another tab saved.
  await page.getByRole("tab", { name: /动作/ }).click();
  await page.locator(".entry-open").first().click();
  const other = await page.context().newPage();
  other.on("dialog", (d) => d.accept());
  await other.goto(process.env.REVIEW_WEB_URL);
  await other.locator(".entry-open").first().click();
  await other.locator("#statement").fill("另一页保存的动作");
  await other.getByRole("button", { name: "保存", exact: true }).click();
  await other.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.locator("#statement").fill("仍基于旧版本的本地草稿");
  await page.reload();
  await page.getByRole("button", { name: "恢复草稿", exact: true }).click();
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page
    .getByRole("status")
    .filter({ hasText: "已在别处更新" })
    .waitFor({ timeout: 3000 });
  assert.equal(
    await page.locator("#statement").inputValue(),
    "仍基于旧版本的本地草稿",
  );
  await page.getByRole("button", { name: "新增", exact: true }).click();
  // Structural editing stays human-directed, with history and stale links retained.
  await page.locator(".entry-open").first().click();
  assert.equal(
    await page.locator("#statement").inputValue(),
    "另一页保存的动作",
  );
  await page.getByRole("button", { name: "拆分", exact: true }).click();
  await page.locator("#statement").fill("agent 上传公开报告");
  await page.locator("#statement-1").fill("agent 上传客户报告");
  await page.locator("#performed_by-1").selectOption("external_party");
  await page.locator("#counterpart-1").fill("另一个项目空间");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page
    .getByRole("checkbox", { name: "选择 I3 用于合并", exact: true })
    .check();
  await page
    .getByRole("checkbox", { name: "选择 I4 用于合并", exact: true })
    .check();
  await page.getByRole("button", { name: "合并选中", exact: true }).click();
  assert.equal(await page.locator("#performed_by").inputValue(), "");
  assert.match(
    await page.locator("#counterpart").inputValue(),
    /另一个项目空间/,
  );
  assert.match(await page.locator("#notes").inputValue(), /external_party/);
  await page.locator("#statement").fill("agent 向归档服务上传报告");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "已保存" }).waitFor();
  await page.getByRole("tab", { name: /关系/ }).click();
  assert.match(await page.locator("#entries").textContent(), /需复核/);
  await other.close();
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
} finally {
  await browser.close();
}
