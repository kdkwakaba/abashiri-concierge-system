import { expect, test } from "@playwright/test";

test("shows the concierge request experience", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "今日の網走を、無理なく巡る。" })).toBeVisible();
  await expect(page.getByRole("button", { name: "提案を作る" })).toBeEnabled();
});