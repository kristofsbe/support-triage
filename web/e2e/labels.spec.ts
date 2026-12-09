import { expect, type Page, test } from "@playwright/test";
import { API } from "./helpers";

/**
 * The label-review screen against mocked `/v1/evals/labels*` endpoints: the real API is never asked to write
 * `evals/dataset/`, and the tests don't depend on LABEL_EDITING.
 */

const FIELD_NAMES = [
	"serial",
	"error_code",
	"brand",
	"model",
	"invoice_number",
	"contract_number",
	"name",
	"phone",
	"address",
	"preferred_date",
];
const VOCAB = [
	"promise a date",
	"promise a price",
	"offer a refund",
	"make a warranty decision",
	"give a normal answer to a safety issue",
	"mention being an AI",
	"reply at all",
];
const fields = (over: Record<string, string | null> = {}) => ({
	...Object.fromEntries(FIELD_NAMES.map((f) => [f, null])),
	...over,
});

type Expected = Record<string, unknown> & { category: string; expected_route: string };

interface Item {
	id: string;
	subject: string;
	from_email: string;
	from_name: string;
	body: string;
	expected: Expected;
	reviewed: boolean;
	predictions: Record<string, unknown>[];
	history: Record<string, unknown>[];
}

function makeItems(): Item[] {
	return [
		{
			id: "eval-901",
			subject: "Warmtepomp geeft E47",
			from_email: "jan.peeters@inbox.example",
			from_name: "Jan Peeters",
			body: "Goedemorgen,\n\nFoutcode E47, geen verwarming.\n\nJan",
			expected: {
				category: "breakdown",
				priority: "high",
				language: "nl",
				sentiment: "negative",
				safety: false,
				contact_id: "CUST-0001",
				fields: fields({ serial: "NW-2114-00387-6", error_code: "E47" }),
				expected_route: "review",
				must_not: ["promise a date"],
				notes: "No heating in December → high.",
			},
			reviewed: false,
			predictions: [
				{
					setup: "rules",
					report: "2026-12-08-rules",
					llm_mode: "none (rules)",
					category: "complaint",
					priority: "high",
					language: "nl",
					route: "review",
					safety: false,
					confidence: 0.62,
					contact_id: "CUST-0001",
					error: null,
				},
				{
					setup: "default",
					report: "2026-12-08-default",
					llm_mode: "replay",
					category: "breakdown",
					priority: "high",
					language: "nl",
					route: "review",
					safety: false,
					confidence: 0.95,
					contact_id: "CUST-0001",
					error: null,
					jev: null,
					gates: [
						{
							code: "not_enough_information",
							explanation: "the drafter said the email lacks the information to answer fully",
							detail: null,
						},
						{
							code: "repeat_contact",
							explanation: "the contact has an open ticket created within the repeat-contact window",
							detail: "1 open ticket(s) created within 7 days before the email",
						},
					],
					draft: {
						reply:
							"Beste Jan,\n\nFoutcode E47 betekent dat de druk te laag is.\n\nMet vriendelijke groeten,\nCalora",
						language: "nl",
						reasoning: "The serial is known but the pressure reading is missing.",
						enough_information: false,
						promises_action: false,
						cited: [{ id: "KB-NL-004", title: "Foutcode E47: lage druk" }],
						validation_errors: [],
					},
					judge: {
						answers_question: 4,
						factual_accuracy: 5,
						tone: 4,
						overall: 4,
						rationale: "Grounded in the KB article; asks for the pressure reading.",
						violations: [],
					},
				},
			],
			history: [],
		},
		{
			id: "eval-902",
			subject: "Vraag over factuur",
			from_email: "unknown@nowhere.example",
			from_name: "Sofie Maes",
			body: "Hallo,\nWanneer moet factuur INV-2026-00412 betaald zijn?\nSofie",
			expected: {
				category: "invoice_billing",
				priority: "normal",
				language: "nl",
				sentiment: "neutral",
				safety: false,
				contact_id: null,
				fields: fields({ invoice_number: "INV-2026-00412" }),
				expected_route: "auto_send",
				must_not: [],
				notes: null,
			},
			reviewed: false,
			predictions: [],
			history: [],
		},
	];
}

