import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const baseURL = process.env.VISION_WORKBENCH_UI_URL ?? "http://127.0.0.1:5173";
const engineURL = process.env.VISION_WORKBENCH_ENGINE_URL ?? baseURL;
const engineToken = process.env.VISION_WORKBENCH_API_TOKEN ?? "";
const evidenceDir = process.env.VISION_WORKBENCH_EVIDENCE_DIR ?? "/tmp/vision-workbench-qa";
const fullFlow = process.env.VISION_WORKBENCH_TEST_SERVER_DIRECTORY === "1";
await mkdir(evidenceDir, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE ? { executablePath: process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE } : {}),
});
const consoleIssues = [];
const baselineIssues = [];
const checked = [];
const datasetName = `UI smoke dataset ${Date.now()}`;
const updatedName = `${datasetName} updated`;
const headers = engineToken ? { Authorization: `Bearer ${engineToken}` } : {};

async function preparePage(viewport) {
  const page = await browser.newPage({ viewport });
  await page.addInitScript(({ baseUrl, token }) => {
    localStorage.setItem("vision-workbench.engine-connection.v1", JSON.stringify({ baseUrl, token }));
  }, { baseUrl: engineURL, token: engineToken });
  page.on("pageerror", (error) => consoleIssues.push(error.message));
  page.on("console", (message) => {
    if (["error", "warning"].includes(message.type()) && !/server responded with a status of (409|422)/.test(message.text())) {
      const location = message.location().url;
      if (location.endsWith("/favicon.ico")) baselineIssues.push("Existing favicon.ico request returns 404");
      else consoleIssues.push(`${message.text()} (${location})`);
    }
  });
  await page.goto(baseURL, { waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: "数据集工作台" }).waitFor();
  assert.match(await page.title(), /Vision Workbench/);
  assert.ok(page.url().startsWith(baseURL));
  assert.equal(await page.locator("vite-error-overlay").count(), 0);
  return page;
}

async function openCreate(page) {
  await page.getByRole("button", { name: "新建数据集", exact: true }).first().click();
  return page.getByRole("dialog", { name: "新建数据集", exact: true });
}

async function pickSample(page, form) {
  await form.getByRole("button", { name: "选择目录", exact: true }).click();
  const picker = page.getByRole("dialog", { name: "选择后端数据集目录" });
  await picker.getByText("sample", { exact: true }).click();
  await picker.getByRole("button", { name: "选择此目录", exact: true }).click();
}

