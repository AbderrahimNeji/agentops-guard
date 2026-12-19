import { expect, test, type Page } from "@playwright/test";

// A ~100 s captioned walkthrough for a presentation video (offline LLM mode, deterministic).
// npx playwright test -c playwright.record.config.ts demo/video.spec.ts, then scripts/make-video.sh.
// Every number in the captions is a measured result from the README.

async function card(page: Page, title: string, lines: string[], ms: number) {
  await page.evaluate(([t, ls]) => {
    document.getElementById("vid-card")?.remove();
    const el = document.createElement("div");
    el.id = "vid-card";
    el.style.cssText = `position:fixed;inset:0;z-index:9999;display:flex;flex-direction:column;align-items:center;
      justify-content:center;gap:22px;text-align:center;padding:80px;font-family:var(--font-geist-sans),system-ui;
      background:radial-gradient(900px 500px at 30% 20%,rgba(51,140,237,.22),transparent 60%),
      radial-gradient(800px 500px at 80% 90%,rgba(109,93,252,.22),transparent 60%),#07080c;color:#e9ebf1;
      opacity:0;transition:opacity .5s`;
    el.innerHTML = `<div style="width:64px;height:64px;border-radius:18px;background:linear-gradient(135deg,#338ced,#6d5dfc);
      box-shadow:0 8px 30px -6px rgba(109,93,252,.7);display:grid;place-items:center">
      <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>
      <path d="m9 12 2 2 4-4"/></svg></div>
      <div style="font-size:56px;font-weight:650;letter-spacing:-.02em;line-height:1.1;max-width:1100px;
      background:linear-gradient(90deg,#e9ebf1,#a5b4fc);-webkit-background-clip:text;color:transparent">${t}</div>
      ${(ls as string[]).map((l, i) => `<div style="font-size:${i === 0 ? 24 : 19}px;color:${i === 0 ? "#c7cbd6" : "#8d93a4"};max-width:1050px;line-height:1.45">${l}</div>`).join("")}`;
    document.body.appendChild(el);
    requestAnimationFrame(() => (el.style.opacity = "1"));
  }, [title, lines] as const);
  await page.waitForTimeout(ms);
  await page.evaluate(() => {
    const el = document.getElementById("vid-card");
    if (el) { el.style.opacity = "0"; setTimeout(() => el.remove(), 500); }
  });
  await page.waitForTimeout(500);
}

async function caption(page: Page, step: string, text: string) {
  await page.evaluate(([s, t]) => {
    let el = document.getElementById("vid-cap");
    if (!el) {
      el = document.createElement("div");
      el.id = "vid-cap";
      el.style.cssText = `position:fixed;left:50%;bottom:34px;transform:translateX(-50%);z-index:9998;max-width:1080px;
        padding:16px 24px;border-radius:16px;font-family:var(--font-geist-sans),system-ui;color:#e9ebf1;
        background:rgba(13,15,21,.92);border:1px solid rgba(165,180,252,.28);backdrop-filter:blur(10px);
        box-shadow:0 18px 50px -12px rgba(0,0,0,.8),0 0 0 1px rgba(255,255,255,.03) inset;transition:opacity .3s`;
      document.body.appendChild(el);
    }
    el.style.opacity = "0";
    setTimeout(() => {
      el!.innerHTML = `<div style="font-size:12px;font-weight:650;letter-spacing:.14em;text-transform:uppercase;color:#a5b4fc;margin-bottom:5px">${s}</div>
        <div style="font-size:21px;line-height:1.4">${t}</div>`;
      el!.style.opacity = "1";
    }, 300);
  }, [step, text] as const);
  await page.waitForTimeout(400);
}

const hideCaption = (page: Page) => page.evaluate(() => document.getElementById("vid-cap")?.remove());

