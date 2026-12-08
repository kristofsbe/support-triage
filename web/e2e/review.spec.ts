import { expect, test } from "@playwright/test";
import { ingestEmail, ticketStatus, uniqueTag } from "./helpers";

test("review approve flow: approve from the queue, ticket ends up sent", async ({ page, request }) => {
	const subject = `Geen verwarming ${uniqueTag()}`;
	const { ticket_id } = await ingestEmail(request, {
		subject,
		body: "Goedemorgen, onze warmtepomp geeft foutcode E47 en we hebben geen verwarming meer. Kan er iemand langskomen? Groeten, Jan",
	});
	// Breakdowns are never auto-sent: wait until the workflow parks it for review.
	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("awaiting_review");

	await page.goto("/review");
	await expect(page.getByTestId("shortcut-legend")).toBeVisible();
	const item = page.locator(`[data-testid="review-item"][data-ticket-id="${ticket_id}"]`);
	await expect(item).toBeVisible();
	await item.click();
	await expect(item).toHaveAttribute("data-selected", "true");
	await expect(page.getByTestId("review-preview")).toContainText(subject);
	await expect(page.getByTestId("reply-textarea")).not.toBeEmpty();

	await page.getByTestId("approve-button").click();
	await expect(item).toHaveCount(0);

	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("sent");
	await page.goto(`/tickets/${ticket_id}`);
	await expect(page.getByTestId("ticket-page")).toHaveAttribute("data-status", "sent");
	await expect(page.getByTestId("draft-editor")).toContainText("Reply sent");
	await expect(page.getByTestId("human-actions")).toContainText("Approve");
});

test("review keyboard shortcuts: j/k move, e focuses the editor", async ({ page, request }) => {
	for (const n of [1, 2]) {
		const { ticket_id } = await ingestEmail(request, {
			subject: `Storing ${n} ${uniqueTag()}`,
			body: "Hallo, de warmtepomp valt telkens uit met foutcode E47. Geen verwarming. Groeten, Jan",
		});
		await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("awaiting_review");
	}
	await page.goto("/review");
	const items = page.getByTestId("review-item");
	await expect(items.first()).toHaveAttribute("data-selected", "true");
	await page.keyboard.press("j");
	await expect(items.nth(1)).toHaveAttribute("data-selected", "true");
	await page.keyboard.press("k");
	await expect(items.first()).toHaveAttribute("data-selected", "true");
	await page.keyboard.press("e");
	await expect(page.getByTestId("reply-textarea")).toBeFocused();
});

test("ticket page: reassign priority, then reject", async ({ page, request }) => {
	const subject = `Klacht ${uniqueTag()}`;
	const { ticket_id } = await ingestEmail(request, {
		subject,
		body: "Goedemiddag, de warmtepomp geeft opnieuw foutcode E47 en we hebben geen verwarming. Groeten, Jan",
	});
	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("awaiting_review");

	await page.goto(`/tickets/${ticket_id}`);
	await expect(page.getByTestId("crm-card")).toBeVisible();
	await page.getByTestId("reassign-priority").click();
	await page.getByRole("option", { name: "Low" }).click();
	await expect(page.getByTestId("human-actions")).toContainText("Reassign");
	await expect(page.getByTestId("human-actions")).toContainText("Priority:");

	await page.getByTestId("reject-button").click();
	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).not.toBe("awaiting_review");
	await expect(page.getByTestId("ticket-page")).not.toHaveAttribute("data-status", "awaiting_review");
	await expect(page.getByTestId("human-actions")).toContainText("Reject");
});