try {
  const desktop = await preparePage({ width: 1536, height: 1024 });
  await desktop.screenshot({ path: path.join(evidenceDir, "desktop-workbench.png") });
  let form = await openCreate(desktop);
  await form.getByLabel("名称", { exact: true }).fill(datasetName);
  await form.getByLabel("版本", { exact: true }).fill("v2.0");
  await form.getByLabel("审核状态").selectOption("in_review");
  await form.getByLabel("使用状态").selectOption("available");
  await form.getByLabel("标签", { exact: true }).fill("夜间, 雨天");
  await form.getByLabel("描述", { exact: true }).fill("自动化验证数据集");
  for (const [index, type, name, value] of [
    [0, "text", "采集地点", "上海"], [1, "number", "评分", "4.5"],
    [2, "boolean", "已复核", "true"], [3, "date", "采集日期", "2026-10-20"],
  ]) {
    await form.getByRole("button", { name: "添加属性" }).click();
    const row = form.locator(".custom-attribute").nth(index);
    await row.getByLabel("属性名", { exact: true }).fill(name);
    await row.getByLabel("类型", { exact: true }).selectOption(type);
    if (type === "boolean") await row.getByLabel("属性值").selectOption(value);
    else await row.getByLabel("属性值").fill(value);
  }
  await form.locator(".record-body").evaluate((element) => { element.scrollTop = 0; });
  await desktop.screenshot({ path: path.join(evidenceDir, "dataset-form-desktop.png") });
  checked.push("creation form and four typed custom attributes");

  if (fullFlow) {
    await pickSample(desktop, form);
    await form.getByRole("button", { name: "创建数据集", exact: true }).click();
    await desktop.getByRole("status").getByText(`已创建 ${datasetName}`).waitFor();
    await desktop.locator(".bounding-box").first().waitFor();
    await desktop.reload();
    await desktop.getByRole("button", { name: "编辑属性", exact: true }).click();
    form = desktop.getByRole("dialog", { name: "编辑数据集", exact: true });
    assert.equal(await form.getByLabel("版本", { exact: true }).inputValue(), "v2.0");
    assert.equal(await form.locator(".custom-attribute").count(), 4);
    // A fixed field name must be rejected without closing or losing the form.
    await form.locator(".custom-attribute").first().getByLabel("属性名", { exact: true }).fill("version");
    await form.getByRole("button", { name: "保存修改" }).click();
    await form.getByRole("alert").getByText(/固定属性冲突/).waitFor();
    await form.locator(".custom-attribute").first().getByLabel("属性名", { exact: true }).fill("采集地点");
    await form.getByLabel("名称", { exact: true }).fill(updatedName);
    await form.getByLabel("版本", { exact: true }).fill("v2.1");
    await form.getByLabel("审核状态").selectOption("approved");
    await form.getByRole("button", { name: "删除属性 2", exact: true }).click();
    await form.getByRole("button", { name: "保存修改" }).click();
    await desktop.getByRole("status").getByText("数据集属性已更新").waitFor();
    await desktop.getByRole("button", { name: "刷新统计", exact: true }).click();
    await desktop.getByRole("status").getByText("数据集统计已刷新").waitFor();
    form = await openCreate(desktop);
    await form.getByLabel("名称", { exact: true }).fill("duplicate path");
    await pickSample(desktop, form);
    await form.getByRole("button", { name: "创建数据集", exact: true }).click();
    await form.getByRole("alert").getByText(/此路径已经登记/).waitFor();
    await form.getByRole("button", { name: "取消", exact: true }).click();
    checked.push("authenticated creation and preview", "reload persistence", "metadata edit and removal", "fixed-name validation", "duplicate-path validation", "statistics refresh");

    await desktop.getByRole("button", { name: "完整性检查", exact: true }).click();
    await desktop.getByRole("button", { name: "开始处理", exact: true }).click();
    const createdJobRow = desktop.locator(".job-row").filter({ hasText: updatedName });
    await createdJobRow.getByText("已完成", { exact: true }).waitFor({ timeout: 30_000 });
    const downloadEvent = desktop.waitForEvent("download");
    await createdJobRow.getByTitle("下载处理结果").click();
    assert.ok((await downloadEvent).suggestedFilename().endsWith(".zip"));
    checked.push("authenticated SSE and job ZIP download");
    await desktop.locator(".dataset-inspector").evaluate((element) => { element.scrollTop = 0; });
    await desktop.screenshot({ path: path.join(evidenceDir, "dataset-details-desktop.png") });
  } else {
    await form.getByRole("button", { name: "取消", exact: true }).click();
  }

  for (const pageName of ["概览", "任务", "工具", "设置", "数据集"]) {
    await desktop.getByRole("button", { name: pageName, exact: true }).click();
  }
  checked.push("navigation");
  const compact = await preparePage({ width: 390, height: 844 });
  await compact.screenshot({ path: path.join(evidenceDir, "compact-workbench.png"), fullPage: true });
  const compactForm = await openCreate(compact);
  await compactForm.getByRole("button", { name: "添加属性" }).click();
  await compactForm.locator(".custom-attribute").getByLabel("属性名", { exact: true }).fill("设备");
  await compactForm.locator(".record-body").evaluate((element) => { element.scrollTop = 0; });
  await compact.screenshot({ path: path.join(evidenceDir, "dataset-form-mobile.png") });
  assert.ok(await compact.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await compactForm.getByRole("button", { name: "取消", exact: true }).click();
  checked.push("390px form and page layout");

  if (fullFlow) {
    await desktop.getByRole("button", { name: "删除记录", exact: true }).click();
    await desktop.getByRole("dialog", { name: "删除数据集记录" }).getByRole("button", { name: "确认删除记录" }).click();
    await desktop.getByRole("heading", { name: "尚无数据集" }).waitFor();
    const response = await desktop.request.get(`${engineURL}/api/v2/filesystem/directories?path=sample`, { headers });
    assert.equal(response.status(), 200);
    assert.equal((await response.json()).current_is_dataset, true);
    checked.push("deletion returns to empty state and keeps source directory");
  }
  assert.deepEqual(consoleIssues, []);
  console.log(JSON.stringify({ ok: true, baseURL, engineURL, viewports: ["1536x1024", "390x844"],
    browser: process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE ?? "Playwright Chromium", evidenceDir,
    checked, baselineIssues, expectedConsoleResponses: fullFlow ? ["422 custom attribute conflict", "409 duplicate path"] : [],
  }, null, 2));
} finally {
  await browser.close();
}