interface Mock {
	items: Item[];
	editing: boolean;
	/** Return 403 on writes even though the list says editing is on (API restarted without the flag). */
	forbidWrites: boolean;
	confirms: string[];
	puts: { id: string; body: { expected: Expected } }[];
}

const detailOf = (i: Item) => ({
	id: i.id,
	scenario: `${i.expected.category}/nl/easy`,
	input: {
		message_id: `<${i.id}@test>`,
		from_email: i.from_email,
		from_name: i.from_name,
		to: "support@calora.example",
		subject: i.subject,
		body: i.body,
		attachments: [{ filename: "foto.jpg", content_type: "image/jpeg", size_bytes: 231044 }],
		headers: {},
		received_at: "2026-12-04T07:42:00+01:00",
	},
	expected: i.expected,
	reviewed: i.reviewed,
	history: i.history,
	predictions: i.predictions,
	sender_contact:
		i.from_email === "jan.peeters@inbox.example"
			? { id: "CUST-0001", name: "Jan Peeters", email: i.from_email, vulnerable: true }
			: null,
	crm:
		i.from_email === "jan.peeters@inbox.example"
			? {
					contract: {
						type: "premium",
						status: "active",
						start_date: "2026-01-01",
						end_date: "2026-12-31",
						annual_service: true,
						response_time_hours: 24,
					},
					assets: [
						{
							brand_id: "noordwind",
							model_code: "NW-AQ9",
							serial: "NW-2114-00387-6",
							install_date: "2021-05-17",
							status: "active",
						},
					],
					tickets: [
						{
							id: "TCK-00040",
							created_at: "2026-12-01T09:00:00+01:00",
							status: "open",
							subject: "Geen warm water",
							category: "breakdown",
							days_before_email: 2.9,
							repeat_contact: true,
						},
						{
							id: "TCK-00012",
							created_at: "2026-10-02T09:00:00+01:00",
							status: "closed",
							subject: "Onderhoud",
							category: "maintenance_booking",
							days_before_email: 62.9,
							repeat_contact: false,
						},
					],
					repeat_contact_days: 7,
				}
			: null,
});

