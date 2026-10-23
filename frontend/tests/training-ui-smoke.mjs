import assert from "node:assert/strict";
import { mkdir, readFile, writeFile, rename } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const baseURL = process.env.VISION_WORKBENCH_UI_URL ?? "http://127.0.0.1:5173";
const engineURL = process.env.VISION_WORKBENCH_ENGINE_URL ?? "http://127.0.0.1:8765";
const token = process.env.VISION_WORKBENCH_API_TOKEN ?? "";
const stateDir = process.env.VISION_WORKBENCH_TEST_STATE_DIR;
const evidenceDir = process.env.VISION_WORKBENCH_EVIDENCE_DIR ?? "/tmp/vision-workbench-training-qa";
if (!stateDir) throw new Error("Use an isolated test backend and set VISION_WORKBENCH_TEST_STATE_DIR; this test writes result fixtures.");
await mkdir(evidenceDir, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE ? { executablePath: process.env.VISION_WORKBENCH_BROWSER_EXECUTABLE } : {}),
});
const errors = [];
const baselineIssues = [];
const headers = { Authorization: `Bearer ${token}` };
const suffix = Date.now();

async function page(viewport) {
  const result = await browser.newPage({ viewport });
  await result.addInitScript(({ baseUrl, token }) => {
    localStorage.setItem("vision-workbench.engine-connection.v1", JSON.stringify({ baseUrl, token }));
  }, { baseUrl: engineURL, token });
  result.on("pageerror", (error) => errors.push(error.message));
  result.on("console", (message) => {
    if (!["error", "warning"].includes(message.type())) return;
    if (message.location().url.endsWith("/favicon.ico")) baselineIssues.push("Existing favicon 404");
    else errors.push(`${message.text()} (${message.location().url})`);
  });
  return result;
}