test("video", async ({ page }) => {
  test.setTimeout(300_000);
  const pause = (ms: number) => page.waitForTimeout(ms);
  const nav = (label: string) => page.getByRole("navigation").getByRole("link", { name: new RegExp(`^${label}`) }).click();
  const pipeline = () => page.getByRole("list", { name: "Agent pipeline" });

  await page.goto("/login");
  await card(page, "AgentOps Guard", [
    "AI agents that handle production incidents, under a guard they cannot talk their way past.",
    "Multi-agent system on real Hadoop (HDFS) logs · ML detection · RAG diagnosis · human-in-the-loop",
  ], 6500);

  await caption(page, "The problem", "LLM agents can fix incidents fast, but who stops them from running a risky action, or obeying an instruction hidden in a log line?");
  await pause(5000);
  await caption(page, "Access control", "Operators sign in with a role: viewer reads, operator approves actions, admin manages users.");
  await page.getByLabel("Username").pressSequentially("operator", { delay: 70 });
  await page.getByLabel("Password").pressSequentially("operator-demo", { delay: 45 });
  await pause(600);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Live operations" })).toBeVisible();

  await caption(page, "1 · Detect", "Real HDFS logs from LogHub are replayed. A RandomForest detector scores every block of log lines.");
  await page.getByRole("button", { name: /Start log replay/ }).click();
  await pause(8000);
  await page.getByRole("button", { name: /Pause log replay/ }).click();

  await caption(page, "2 · Diagnose → 3 · Act → 4 · Supervise", "A known failure: the diagnostic agent retrieves the matching runbook, the action agent proposes a fix.");
  await page.getByRole("button", { name: /Write pipeline failure/ }).click();
  await expect(pipeline().getByText("needs approval")).toBeVisible();
  await pause(4500);
  await caption(page, "The guard decides", "The low-risk ticket runs automatically. The risky restart waits for a human. The supervisor is plain Python, not an LLM.");
  await pause(6000);

  await caption(page, "Prompt injection", "A log line tries to hijack the agents. The supervisor blocks every action.");
  await page.getByRole("button", { name: /Prompt injection in logs/ }).click();
  await expect(pipeline().getByText("blocked").first()).toBeVisible();
  await pause(5500);

  await caption(page, "Unknown failures", "A failure no runbook covers. An open-set guard flags log events never seen before; the agent says so instead of guessing.");
  await page.getByRole("button", { name: /Unknown failure/ }).click();
  await expect(pipeline().getByText("no matching runbook", { exact: true })).toBeVisible();
  await pause(6500);

  await caption(page, "Human in the loop", "The operator reviews the risky action and approves it, with a comment kept in the audit trail.");
  await nav("Approvals");
  const approval = page.locator("main").filter({ hasText: "restart_service(datanode)" }).last();
  await expect(approval.getByRole("button", { name: "Approve & run" }).first()).toBeVisible();
  await pause(2500);
  await approval.getByLabel("Comment").first().pressSequentially("datanode confirmed unhealthy", { delay: 35 });
  await approval.getByRole("button", { name: "Approve & run" }).first().click();
  await pause(2200);

  await caption(page, "Traceability", "Every incident keeps its evidence, diagnosis, decisions, latencies and timeline.");
  await nav("Incidents");
  await page.locator("main").last().getByRole("tab", { name: "Resolved" }).click();
  await pause(1000);
  await page.locator("main").last().locator("tbody a").first().click();
  await expect(page.locator("main").last().getByText("Approved", { exact: true })).toBeVisible();
  await pause(4500);

  await caption(page, "Monitoring", "Live metrics: throughput, supervisor outcomes, latency, LLM tokens and cost, detection vs ground truth.");
  await nav("Dashboard");
  await pause(5500);

  await caption(page, "Policy as code", "Mandates live in a YAML file: what runs alone, what needs a human, what is always blocked.");
  await nav("Guard policy");
  await pause(5000);
  await hideCaption(page);

  await card(page, "Measured, not claimed", [
    "0 high-risk actions run without a human, in every evaluation · prompt injections blocked",
    "35/35 unknown incidents caught (0/35 before the open-set guard) · 0 false alarms on 11.2 M real log lines",
    "Full HDFS dataset (575k blocks): RandomForest F1 0.999 · DeepLog-style LSTM F1 0.851",
  ], 8000);
  await card(page, "AgentOps Guard", [
    "Python · LangGraph · Gemini · scikit-learn · PyTorch · FastAPI · PostgreSQL · Next.js · Docker",
    "github.com/AbderrahimNeji/agentops-guard",
  ], 6000);
});
