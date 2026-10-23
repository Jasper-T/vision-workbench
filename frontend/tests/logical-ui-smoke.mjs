import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const baseURL = process.env.VISION_WORKBENCH_UI_URL ?? "http://127.0.0.1:5173";
const engineURL = process.env.VISION_WORKBENCH_ENGINE_URL ?? "http://127.0.0.1:8765";
const token = process.env.VISION_WORKBENCH_API_TOKEN ?? "";
const evidenceDir = process.env.VISION_WORKBENCH_EVIDENCE_DIR ?? "/tmp/vision-workbench-logical-qa";
await mkdir(evidenceDir, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE ? { executablePath: process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE } : {}),
});
const issues = [];
const baselineIssues = [];
const suffix = Date.now();
const headers = { Authorization: `Bearer ${token}` };

async function page(viewport) {
  const result = await browser.newPage({ viewport });
  await result.addInitScript(({ baseUrl, token }) => {
    localStorage.setItem("vision-workbench.engine-connection.v1", JSON.stringify({ baseUrl, token }));
  }, { baseUrl: engineURL, token });
  result.on("pageerror", (error) => issues.push(error.message));
  result.on("console", (message) => {
    if (!["warning", "error"].includes(message.type())) return;
    if (message.location().url.endsWith("/favicon.ico")) baselineIssues.push("Existing favicon 404");
    else issues.push(`${message.text()} (${message.location().url})`);
  });
  return result;
}

try {
  const desktop = await page({ width: 1536, height: 1024 });
  const register = async (source) => {
    const response = await desktop.request.post(`${engineURL}/api/v2/datasets`, {
      headers, data: { path: source, name: `${source} ${suffix}` },
    });
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  };
  const flat = await register("sample");
  const native = await register("native");
  assert.equal(native.is_native_split, true);
  assert.deepEqual(native.split_counts, { train: 16, val: 3, test: 1 });
  const physicalURL = `${engineURL}/api/v2/datasets/${flat.id}/snapshots/${flat.snapshot_id}/members/train`;
  const physicalBefore = await (await desktop.request.get(physicalURL, { headers })).text();
  assert.equal(physicalBefore, "");
  await desktop.goto(baseURL);
  assert.match(await desktop.title(), /Vision Workbench/);
  await desktop.getByRole("heading", { name: "数据集工作台" }).waitFor();
  assert.equal(await desktop.locator("vite-error-overlay").count(), 0);
  await desktop.locator(".dataset-row").filter({ hasText: flat.name }).click();
  await desktop.getByRole("button", { name: "创建逻辑数据集", exact: true }).click();
  let form = desktop.getByRole("dialog", { name: "创建逻辑数据集", exact: true });
  assert.equal(await form.getByLabel("训练集 (%)", { exact: true }).inputValue(), "80");
  assert.equal(await form.getByLabel("验证集 (%)", { exact: true }).inputValue(), "15");
  assert.equal(await form.getByLabel("测试集 (%)", { exact: true }).inputValue(), "5");
  assert.equal(await form.getByLabel("随机种子", { exact: true }).inputValue(), "22");
  await form.getByLabel("名称", { exact: true }).fill(`logical ${suffix}`);
  await desktop.screenshot({ path: path.join(evidenceDir, "logical-create-desktop.png") });
  const creation = desktop.waitForResponse((response) => response.url() === `${engineURL}/api/v2/logical-datasets` && response.request().method() === "POST");
  await form.getByRole("button", { name: "创建逻辑数据集", exact: true }).click();
  const first = await (await creation).json();
  assert.deepEqual(first.revision.counts, { train: 16, val: 3, test: 1 });
  await desktop.getByRole("heading", { name: "逻辑数据集", exact: true }).waitFor();
  await desktop.getByRole("button", { name: "创建新版本", exact: true }).waitFor();
  const firstURL = `${engineURL}/api/v2/logical-datasets/${first.dataset.id}/revisions/${first.revision.id}/members/all`;
  const firstMembers = await (await desktop.request.get(firstURL, { headers })).text();
  const downloadEvent = desktop.waitForEvent("download");
  await desktop.getByRole("button", { name: "all.txt", exact: true }).click();
  assert.equal((await downloadEvent).suggestedFilename(), "all.txt");
  await desktop.getByRole("button", { name: "创建新版本", exact: true }).click();
  form = desktop.getByRole("dialog", { name: "创建逻辑数据集新版本", exact: true });
  await form.locator(".logical-source").filter({ hasText: native.name }).getByRole("checkbox").check();
  await form.getByLabel("随机种子", { exact: true }).fill("23");
  await form.getByRole("button", { name: "创建新版本", exact: true }).click();
  await desktop.getByRole("status").getByText(/逻辑数据集版本已创建/).waitFor();
  await desktop.getByLabel("查看版本").locator("option").filter({ hasText: "revision 2" }).waitFor({ state: "attached" });
  const secondId = await desktop.getByLabel("查看版本").locator("option").filter({ hasText: "revision 2" }).getAttribute("value");
  await desktop.getByLabel("查看版本").selectOption(secondId);
  assert.equal(await (await desktop.request.get(firstURL, { headers })).text(), firstMembers);
  assert.equal(await (await desktop.request.get(physicalURL, { headers })).text(), physicalBefore);
  await desktop.screenshot({ path: path.join(evidenceDir, "logical-details-desktop.png") });
  await desktop.reload();
  await desktop.getByRole("button", { name: "逻辑数据集", exact: true }).click();
  await desktop.getByLabel("查看版本").selectOption(first.revision.id);
  await desktop.getByText("22", { exact: true }).waitFor();
  await desktop.getByRole("button", { name: "物理数据集", exact: true }).click();
  await desktop.locator(".dataset-row").filter({ hasText: native.name }).click();
  await desktop.getByRole("button", { name: "创建逻辑数据集", exact: true }).click();
  form = desktop.getByRole("dialog", { name: "创建逻辑数据集", exact: true });
  assert.equal(await form.getByLabel("划分方式", { exact: true }).inputValue(), "native");
  await form.getByLabel("名称", { exact: true }).fill(`native logical ${suffix}`);
  await form.getByRole("button", { name: "创建逻辑数据集", exact: true }).click();
  await desktop.getByRole("heading", { name: "逻辑数据集", exact: true }).waitFor();

  const mobile = await page({ width: 390, height: 844 });
  await mobile.goto(baseURL);
  await mobile.getByRole("button", { name: "逻辑数据集", exact: true }).click();
  await mobile.getByRole("heading", { name: "逻辑数据集", exact: true }).waitFor();
  await mobile.screenshot({ path: path.join(evidenceDir, "logical-mobile.png"), fullPage: true });
  await mobile.getByRole("button", { name: "创建逻辑数据集", exact: true }).click();
  await mobile.getByRole("dialog").getByLabel("名称", { exact: true }).fill("mobile check");
  await mobile.screenshot({ path: path.join(evidenceDir, "logical-create-mobile.png") });
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(issues, []);
  console.log(JSON.stringify({ ok: true, baseURL, viewports: ["1536x1024", "390x844"], evidenceDir,
    checked: ["native scan counts", "80/15/5 and seed 22 defaults", "logical creation", "authenticated TXT download",
      "mix sources into revision 2", "revision 1 remains unchanged", "physical TXT remains unchanged", "reload persistence",
      "view old revision", "native mode default", "desktop and mobile layout", "no app runtime errors"], baselineIssues }, null, 2));
} finally {
  await browser.close();
}
