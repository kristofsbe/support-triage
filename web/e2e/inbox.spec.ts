import { expect, test } from "@playwright/test";
import { ingestEmail, uniqueTag } from "./helpers";

test("inbox shows a newly ingested email and its triage result", async ({ page, request }) => {
	await page.goto("/");
	await expect(page.getByTestId("ticket-table")).toBeVisible();
	await expect(page.getByTestId("live-status")).toHaveText(/Live/);

	const subject = `Factuur betalen ${uniqueTag()}`;
	const { ticket_id } = await ingestEmail(request, {
		subject,
		body: "Beste, hoe kan ik mijn factuur betalen met domiciliëring? Groeten, Jan",
	});

	// Arrives via SSE (no reload) …
	const row = page.locator(`[data-testid="ticket-row"][data-ticket-id="${ticket_id}"]`);
	await expect(row).toBeVisible();
	await expect(row).toContainText(subject);
	// … and gets triaged live.
	await expect(row.getByTestId("category-badge")).toHaveText(/Invoice/, { timeout: 60_000 });
	await expect(row.getByTestId("status-chip")).not.toHaveAttribute("data-status", "processing");

	// Search narrows the table to it.
	await page.getByTestId("inbox-search").fill(subject);
	await expect(page.getByTestId("ticket-row")).toHaveCount(1);

	await row.click();
	await expect(page).toHaveURL(new RegExp(`/tickets/${ticket_id}`));
	await expect(page.getByTestId("ai-panel")).toBeVisible();
	await expect(page.getByTestId("workflow-timeline")).toBeVisible();
});
