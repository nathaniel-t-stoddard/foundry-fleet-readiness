// Capture README screenshots from a running stack (make up, then: pnpm screenshots).
// Uses the seeded demo world; run `make reset` first so no Action edits show.
import { mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const WEB = process.env.WEB_URL ?? "http://localhost:3101";
const OUT = fileURLToPath(new URL("../../docs/images/", import.meta.url)); // decodes spaces in the path
const ASSET = process.env.SCREENSHOT_ASSET ?? "MTV-5T-0051";

const shots = [
  { name: "dashboard", path: "/", ready: (p) => p.getByRole("heading", { name: "Readiness by depot" }) },
  { name: "asset-360", path: `/assets/${ASSET}`, ready: (p) => p.getByRole("heading", { name: ASSET }) },
  { name: "planner", path: "/planner", ready: (p) => p.getByText("Recommended transfers").first() },
  {
    name: "action-review",
    path: "/planner",
    ready: (p) => p.getByText("Recommended transfers").first(),
    act: async (p) => {
      await p.getByRole("button", { name: "Review" }).first().click();
      await p
        .getByRole("dialog")
        .getByText(/criteria|Checks/i)
        .first()
        .waitFor();
      await p.waitForTimeout(800); // debounced live validation
    },
  },
  { name: "pipeline", path: "/pipeline", ready: (p) => p.getByText("Succeeded").first() },
  { name: "ontology", path: "/ontology", ready: (p) => p.getByRole("heading", { name: /Ontology/ }).first() },
];

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch(process.env.CI ? {} : { channel: "chrome" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
await context.addInitScript(() => localStorage.setItem("fleet-readiness.persona", "planner"));
const page = await context.newPage();
for (const shot of shots) {
  await page.goto(WEB + shot.path);
  await shot.ready(page).waitFor({ timeout: 20_000 });
  await page.waitForLoadState("networkidle");
  if (shot.act) await shot.act(page);
  await page.screenshot({ path: `${OUT}${shot.name}.png` });
  console.log("saved", shot.name);
}
await browser.close();