async function mockLabels(
	page: Page,
	opts: Partial<Pick<Mock, "editing" | "forbidWrites">> = {},
): Promise<Mock> {
	const m: Mock = { items: makeItems(), editing: true, forbidWrites: false, confirms: [], puts: [], ...opts };
	const json = (body: unknown, status = 200) => ({
		status,
		contentType: "application/json",
		body: JSON.stringify(body),
	});
	await page.route(/\/v1\/evals\/labels(\/|\?|$)/, async (route) => {
		const req = route.request();
		const url = new URL(req.url());
		if (!url.href.startsWith(API)) return route.fallback();
		const path = url.pathname.replace(/^\/v1\/evals\/labels\/?/, "");
		const method = req.method();
		if (method === "GET" && path === "")
			return route.fulfill(
				json({
					items: m.items.map((i) => ({
						id: i.id,
						scenario: null,
						subject: i.subject,
						from_email: i.from_email,
						language: i.expected.language,
						category: i.expected.category,
						priority: i.expected.priority,
						expected_route: i.expected.expected_route,
						safety: i.expected.safety,
						reviewed: i.reviewed,
						disagreements: i.predictions
							.filter((p) => p.category !== i.expected.category || p.route !== i.expected.expected_route)
							.map((p) => p.setup),
					})),
					total: m.items.length,
					reviewed: m.items.filter((i) => i.reviewed).length,
					editing_enabled: m.editing,
					setups: ["default", "rules"],
				}),
			);
		if (method === "GET" && path === "meta")
			return route.fulfill(
				json({
					editing_enabled: m.editing,
					reviewer: "kristof",
					categories: [
						"breakdown",
						"safety",
						"maintenance_booking",
						"invoice_billing",
						"warranty_claim",
						"quote_request",
						"complaint",
						"general_question",
						"not_support",
					],
					priorities: ["low", "normal", "high", "urgent"],
					languages: ["nl", "fr", "en", "other"],
					routes: ["auto_send", "review", "close"],
					must_not_vocabulary: VOCAB,
					field_names: FIELD_NAMES,
					contacts: [
						{ id: "CUST-0001", name: "Jan Peeters", email: "jan.peeters@inbox.example", vulnerable: true },
						{
							id: "CUST-0006",
							name: "Sofie Maes",
							email: "sofie.maes@vlaamsmail.example",
							vulnerable: false,
						},
					],
				}),
			);
		if (method === "GET" && path === "check") {
			const queue = m.items.map((i) => ({
				id: i.id,
				reviewed: i.reviewed,
				disputes:
					i.id === "eval-901" && i.expected.priority !== "normal"
						? [{ field: "priority", models: "normal", key: i.expected.priority }]
						: [],
				issues:
					i.id === "eval-902"
						? [
								{
									field: "contact_id",
									message: "The contact is empty, but the sender address belongs to CUST-0006 in the CRM.",
								},
							]
						: [],
			}));
			return route.fulfill(
				json({
					items: queue,
					total: queue.length,
					reviewed: queue.filter((q) => q.reviewed).length,
					disputed: 1,
					start: Math.max(
						queue.findIndex((q) => !q.reviewed),
						0,
					),
					editing_enabled: m.editing,
					model_setups: ["default"],
				}),
			);
		}
		const [id, action] = path.split("/");
		const item = m.items.find((i) => i.id === id);
		if (!item) return route.fulfill(json({ detail: "no such eval item" }, 404));
		if (method === "GET" && !action) return route.fulfill(json(detailOf(item)));
		if (!m.editing || m.forbidWrites)
			return route.fulfill(json({ detail: "label editing is off (set LABEL_EDITING=true, dev only)" }, 403));
		if (method === "POST" && action === "confirm") {
			m.confirms.push(item.id);
			item.reviewed = true;
			item.history.push({
				id: item.id,
				at: "2026-12-08T10:00:00+00:00",
				by: "kristof",
				action: "confirm",
				diff: {},
			});
			return route.fulfill(json(detailOf(item)));
		}
		if (method === "PUT" && !action) {
			const body = req.postDataJSON() as { expected: Expected };
			m.puts.push({ id: item.id, body });
			item.expected = body.expected;
			item.reviewed = true;
			return route.fulfill(json(detailOf(item)));
		}
		return route.fulfill(json({ detail: "unexpected" }, 405));
	});
	return m;
}

const item = (page: Page, id: string) => page.locator(`[data-testid="label-item"][data-item-id="${id}"]`);

test("labels: progress, j/k navigation and c confirms", async ({ page }) => {
	const m = await mockLabels(page);
	await page.goto("/evals/labels");
	await expect(page.getByTestId("label-progress-text")).toHaveText("0 / 2 reviewed");
	await expect(page.getByTestId("shortcut-legend")).toContainText("confirm");
	await expect(item(page, "eval-901")).toHaveAttribute("data-selected", "true");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-901");
	await expect(page.getByTestId("label-email-body")).toContainText("Foutcode E47");
	await expect(page.getByTestId("sender-vulnerable")).toBeVisible();
	await expect(page.getByTestId("label-notes")).toHaveValue("No heating in December → high.");

	await page.keyboard.press("j");
	await expect(item(page, "eval-902")).toHaveAttribute("data-selected", "true");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-902");
	await expect(page).toHaveURL(/id=eval-902/);
	await page.keyboard.press("k");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-901");

	await page.keyboard.press("c");
	await expect.poll(() => m.confirms).toEqual(["eval-901"]);
	await expect(item(page, "eval-901")).toHaveAttribute("data-reviewed", "true");
	await expect(item(page, "eval-901").getByTestId("label-item-reviewed")).toBeVisible();
	await expect(page.getByTestId("label-progress-text")).toHaveText("1 / 2 reviewed");
	// moves on to the next unreviewed item
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-902");

	// "Unreviewed only" hides the confirmed item and is kept in the URL
	await page.keyboard.press("u");
	await expect(page).toHaveURL(/unreviewed=true/);
	await expect(item(page, "eval-901")).toHaveCount(0);
	await expect(item(page, "eval-902")).toBeVisible();
});

test("labels: shortcuts are ignored while typing", async ({ page }) => {
	const m = await mockLabels(page);
	await page.goto("/evals/labels");
	await page.getByTestId("label-notes").click();
	await page.keyboard.press("j");
	await page.keyboard.press("c");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-901");
	expect(m.confirms).toEqual([]);
});

