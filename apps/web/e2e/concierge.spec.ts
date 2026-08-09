import { expect, test } from "@playwright/test";

test("shows the concierge request experience", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /海のそばで、\s*あなたの時間をほどく。/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "旅のしおり" })).not.toBeVisible();
  await page.getByRole("button", { name: "旅の相談をはじめる" }).click();
  await expect(page.getByRole("button", { name: "AIに旅を相談する" })).toBeEnabled();
  await expect(page.getByLabel("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。")).toBeFocused();
});