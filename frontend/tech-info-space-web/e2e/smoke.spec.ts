import { expect, test } from "@playwright/test";

test("login and registration pages render cleanly", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByText("Sign in to TechInfoSpace")).toBeVisible();

  await page.getByRole("link", { name: "Create one" }).click();
  await expect(page).toHaveURL(/\/register/);
  await expect(page.getByText("Create your account")).toBeVisible();
});
