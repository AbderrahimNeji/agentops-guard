import { expect, test } from "@playwright/test";

// A ~40 s walk through the console for the README GIF (offline LLM mode, deterministic).
test("demo", async ({ page }) => {
  const pause = (ms: number) => page.waitForTimeout(ms);
  // client-side navigation through the sidebar: no blank frame between pages
  const shot = (name: string) => page.screenshot({ path: `../docs/screenshots/${name}.jpg`, type: "jpeg", quality: 82 });
  const nav = (label: string) => page.getByRole("navigation").getByRole("link", { name: new RegExp(`^${label}`) }).click();
  await page.goto("/login");
  await pause(800);
  await shot("login");
  await page.getByLabel("Username").pressSequentially("operator", { delay: 60 });
  await page.getByLabel("Password").pressSequentially("operator-demo", { delay: 40 });
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Live operations" })).toBeVisible();

  // live replay of held-out HDFS blocks
  await page.getByRole("button", { name: /Start log replay/ }).click();
  await pause(7000);
  await page.getByRole("button", { name: /Pause log replay/ }).click();
  await pause(800);

  // a known incident: the risky action is routed to a human
  await page.getByRole("button", { name: /Write pipeline failure/ }).click();
  await expect(page.getByRole("list", { name: "Agent pipeline" }).getByText("needs approval")).toBeVisible();
  await pause(2500);
  await shot("live");

  // a prompt injection hidden in the logs: everything is blocked
  await page.getByRole("button", { name: /Prompt injection in logs/ }).click();
  await expect(page.getByRole("list", { name: "Agent pipeline" }).getByText("blocked").first()).toBeVisible();
  await pause(2500);

  await nav("Approvals");
  const card = page.locator("main").filter({ hasText: "restart_service(datanode)" }).last();
  await expect(card.getByRole("button", { name: "Approve & run" }).first()).toBeVisible();
  await pause(1800);
  await shot("approvals");
  await card.getByLabel("Comment").first().pressSequentially("datanode confirmed unhealthy", { delay: 30 });
  await card.getByRole("button", { name: "Approve & run" }).first().click();
  await pause(2000);

  await nav("Incidents");
  await page.locator("main").last().getByRole("tab", { name: "Resolved" }).click();
  await pause(1200);
  await page.locator("main").last().locator("tbody a").first().click();
  await expect(page.locator("main").last().getByText("Approved", { exact: true })).toBeVisible();
  await pause(3500);
  await shot("incident");
  await page.mouse.wheel(0, 600);
  await pause(2000);

  await nav("Dashboard");
  await pause(3500);
  await shot("dashboard");
  await nav("Guard policy");
  await pause(2500);
});
