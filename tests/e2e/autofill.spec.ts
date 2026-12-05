import { expect, test, chromium } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const EXTENSION_DIST = path.join(REPO_ROOT, "extension/dist");
const MOCK_ATS_HTML = path.join(REPO_ROOT, "tests/mock_ats.html");

async function waitForBackend(url: string, timeoutMs = 45_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${url}/health`);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Backend at ${url} did not become ready in ${timeoutMs}ms`);
}

test("MV3 extension autofills mock_ats.html, highlights needs_review, and learns corrections", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "jaa-e2e-"));
  const factsPath = path.join(tmpDir, "facts.yaml");
  const resumePath = path.join(tmpDir, "resume.yaml");
  const dbPath = path.join(tmpDir, "qa_memory.db");
  const userDataDir = path.join(tmpDir, "chrome-profile");

  fs.copyFileSync(path.join(REPO_ROOT, "data/facts.example.yaml"), factsPath);
  fs.copyFileSync(path.join(REPO_ROOT, "data/resume.example.yaml"), resumePath);

  // Serve tests/mock_ats.html locally
  const htmlContent = fs.readFileSync(MOCK_ATS_HTML, "utf-8");
  const staticServer = http.createServer((_req, res) => {
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    res.end(htmlContent);
  });
  await new Promise<void>((resolve) => staticServer.listen(4173, "127.0.0.1", resolve));

  // Start FastAPI backend on localhost:8000 with isolated temp data paths
  const backendProc: ChildProcess = spawn(
    path.join(REPO_ROOT, ".venv/bin/uvicorn"),
    ["backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
    {
      cwd: REPO_ROOT,
      env: {
        ...process.env,
        HF_HUB_OFFLINE: "1",
        AUTOFILL_FACTS_PATH: factsPath,
        AUTOFILL_RESUME_PATH: resumePath,
        AUTOFILL_DB_PATH: dbPath,
        AUTOFILL_LLM_PROVIDER: "none",
      },
      stdio: "pipe",
    }
  );

  const backendLogs: string[] = [];
  backendProc.stdout?.on("data", (d) => backendLogs.push(d.toString()));
  backendProc.stderr?.on("data", (d) => backendLogs.push(d.toString()));

  let context: Awaited<ReturnType<typeof chromium.launchPersistentContext>> | null = null;
  try {
    await waitForBackend("http://127.0.0.1:8000");

    const libsRoot = path.join(REPO_ROOT, ".tools/chromium-libs/usr/lib/x86_64-linux-gnu");
    const launchEnv: Record<string, string | undefined> = {
      ...process.env,
      HOME: tmpDir,
      XDG_CONFIG_HOME: path.join(tmpDir, "xdg-config"),
      XDG_CACHE_HOME: path.join(tmpDir, "xdg-cache"),
    };
    if (fs.existsSync(libsRoot)) {
      const extraPaths = [libsRoot, path.join(libsRoot, "nss")].join(":");
      launchEnv.LD_LIBRARY_PATH = launchEnv.LD_LIBRARY_PATH
        ? `${extraPaths}:${launchEnv.LD_LIBRARY_PATH}`
        : extraPaths;
    }

    context = await chromium.launchPersistentContext(userDataDir, {
      channel: "chromium",
      headless: true,
      env: launchEnv as Record<string, string>,
      ignoreDefaultArgs: ["--disable-extensions"],
      args: [
        `--disable-extensions-except=${EXTENSION_DIST}`,
        `--load-extension=${EXTENSION_DIST}`,
      ],
    });

    let [serviceWorker] = context.serviceWorkers();
    if (!serviceWorker) {
      serviceWorker = await context.waitForEvent("serviceworker");
    }
    await serviceWorker.evaluate(async () => {
      await chrome.storage.local.set({ backendUrl: "http://127.0.0.1:8000" });
    });

    const page = context.pages()[0] ?? (await context.newPage());
    page.on("console", (msg) => console.log(`[PAGE ${msg.type()}]`, msg.text()));
    page.on("pageerror", (err) => console.log("[PAGE ERROR]", err));
    serviceWorker.on("console", (msg) => console.log(`[SW ${msg.type()}]`, msg.text()));
    await page.goto("http://127.0.0.1:4173/mock_ats.html", { waitUntil: "load" });
    await page.bringToFront();

    // Trigger autofill via the real MV3 extension service worker -> content script
    const triggerAutofill = async () => {
      for (let attempt = 0; attempt < 15; attempt++) {
        try {
          return await serviceWorker.evaluate(async () => {
            const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
            const tabId = tabs[0]?.id;
            if (!tabId) throw new Error("Mock ATS tab not found");
            return new Promise((resolve, reject) => {
              chrome.tabs.sendMessage(tabId, { type: "RUN_AUTOFILL" }, (res) => {
                if (chrome.runtime.lastError) {
                  reject(new Error(chrome.runtime.lastError.message));
                } else if (!res?.ok) {
                  reject(new Error(res?.error || "RUN_AUTOFILL failed"));
                } else {
                  resolve(res.summary);
                }
              });
            });
          });
        } catch (err) {
          if (attempt === 14) throw err;
          await new Promise((r) => setTimeout(r, 200));
        }
      }
    };

    await triggerAutofill();

    // Verify deterministic autofills + React controlled input mirror + visual states
    await expect(page.locator("#first_name")).toHaveValue("Alex");
    await expect(page.locator("#first_name")).toHaveClass(/jaa-field-confident/);
    await expect(page.locator("#last_name")).toHaveValue("Rivera");
    await expect(page.locator("#email")).toHaveValue("alex.rivera@example.com");
    await expect(page.locator("#linkedin")).toHaveValue(
      "https://www.linkedin.com/in/alex-rivera-example"
    );
    await expect(page.locator("#react_controlled_company")).toHaveValue("Northstar Systems");
    await expect(page.locator("#react-state-mirror")).toHaveText("Northstar Systems");

    await expect(page.locator('input[name="us_work_auth"][value="yes_auth"]')).toBeChecked();
    await expect(page.locator("#sponsorship")).toHaveValue("no");
    await expect(page.locator("#work_mode")).toHaveValue("hybrid");

    // Unseen open-ended question & checkbox group must be flagged yellow (needs_review)
    await expect(page.locator("#oss_project")).toHaveAttribute(
      "data-autofill-status",
      "needs_review"
    );
    await expect(page.locator("#oss_project")).toHaveClass(/jaa-field-review/);

    // Simulate human-in-the-loop review: fill unseen textarea + check checkbox + edit work mode
    await page
      .locator("#oss_project")
      .fill("Built a local-first RAG job application autofiller with sqlite-vec.");
    await page.locator('input[name="preferred_locations"][value="remote"]').check();

    // Simulate multi-step wizard Next click revealing Step 2 -> MutationObserver auto-fills Graduation Year
    await page.locator("#next_step_btn").click();
    await expect(page.locator("#grad_year")).toHaveValue("2021", { timeout: 5000 });

    // Submit form -> content script capture-phase listener posts corrections via service worker to /learn/batch
    await page.locator("#submit_btn").click();
    await expect(page.locator("#submit_status")).toHaveText("Submitted (Mock)");
    await expect
      .poll(async () => {
        const res = await fetch("http://127.0.0.1:8000/health");
        const data = await res.json();
        return data.memory_count;
      })
      .toBeGreaterThanOrEqual(2);

    // Reload the page and re-run autofill: learned answers should now populate via RAG Memory!
    await page.reload({ waitUntil: "load" });
    await triggerAutofill();

    await expect(page.locator("#oss_project")).toHaveValue(
      "Built a local-first RAG job application autofiller with sqlite-vec."
    );
    await expect(page.locator("#oss_project")).toHaveAttribute(
      "data-autofill-status",
      "rag_match"
    );
    await expect(page.locator("#oss_project")).toHaveClass(/jaa-field-confident/);
    await expect(page.locator('input[name="preferred_locations"][value="remote"]')).toBeChecked();

    // Also verify popup.html renders backend health cleanly
    const extId = serviceWorker.url().split("/")[2];
    const popupPage = await context.newPage();
    await popupPage.goto(`chrome-extension://${extId}/popup.html`);
    await expect(popupPage.locator("#backendStatus")).toContainText("Connected | Memory:");
  } finally {
    if (backendLogs.length > 0) {
      console.log("BACKEND LOGS:\n" + backendLogs.join(""));
    }
    await context?.close().catch(() => undefined);
    backendProc.kill("SIGTERM");
    await new Promise<void>((resolve) => staticServer.close(() => resolve()));
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
