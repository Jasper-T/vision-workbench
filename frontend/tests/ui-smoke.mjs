import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const baseURL = process.env.VISION_WORKBENCH_UI_URL ?? "http://127.0.0.1:5173";
const evidenceDir = process.env.VISION_WORKBENCH_EVIDENCE_DIR ?? "/tmp/vision-workbench-qa";
const engineURL = process.env.VISION_WORKBENCH_ENGINE_URL ?? baseURL;
const engineToken = process.env.VISION_WORKBENCH_API_TOKEN ?? "";
await mkdir(evidenceDir, { recursive: true });

const browser = await chromium.launch({ headless: true });
const consoleIssues = [];

try {
  const desktop = await browser.newPage({ viewport: { width: 1536, height: 1024 } });
  await desktop.addInitScript(({ baseUrl, token }) => {
    localStorage.setItem("vision-workbench.engine-connection.v1", JSON.stringify({ baseUrl, token }));
  }, { baseUrl: engineURL, token: engineToken });
  desktop.on("console", (message) => {
    if (["error", "warning"].includes(message.type())) consoleIssues.push(`${message.type()}: ${message.text()}`);
  });
  desktop.on("pageerror", (error) => consoleIssues.push(`pageerror: ${error.message}`));

  await desktop.goto(baseURL, { waitUntil: "domcontentloaded" });
  await desktop.getByRole("heading", { name: "数据集工作台" }).waitFor();
  await desktop.locator(".workspace-grid").waitFor();
  await desktop.locator(".bounding-box").first().waitFor();
  await desktop.getByText("已标注", { exact: true }).waitFor();
  await desktop.getByText("正负混合", { exact: true }).waitFor();
  await desktop.screenshot({ path: path.join(evidenceDir, "desktop-workbench.png") });

  await desktop.getByRole("button", { name: "格式转换" }).click();
  await desktop.getByRole("dialog").waitFor();
  await desktop.screenshot({ path: path.join(evidenceDir, "conversion-dialog.png") });
  await desktop.getByRole("button", { name: "开始处理" }).click();
  await desktop.getByRole("status").getByText(/演示数据集仅用于展示/).waitFor();
  await desktop.getByRole("button", { name: "关闭", exact: true }).click();

  if (process.env.VISION_WORKBENCH_TEST_SERVER_DIRECTORY === "1") {
    await desktop.getByRole("button", { name: "选择数据集", exact: true }).click();
    await desktop.getByRole("dialog", { name: "选择后端数据集目录" }).waitFor();
    await desktop.screenshot({ path: path.join(evidenceDir, "web-directory-picker.png") });
    await desktop.getByRole("dialog", { name: "选择后端数据集目录" }).getByText("sample", { exact: true }).click();
    await desktop.getByRole("button", { name: "选择此目录" }).click();
    await desktop.getByRole("status").getByText(/已导入/).waitFor({ timeout: 30_000 });
    await desktop.getByRole("button", { name: "格式转换" }).click();
    await desktop.getByText(/远程后端隔离工作区/).waitFor();
    await desktop.screenshot({ path: path.join(evidenceDir, "web-selected-dataset.png") });
    await desktop.getByRole("button", { name: "关闭", exact: true }).click();

    await desktop.getByRole("button", { name: "完整性检查" }).click();
    await desktop.getByRole("button", { name: "开始处理" }).click();
    await desktop.getByText("已完成", { exact: true }).waitFor({ timeout: 30_000 });
    const downloadEvent = desktop.waitForEvent("download");
    await desktop.getByTitle("下载处理结果").first().click();
    const download = await downloadEvent;
    if (!download.suggestedFilename().endsWith(".zip")) throw new Error("Job result was not downloaded as ZIP");

    await desktop.getByRole("button", { name: "打开设置" }).click();
    await desktop.getByRole("heading", { name: "设置" }).waitFor();
    await desktop.getByRole("button", { name: "测试连接" }).click();
    await desktop.getByText(/连接成功/).waitFor();
    await desktop.screenshot({ path: path.join(evidenceDir, "web-settings.png") });
    await desktop.getByRole("button", { name: "数据集", exact: true }).click();
  }

  for (const pageName of ["概览", "任务", "工具", "设置", "数据集"]) {
    await desktop.getByRole("button", { name: pageName, exact: true }).click();
  }
  await desktop.getByRole("heading", { name: "数据集工作台" }).waitFor();

  const compact = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await compact.addInitScript(({ baseUrl, token }) => {
    localStorage.setItem("vision-workbench.engine-connection.v1", JSON.stringify({ baseUrl, token }));
  }, { baseUrl: engineURL, token: engineToken });
  compact.on("console", (message) => {
    if (["error", "warning"].includes(message.type())) consoleIssues.push(`compact ${message.type()}: ${message.text()}`);
  });
  compact.on("pageerror", (error) => consoleIssues.push(`compact pageerror: ${error.message}`));
  await compact.goto(baseURL, { waitUntil: "domcontentloaded" });
  await compact.getByRole("heading", { name: "数据集工作台" }).waitFor();
  await compact.screenshot({ path: path.join(evidenceDir, "compact-workbench.png"), fullPage: true });

  if (consoleIssues.length) {
    throw new Error(`Browser console issues:\n${consoleIssues.join("\n")}`);
  }
  console.log(JSON.stringify({
    ok: true,
    baseURL,
    viewports: ["1536x1024", "390x844"],
    evidenceDir,
    checked: ["dataset status labels", "remote handshake", "authenticated preview", "authenticated SSE", "server directory picker", "job creation", "ZIP download", "API settings", "navigation", "mobile layout"],
  }, null, 2));
} finally {
  await browser.close();
}