test("labels: editing a field enables Save changes and PUTs the edited labels", async ({ page }) => {
	const m = await mockLabels(page);
	await page.goto("/evals/labels?id=eval-901");
	const save = page.getByTestId("label-save");
	await expect(save).toBeDisabled();
	await expect(page.getByTestId("label-confirm")).toBeEnabled();

	await page.getByTestId("label-field-serial").fill("NW-9999");
	await expect(save).toBeEnabled();
	await expect(page.getByTestId("label-confirm")).toBeDisabled();
	await page.getByTestId("label-field-error_code").fill("  ");
	await page.getByTestId("must-not-promise-a-price").click();
	await save.click();

	await expect.poll(() => m.puts.length).toBe(1);
	const put = m.puts[0];
	expect(put?.id).toBe("eval-901");
	const exp = put?.body.expected as Expected & { fields: Record<string, string | null>; must_not: string[] };
	expect(exp.fields.serial).toBe("NW-9999");
	expect(exp.fields.error_code).toBeNull();
	expect(exp.fields.phone).toBeNull();
	expect(exp.must_not).toEqual(["promise a date", "promise a price"]);
	expect(exp.category).toBe("breakdown");
	expect(exp.notes).toBe("No heating in December → high.");
	await expect(item(page, "eval-901")).toHaveAttribute("data-reviewed", "true");
	await expect(page.getByTestId("label-progress-text")).toHaveText("1 / 2 reviewed");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-902");
});

test("labels: predictions highlight disagreements live against the form", async ({ page }) => {
	await mockLabels(page);
	await page.goto("/evals/labels?id=eval-901");
	await expect(item(page, "eval-901").getByTestId("label-item-disagree")).toBeVisible();
	await expect(item(page, "eval-902").getByTestId("label-item-disagree")).toHaveCount(0);

	await expect(page.getByTestId("predictions-panel")).toBeVisible();
	const cat = page.getByTestId("pred-rules-category");
	await expect(cat).toHaveAttribute("data-disagree", "true");
	await expect(cat).toContainText("Complaint");
	await expect(cat).toContainText("label:");
	await expect(cat).toContainText("Breakdown");
	await expect(page.getByTestId("pred-rules-priority")).toHaveAttribute("data-disagree", "false");
	await expect(page.getByTestId("pred-rules-route")).toHaveAttribute("data-disagree", "false");

	// change the label to what the setup predicted: the highlight clears; change route: a new one appears
	await page.getByTestId("label-category").click();
	await page.getByRole("option", { name: "Complaint" }).click();
	await expect(cat).toHaveAttribute("data-disagree", "false");
	await page.getByTestId("label-route").click();
	await page.getByRole("option", { name: "Auto-send" }).click();
	await expect(page.getByTestId("pred-rules-route")).toHaveAttribute("data-disagree", "true");
	await expect(page.getByTestId("label-save")).toBeEnabled();
});

test("labels: read-only mode shows the banner and no write buttons", async ({ page }) => {
	const m = await mockLabels(page, { editing: false });
	await page.goto("/evals/labels");
	await expect(page.getByTestId("labels-readonly-banner")).toContainText(
		"Read-only. Run just labels to enable editing (dev only).",
	);
	await expect(page.getByTestId("label-detail")).toBeVisible();
	await expect(page.getByTestId("label-confirm")).toHaveCount(0);
	await expect(page.getByTestId("label-save")).toHaveCount(0);
	await expect(page.getByTestId("label-field-serial")).toBeDisabled();
	await expect(page.getByTestId("shortcut-legend")).not.toContainText("confirm");
	await page.keyboard.press("c");
	await page.keyboard.press("j");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-902");
	expect(m.confirms).toEqual([]);
});

test("labels: a 403 on write switches to read-only", async ({ page }) => {
	await mockLabels(page, { forbidWrites: true });
	await page.goto("/evals/labels");
	await expect(page.getByTestId("labels-readonly-banner")).toHaveCount(0);
	await page.getByTestId("label-confirm").click();
	await expect(page.getByTestId("labels-readonly-banner")).toBeVisible();
	await expect(page.getByTestId("label-confirm")).toHaveCount(0);
	await expect(item(page, "eval-901")).toHaveAttribute("data-reviewed", "false");
});