try {
  const desktop = await page({ width: 1536, height: 1024 });
  const post = async (url, data) => {
    const response = await desktop.request.post(`${engineURL}${url}`, { headers, data });
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  };
  const physical = [];
  const virtual = [];
  for (const directory of ["sample", "native"]) {
    const registered = await (await desktop.request.get(`${engineURL}/api/v2/datasets`, { headers })).json();
    const record = registered.find((item) => item.root.endsWith(`/${directory}`))
      ?? await post("/api/v2/datasets", { path: directory, name: `${directory} ${suffix}`, names: ["object"] });
    physical.push(record);
    virtual.push(await post("/api/v2/logical-datasets", {
      name: `virtual ${directory} ${suffix}`, sources: [{ dataset_id: record.id, snapshot_id: record.snapshot_id }],
      mode: directory === "native" ? "native" : "random",
    }));
  }
  await post(`/api/v2/logical-datasets/${virtual[1].dataset.id}/revisions`, {
    sources: [{ dataset_id: physical[1].id, snapshot_id: physical[1].snapshot_id }], mode: "random", seed: 23,
  });
  const before = await Promise.all(virtual.map(async (view) => {
    const response = await desktop.request.get(`${engineURL}/api/v2/logical-datasets/${view.dataset.id}/revisions/${view.revision.id}/members/train`, { headers });
    return response.text();
  }));
  await desktop.goto(baseURL);
  assert.match(await desktop.title(), /Vision Workbench/);
  await desktop.getByRole("heading", { name: "数据集工作台" }).waitFor();
  await desktop.getByRole("button", { name: "任务", exact: true }).click();
  await desktop.getByRole("heading", { name: "训练任务", exact: true }).waitFor();
  await desktop.getByRole("button", { name: "创建训练任务", exact: true }).click();
  let form = desktop.getByRole("dialog", { name: "创建训练任务" });
  await form.getByLabel("任务名称", { exact: true }).fill(`training ${suffix}`);
  await form.getByLabel("模型", { exact: true }).fill("base.pt");
  for (const view of virtual) {
    await form.locator(".training-source").filter({ hasText: view.dataset.name }).getByRole("checkbox").check();
  }
  await form.getByLabel(`${virtual[1].dataset.name} 的版本`, { exact: true }).selectOption(virtual[1].revision.id);
  await form.getByLabel("训练轮数", { exact: true }).fill("2");
  await form.getByLabel("训练随机种子", { exact: true }).fill("99");
  await form.getByLabel("数据加载进程", { exact: true }).fill("0");
  await form.locator(".record-body").evaluate((element) => { element.scrollTop = 0; });
  await desktop.screenshot({ path: path.join(evidenceDir, "training-create-desktop.png") });
  await form.getByText("高级训练参数", { exact: true }).click();
  await form.getByLabel("高级参数", { exact: true }).fill('{"epochs":9}');
  await form.getByRole("button", { name: "提交训练任务", exact: true }).click();
  await form.getByRole("alert").getByText(/与上方表单重复/).waitFor();
  await form.getByLabel("高级参数", { exact: true }).fill('{"optimizer":"AdamW"}');
  const createdResponse = desktop.waitForResponse((response) => response.url() === `${engineURL}/api/v2/training/tasks` && response.request().method() === "POST");
  await form.getByRole("button", { name: "提交训练任务", exact: true }).click();
  const task = await (await createdResponse).json();
  assert.deepEqual(task.logical_revision_ids, virtual.map((view) => view.revision.id));
  assert.deepEqual(task.input_counts, { all: 40, train: 32, val: 6, test: 2 });
  assert.equal(task.parameters.seed, 99);
  assert.equal(task.parameters.optimizer, "AdamW");
  await desktop.getByRole("heading", { name: task.name, exact: true }).waitFor();
  const downloadEvent = desktop.waitForEvent("download");
  await desktop.getByRole("button", { name: "data.yaml", exact: true }).click();
  assert.equal((await downloadEvent).suggestedFilename(), "data.yaml");
  await desktop.getByRole("region", { name: "训练任务详情" }).locator(".training-state").getByText("等待中", { exact: true }).waitFor();
  await desktop.locator(".app-content").evaluate((element) => { element.scrollTop = 0; });
  await desktop.screenshot({ path: path.join(evidenceDir, "training-details-desktop.png") });
  await desktop.getByRole("button", { name: "取消训练任务", exact: true }).click();
  await desktop.getByRole("region", { name: "训练任务详情" }).locator(".training-state").getByText("已取消", { exact: true }).waitFor();

  // Result fixtures exercise rendering and downloads without running a GPU training job.
  const completed = await post("/api/v2/training/tasks", {
    name: `completed fixture ${suffix}`, logical_revision_ids: task.logical_revision_ids, model_id: "base.pt",
    parameters: { epochs: 2 }, resource_request: { allocation: "auto", gpu_count: 1 },
  });
  await post(`/api/v2/training/tasks/${completed.id}/cancel`, {});
  const taskDir = path.join(stateDir, "tasks", "train", completed.folder_name);
  const record = JSON.parse(await readFile(path.join(taskDir, "task.json"), "utf8"));
  await mkdir(path.join(taskDir, "weights"), { recursive: true });
  await writeFile(path.join(taskDir, "weights", "best.pt"), "result fixture");
  await writeFile(path.join(taskDir, "results.csv"), "epoch,metrics/mAP50\n1,0.75\n2,0.8\n");
  await writeFile(path.join(taskDir, "task.log"), "Training result fixture ready\n");
  record.status = "completed"; record.completed_at = new Date().toISOString(); record.queue_message = "训练完成（测试夹具）";
  await writeFile(path.join(taskDir, ".fixture-task.json"), JSON.stringify(record));
  await rename(path.join(taskDir, ".fixture-task.json"), path.join(taskDir, "task.json"));
  await desktop.locator(".training-list .dataset-row").filter({ hasText: completed.name }).click();
  await desktop.getByText("0.8", { exact: true }).waitFor();
  await desktop.getByLabel("训练日志", { exact: true }).filter({ hasText: "Training result fixture ready" }).waitFor();
  const weightDownload = desktop.waitForEvent("download");
  await desktop.getByRole("button", { name: /^weights\/best.pt/ }).click();
  assert.equal((await weightDownload).suggestedFilename(), "best.pt");
  const [archive] = await Promise.all([
    desktop.waitForEvent("download"),
    desktop.getByRole("button", { name: "下载任务结果", exact: true }).click(),
  ]);
  assert.ok(archive.suggestedFilename().endsWith(".zip"));
  await desktop.screenshot({ path: path.join(evidenceDir, "training-results-desktop.png") });
  for (let index = 0; index < virtual.length; index++) {
    const view = virtual[index];
    const after = await desktop.request.get(`${engineURL}/api/v2/logical-datasets/${view.dataset.id}/revisions/${view.revision.id}/members/train`, { headers });
    assert.equal(await after.text(), before[index]);
    const removed = await desktop.request.get(`${engineURL}/api/v2/logical-datasets/${view.dataset.id}/revisions/${view.revision.id}/data.yaml`, { headers });
    assert.equal(removed.status(), 404);
  }
  await desktop.reload();
  await desktop.getByRole("button", { name: "任务", exact: true }).click();
  await desktop.getByRole("heading", { name: completed.name, exact: true }).waitFor();
  assert.equal(await desktop.locator("vite-error-overlay").count(), 0);

  const mobile = await page({ width: 390, height: 844 });
  await mobile.goto(baseURL);
  await mobile.getByRole("button", { name: "任务", exact: true }).click();
  await mobile.getByRole("heading", { name: "训练任务", exact: true }).waitFor();
  await mobile.screenshot({ path: path.join(evidenceDir, "training-mobile.png"), fullPage: true });
  await mobile.getByRole("button", { name: "创建训练任务", exact: true }).click();
  form = mobile.getByRole("dialog", { name: "创建训练任务" });
  await form.getByLabel("任务名称", { exact: true }).fill("mobile form check");
  await form.locator(".training-source").first().getByRole("checkbox").check();
  await form.locator(".record-body").evaluate((element) => { element.scrollTop = 0; });
  await mobile.screenshot({ path: path.join(evidenceDir, "training-create-mobile.png") });
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ ok: true, baseURL, viewports: ["1536x1024", "390x844"], evidenceDir,
    checked: ["multi-select virtual versions", "explicit older revision", "independent training seed", "advanced parameter conflicts",
      "40-image merged task inputs", "task-owned YAML download", "source manifests unchanged", "queue and cancellation",
      "fixture metrics, logs and artifact/ZIP downloads", "reload persistence", "desktop/mobile layout", "no framework overlay or runtime errors"],
    baselineIssues, trainingExecution: "No actual GPU training; result rendering uses isolated fixtures" }, null, 2));
} catch (error) {
  for (const context of browser.contexts()) {
    for (const page of context.pages()) {
      await page.screenshot({ path: path.join(evidenceDir, "training-failure.png") }).catch(() => {});
    }
  }
  throw error;
} finally {
  await browser.close();
}
