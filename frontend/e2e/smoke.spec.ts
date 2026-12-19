import { expect, type Page, test } from "@playwright/test";

// Read-only walk through the main flows against a running, seeded stack. Actions are opened and
// validated, never applied, so the suite can run repeatedly against the same data.

async function persona(page: Page, label: string) {
  await page.getByLabel("Demo persona").selectOption({ label });
}

test("readiness dashboard shows the fleet and every depot", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("mission capable", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Readiness by depot" })).toBeVisible();
  const rows = page.locator("table").first().locator("tbody tr");
  await expect(rows).toHaveCount(6);
  await expect(page.getByRole("button", { name: /mission capable$/ }).first()).toBeVisible();
});

test("asset 360 explains the score and opens an action with live checks", async ({ page }) => {
  await page.goto("/");
  await persona(page, "Maintenance planner");
  await page.goto("/assets?status=NMCS&sort=weight");
  const first = page.locator("tbody tr").first().getByRole("link");
  const assetId = (await first.textContent())?.trim() ?? "";
  await first.click();
  await expect(page.getByRole("heading", { name: assetId })).toBeVisible();
  await expect(page.getByText(/Readiness score .*: status base 25/)).toBeAttached();
  await page.getByRole("button", { name: "Create work order" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Submission checks")).toBeVisible();
  await expect(dialog.getByText("You have permission to submit this action")).toBeVisible();
  await expect(dialog.getByRole("button", { name: /Create work order/ })).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("planner compares the optimizer with the greedy baseline", async ({ page }) => {
  await page.goto("/planner");
  await expect(page.getByText("Optimized plan (mixed-integer program)")).toBeVisible();
  await expect(page.getByText(/Greedy baseline/)).toBeVisible();
  await page.getByRole("button", { name: "72 h" }).click();
  await expect(page.getByText("Difference at 72 h")).toBeVisible();
});

test("read-only analysts cannot apply actions", async ({ page }) => {
  await page.goto("/planner");
  await persona(page, "Readiness analyst (read only)");
  await expect(page.getByText("Switch to the maintenance planner persona to apply transfers.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Apply all/ })).toHaveCount(0);
  await persona(page, "Maintenance planner");
});

test("copilot drawer offers suggested questions", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Copilot", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Try asking")).toBeVisible();
});

test("pipeline shows the latest build and lineage", async ({ page }) => {
  await page.goto("/pipeline");
  await expect(page.getByText("Succeeded")).toBeVisible();
  await expect(page.getByRole("img", { name: "Dataset lineage" })).toBeVisible();
});