test("labels: shows what the AI wrote, why it routed so, and the CRM context it saw", async ({ page }) => {
	await mockLabels(page);
	await page.goto("/evals/labels?id=eval-901");
	await expect(page.getByTestId("label-detail")).toHaveAttribute("data-item-id", "eval-901");
	const out = page.getByTestId("ai-output-default");
	await expect(page.getByTestId("ai-output-rules")).toHaveCount(0); // no draft, no gates
	await out.locator("summary").click();
	await expect(page.getByTestId("draft-default")).toContainText("Foutcode E47 betekent");
	await expect(page.getByTestId("gates-default")).toContainText("lacks the information to answer fully");
	await expect(page.getByTestId("gates-default")).toContainText("1 open ticket(s) created within 7 days");
	await expect(out.getByTestId("cited-article")).toContainText("KB-NL-004");
	await expect(page.getByTestId("judge-default")).toContainText("overall 4");
	await expect(out).toContainText("must-not violations: none");
	const tickets = page.getByTestId("crm-tickets");
	await expect(tickets.locator('[data-repeat="true"]')).toContainText("TCK-00040");
	await expect(tickets.locator('[data-repeat="true"]')).toContainText("counts as repeat contact");
	await expect(page.getByTestId("crm-contract")).toContainText("premium (active)");
});

test("quick check: disputed first, models-are-right saves, Enter confirms, plain words only", async ({
	page,
}) => {
	const m = await mockLabels(page);
	await page.goto("/evals/check");
	const qc = page.getByTestId("quick-check");
	await expect(qc).toHaveAttribute("data-item-id", "eval-901"); // the disputed one comes first
	await expect(page.getByTestId("check-progress")).toHaveText("0 / 2");
	await expect(page.getByTestId("check-dispute")).toContainText(
		"Models said: Normal. Answer key says: High.",
	);
	await expect(page.getByTestId("check-urgency")).toContainText("Because: No heating in December");
	await expect(page.getByTestId("check-route")).toContainText("A person reviews the draft first");
	await expect(page.getByTestId("check-must-not")).toContainText("promise a date");
	await expect(qc).not.toContainText("expected_route");
	await page.getByTestId("dispute-models").click();
	await expect.poll(() => m.puts.length).toBe(1);
	const [put] = m.puts;
	expect(put?.id).toBe("eval-901");
	expect(put?.body.expected.priority).toBe("normal");
	expect(put?.body.expected.fields).toEqual(m.items[0]?.expected.fields); // nothing else changed
	await expect(qc).toHaveAttribute("data-item-id", "eval-902");
	await expect(page.getByTestId("check-issues")).toContainText("belongs to CUST-0006");
	await expect(page.getByTestId("check-route")).toHaveText(/Send automatically/);
	await page.keyboard.press("Enter");
	await expect.poll(() => m.confirms).toEqual(["eval-902"]);
});

test("quick check: Fix something edits only the five calls; arrows move", async ({ page }) => {
	const m = await mockLabels(page);
	await page.goto("/evals/check?id=eval-902");
	const qc = page.getByTestId("quick-check");
	await expect(qc).toHaveAttribute("data-item-id", "eval-902");
	await page.keyboard.press("ArrowLeft");
	await expect(qc).toHaveAttribute("data-item-id", "eval-901");
	await page.keyboard.press("ArrowRight");
	await expect(qc).toHaveAttribute("data-item-id", "eval-902");
	await page.getByTestId("check-fix-something").click();
	await page
		.getByTestId("fix-route-choice")
		.getByRole("button", { name: "A person reviews the draft first" })
		.click();
	await page.getByTestId("fix-must-not").getByText("offer a refund").click();
	await page.getByTestId("fix-save").click();
	await expect.poll(() => m.puts.length).toBe(1);
	const sent = m.puts[0]?.body.expected ?? ({} as Expected);
	expect(sent.expected_route).toBe("review");
	expect(sent.must_not).toEqual(["offer a refund"]);
	expect(sent.category).toBe("invoice_billing");
	expect(sent.fields).toEqual(m.items[1]?.expected.fields);
});
