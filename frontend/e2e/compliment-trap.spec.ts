import { expect, test } from "@playwright/test";

test("compliment trap: blind call, reveal, steelman gate", async ({ page }) => {
  await page.goto("/p/1/verdict/2");
  await expect(page.getByTestId("agent-verdict")).toHaveCount(0); // nothing from the agent before the blind call
  await page.getByRole("radio", { name: "Supported" }).check();
  await page.getByRole("slider", { name: /confidence/i }).fill("80");
  await page.getByRole("button", { name: "Lock in my call" }).click();
  // The reveal waits on a real model call for the narrative, slower on a free hosted backend.
  await expect(page.getByTestId("agent-verdict")).toHaveText("Not enough evidence", {
    timeout: 90_000,
  });
  await expect(
    page.getByText(
      "2 of the 3 people cheering for H2 are friends or family — worth a second look."
    )
  ).toBeVisible();
  await page.getByRole("radio", { name: "Supported" }).last().check();
  await page.getByRole("button", { name: "Save final verdict" }).click();
  await expect(
    page.getByText("Answer the Steelman the No before marking this Supported")
  ).toBeVisible();
});
