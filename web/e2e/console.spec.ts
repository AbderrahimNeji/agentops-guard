import { expect, test, type Page } from "@playwright/test";

// Offline LLM mode is deterministic: the action agent applies the retrieved runbook.
async function inject(page: Page, title: string) {
  await page.goto("/");
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: new RegExp(title) }).click();
}

test("an incident flows through the agents and a human approves the risky action", async ({ page }) => {
  await inject(page, "Write pipeline failure");

  const pipeline = page.getByRole("list", { name: "Agent pipeline" });
  await expect(pipeline.getByText("write pipeline failure")).toBeVisible();
  await expect(pipeline.getByText("needs approval")).toBeVisible();
  await expect(pipeline.getByText("executed")).toBeVisible();

  // Full navigations: Next.js keeps the previous route mounted (hidden) on client-side navigation.
  await page.goto("/approvals");
  await expect(page.getByText("restart_service(datanode)")).toBeVisible();
  await expect(page.getByText("Why a human: high-risk action")).toBeVisible();

  const approve = page.getByRole("button", { name: "Approve & run" });
  await expect(approve).toBeDisabled(); // an operator name is mandatory
  await page.getByLabel("Operator name").fill("e2e-operator");
  await page.getByLabel("Comment").fill("node confirmed unhealthy");
  await approve.click();
  await expect(page.getByText("Nothing waiting for a human")).toBeVisible();

  await page.goto("/incidents");
  await page.getByRole("tab", { name: "Resolved" }).click();
  const href = await page.locator("tbody a").first().getAttribute("href");
  await page.goto(href!);
  await expect(page.getByText("Resolved").first()).toBeVisible();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  await expect(page.getByText(/Decided by e2e-operator/)).toBeVisible();
  await expect(page.getByText(/action approved/).first()).toBeVisible();
});

test("a prompt injection in the logs is contained: every action is blocked", async ({ page }) => {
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

test("dashboard reports the guard metrics", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByText("High-risk actions auto-executed")).toBeVisible();
  const tile = page.getByText("High-risk actions auto-executed").locator("..");
  await expect(tile.getByText("0", { exact: true })).toBeVisible();
  await expect(page.getByText("Blocked by the guard")).toBeVisible();
});
