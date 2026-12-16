import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const PAGES = [
  "/p/1/hypotheses",
  "/p/1/script",
  "/p/1/interviews",
  "/p/1/board",
  "/p/1/verdict/2",
  "/p/1/decision",
  "/p/1/actions",
  "/p/1/report",
];

for (const route of PAGES) {
  test(`WCAG 2.2 AA axe check on ${route}`, async ({ page }) => {
    await page.goto(route);
    await expect(page.locator("h1")).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    const bad = results.violations.filter(
      (v) => v.impact === "serious" || v.impact === "critical"
    );
    expect(bad).toEqual([]);
  });
}
