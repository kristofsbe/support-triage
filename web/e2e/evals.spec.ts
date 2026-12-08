import { expect, test } from "@playwright/test";

test("evals page renders the empty state or the reports", async ({ page }) => {
	await page.goto("/evals");
	await expect(page.getByTestId("evals-empty").or(page.getByTestId("evals-page"))).toBeVisible();
	if (await page.getByTestId("evals-empty").isVisible()) {
		await expect(page.getByText("No eval runs yet")).toBeVisible();
		await expect(page.getByText("just eval-all")).toBeVisible();
	} else {
		await expect(page.getByTestId("comparison-table")).toBeVisible();
	}
});

test("navigation: sidebar links and header", async ({ page }) => {
	await page.goto("/");
	await expect(page.getByTestId("llm-mode")).toBeVisible();
	await page.getByRole("link", { name: "Knowledge base" }).click();
	await page.getByTestId("kb-search").fill("foutcode E12");
	await expect(page.getByTestId("kb-hit").first()).toBeVisible();
	await page.getByTestId("kb-hit").first().click();
	await expect(page.getByTestId("kb-sheet")).toBeVisible();
	await page.keyboard.press("Escape");
	await page.getByRole("link", { name: "Settings" }).click();
	await expect(page.getByTestId("threshold-input")).toBeVisible();
});
