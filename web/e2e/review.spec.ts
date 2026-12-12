import { expect, test } from "@playwright/test";
import { demoSubject, ingestRecordedEmail, ticketStatus } from "./helpers";

test("review approve flow: approve from the queue, ticket ends up sent", async ({ page, request }) => {
	// demo-01: an E47 breakdown (recorded); breakdowns always go to review
	const subject = demoSubject("demo-01");
	const { ticket_id } = await ingestRecordedEmail(request, "demo-01");
	// Breakdowns are never auto-sent: wait until the workflow parks it for review.
	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("awaiting_review");

	await page.goto("/review");
	await expect(page.getByTestId("shortcut-legend")).toBeVisible();
	const item = page.locator(`[data-testid="review-item"][data-ticket-id="${ticket_id}"]`);
	await expect(item).toBeVisible();
	await item.click();
	await expect(item).toHaveAttribute("data-selected", "true");
	await expect(page.getByTestId("review-preview")).toContainText(subject);
	const editor = page.getByTestId("reply-textarea");
	await expect(editor).not.toBeEmpty();
	await editor.fill("");
	await editor.press("Escape");
	await expect(page.getByTestId("approve-button")).toBeDisabled();
	await expect(page.getByTestId("edit-send-button")).toBeDisabled();
	await page.keyboard.press("a");
	await expect(page.getByText(/You edited the draft/)).toBeVisible();
	await page.getByRole("button", { name: "Revert to AI draft" }).click();

	await page.getByTestId("approve-button").click();
	await expect(item).toHaveCount(0);

	await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("sent");
	await page.goto(`/tickets/${ticket_id}`);
	await expect(page.getByTestId("ticket-page")).toHaveAttribute("data-status", "sent");
	await expect(page.getByTestId("draft-editor")).toContainText("Reply sent");
	await expect(page.getByTestId("human-actions")).toContainText("Approve");
});

test("review keyboard shortcuts: j/k move, e focuses the editor", async ({ page, request }) => {
	const ids: string[] = [];
	for (const demoId of ["demo-01", "demo-03"]) {
		const { ticket_id } = await ingestRecordedEmail(request, demoId);
		await expect.poll(() => ticketStatus(request, ticket_id), { timeout: 60_000 }).toBe("awaiting_review");
		ids.push(ticket_id);
	}
	await page.goto("/review");
	const items = page.getByTestId("review-item");
	const mine = page.locator(`[data-testid="review-item"][data-ticket-id="${ids[0]}"]`);
	await mine.click();
	await expect(mine).toHaveAttribute("data-selected", "true");
	// move away and back, in whichever direction has a neighbour (the queue may hold other tickets)
	const order = await items.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.ticketId));
	const [away, back] = order.indexOf(ids[0]) > 0 ? ["k", "j"] : ["j", "k"];
	await page.keyboard.press(away);
	await expect(mine).toHaveAttribute("data-selected", "false");
	await page.keyboard.press(back);
	await expect(mine).toHaveAttribute("data-selected", "true");
	await page.keyboard.press("e");
	await expect(page.getByTestId("reply-textarea")).toBeFocused();
});

test("ticket page: reassign priority, then reject", async ({ page, request }) => {
	const { ticket_id } = await ingestRecordedEmail(request, "demo-01");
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
