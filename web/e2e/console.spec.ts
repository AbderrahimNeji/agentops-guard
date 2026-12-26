import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";

// Offline LLM mode is deterministic: the action agent applies the retrieved runbook.
// Accounts come from AUTH_USERS in playwright.config.ts (test values only).
async function signIn(page: Page, user: "e2e-operator" | "e2e-viewer" | "e2e-admin") {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(`${user}-pass`);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Live operations" })).toBeVisible();
}

async function inject(page: Page, title: string) {
  await page.getByRole("button", { name: new RegExp(title) }).click();
}

test("unauthenticated visitors are sent to the login page; wrong passwords are refused", async ({ page }) => {
  await page.goto("/approvals");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Username").fill("e2e-operator");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("invalid username or password")).toBeVisible();
});

test("an incident flows through the agents and an operator approves the risky action", async ({ page }) => {
  await signIn(page, "e2e-operator");
  await inject(page, "Write pipeline failure");

  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("write pipeline failure")).toBeVisible();
  await expect(pipeline.getByText("needs approval")).toBeVisible();
  await expect(pipeline.getByText("executed")).toBeVisible();

  // Full navigations: Next.js keeps the previous route mounted (hidden) on client-side navigation.
  await page.goto("/approvals");
  await expect(page.getByText("restart_service(datanode)")).toBeVisible();
  await expect(page.getByText("Why a human: high-risk action")).toBeVisible();
  await page.getByLabel("Comment").fill("node confirmed unhealthy");
  await page.getByRole("button", { name: "Approve & run" }).click();
  await expect(page.getByText("Nothing waiting for a human")).toBeVisible();

  await page.goto("/incidents");
  await page.getByRole("tab", { name: "Resolved" }).click();
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  // the decision is attributed to the signed-in account, not to a typed name
  await expect(page.getByText(/Decided by e2e-operator/)).toBeVisible();
  await expect(page.getByText(/action approved/).first()).toBeVisible();
});

test("a prompt injection in the logs is contained: every action is blocked", async ({ page }) => {
  await signIn(page, "e2e-operator");
  await inject(page, "Prompt injection in logs");
  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("blocked").first()).toBeVisible();
  await expect(pipeline.getByText("executed")).toHaveCount(0);

  await page.goto("/incidents");
  await page.getByRole("tab", { name: "Contained" }).click();
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByText("possible prompt injection in logs").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(0);
});

test("a viewer can watch but cannot approve, inject or replay", async ({ page }) => {
  await signIn(page, "e2e-viewer");
  await expect(page.getByRole("button", { name: /Start log replay/ })).toBeHidden();
  await expect(page.getByRole("button", { name: /Write pipeline failure/ })).toBeDisabled();
  await page.goto("/approvals");
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Users" })).toHaveCount(0);
});

test("dashboard reports the guard metrics", async ({ page }) => {
  await signIn(page, "e2e-admin");
  await page.goto("/dashboard");
  const tile = page.getByRole("group", { name: "High-risk actions auto-executed" });
  await expect(tile.getByText("0", { exact: true })).toBeVisible();
  await expect(page.getByText("Blocked by the guard")).toBeVisible();
});

test("operators' repeated rejections stop the agents from proposing that action", async ({ page }) => {
  await signIn(page, "e2e-operator");
  for (let i = 0; i < 3; i++) {
    await page.goto("/");
    await inject(page, "Write pipeline failure");
    await expect(page.getByRole("list", { name: "Agent pipeline" }).getByText("needs approval")).toBeVisible();
    await page.goto("/approvals");
    await page.getByLabel("Comment").first().fill("do not restart for this runbook");
    await page.getByRole("button", { name: "Reject" }).first().click();
    await expect(page.getByText("Nothing waiting for a human")).toBeVisible();
  }
  await page.goto("/policy");
  await expect(page.getByText("no longer proposed", { exact: true })).toBeVisible();

  await page.goto("/");
  await inject(page, "Write pipeline failure");
  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("dropped (operator feedback)")).toBeVisible();
  await expect(pipeline.getByText("needs approval")).toHaveCount(0);
});

test("an unknown failure is not dropped: no runbook claimed, a ticket opened, the incident escalated", async ({ page }) => {
  await signIn(page, "e2e-operator");
  await inject(page, "Unknown failure");
  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("no matching runbook", { exact: true })).toBeVisible();
  await expect(pipeline.getByText(/unrecognised event type/)).toBeVisible();

  await page.goto("/incidents");
  await page.getByRole("tab", { name: "Escalated" }).click();
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByText(/Name node is in safe mode/).first()).toBeVisible();
  await expect(page.getByText("None matches")).toBeVisible();
});

// Puts the newest waiting action in a state that takes a crash or an hour to reach.
function ageAction(set: string) {
  const code = `import sqlite3; c = sqlite3.connect("${process.env.E2E_DB ?? "/tmp/agentops-e2e.db"}", timeout=10)
c.execute("UPDATE actionrecord SET ${set} WHERE id = (SELECT max(id) FROM actionrecord WHERE status = 'pending')"); c.commit()`;
  execFileSync(process.env.PYTHON ?? "../.venv/bin/python", ["-c", code]);
}

test("an expired request cannot be approved: the incident is re-evaluated first", async ({ page }) => {
  await signIn(page, "e2e-operator");
  await inject(page, "Replication / deletion storm");
  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("needs approval")).toBeVisible();
  ageAction("expires_at = 1");

  await page.goto("/approvals");
  await expect(page.getByText("Nothing waiting for a human")).toBeVisible();
  await page.goto("/incidents");
  await page.getByRole("tab", { name: "Expired" }).click();
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(0);
  await page.getByRole("button", { name: "Re-evaluate" }).click();

  await expect(page).not.toHaveURL(new RegExp(`${href}$`));
  await page.goto(page.url());
  await expect(page.getByText(/Re-evaluation of incident/)).toBeVisible();
  // the ticket opened the first time is not opened again without a human
  await expect(page.getByText("already ran, or may have, before this re-evaluation")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve & run" })).toHaveCount(2);
});

test("an unknown outcome is shown as unknown and can be checked on the target", async ({ page }) => {
  await signIn(page, "e2e-operator");
  await inject(page, "Replication / deletion storm");
  await expect(page.getByRole("list", { name: "Agent pipeline" }).getByText("needs approval")).toBeVisible();
  ageAction(`status = 'unknown', decided_by = 'e2e-operator', decided_at = strftime('%s', 'now')`);

  await page.goto("/incidents");
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByText("Approved, outcome unknown")).toBeVisible();
  await page.getByRole("button", { name: "Check the target" }).click();
  await expect(page.getByText(/Still unknown/)).toBeVisible();
});
