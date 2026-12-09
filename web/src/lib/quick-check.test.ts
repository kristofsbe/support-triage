import { describe, expect, it } from "vitest";
import type { ExpectedLabels } from "#/api/types";
import {
	applyModels,
	disputeSide,
	mustNotWords,
	quickCommand,
	quickFields,
	routeWords,
	startIndex,
	withQuickFields,
} from "./quick-check";

const expected = {
	category: "breakdown",
	priority: "high",
	language: "nl",
	sentiment: "negative",
	safety: false,
	contact_id: "CUST-0001",
	fields: {},
	expected_route: "review",
	must_not: ["promise a date"],
	notes: "No heating in December → high.",
} as unknown as ExpectedLabels;

describe("quick check words", () => {
	it("says the route and must-not list in plain words", () => {
		expect(routeWords("auto_send")).toBe("Send automatically");
		expect(routeWords("review")).toBe("A person reviews the draft first");
		expect(routeWords("close")).toBe("Close, no reply");
		expect(mustNotWords(["promise a date", "offer a refund"])).toBe("promise a date, offer a refund");
		expect(mustNotWords([])).toBe("nothing specific");
	});
	it("renders both sides of a dispute", () => {
		const d = [
			{ field: "category" as const, models: "complaint", key: "breakdown" },
			{ field: "priority" as const, models: "normal", key: "high" },
		];
		expect(disputeSide(d, "models")).toBe("Complaint · Normal");
		expect(disputeSide(d, "key")).toBe("Breakdown · High");
		expect(disputeSide([{ field: "safety", models: true, key: false }], "models")).toBe("a safety issue");
	});
});

describe("quick check edits", () => {
	it("takes the models' values only for the disputed fields", () => {
		const out = applyModels(expected, [
			{ field: "route", models: "auto_send", key: "review" },
			{ field: "safety", models: true, key: false },
		]);
		expect(out.expected_route).toBe("auto_send");
		expect(out.safety).toBe(true);
		expect(out.category).toBe("breakdown");
		expect(out.contact_id).toBe("CUST-0001"); // everything else untouched
	});
	it("edits only the five judgment calls", () => {
		const q = quickFields(expected);
		expect(Object.keys(q).sort()).toEqual(["category", "expected_route", "must_not", "priority", "safety"]);
		const out = withQuickFields(expected, { ...q, priority: "urgent", must_not: [] });
		expect(out.priority).toBe("urgent");
		expect(out.must_not).toEqual([]);
		expect(out.notes).toBe(expected.notes);
	});
});

describe("quick check keys and resume", () => {
	const body = document.body;
	it("Enter confirms, arrows move, Esc leaves fix mode", () => {
		expect(quickCommand({ key: "Enter", target: body }, { overlayOpen: false, fixing: false })).toBe(
			"correct",
		);
		expect(quickCommand({ key: "ArrowRight", target: body }, { overlayOpen: false, fixing: false })).toBe(
			"next",
		);
		expect(quickCommand({ key: "ArrowLeft", target: body }, { overlayOpen: false, fixing: false })).toBe(
			"prev",
		);
		expect(quickCommand({ key: "Enter", target: body }, { overlayOpen: false, fixing: true })).toBeNull();
		expect(quickCommand({ key: "Escape", target: body }, { overlayOpen: false, fixing: true })).toBe(
			"cancel",
		);
		expect(quickCommand({ key: "Enter", target: body }, { overlayOpen: true, fixing: false })).toBeNull();
	});
	it("leaves Enter to a focused button and ignores typing", () => {
		const button = document.createElement("button");
		document.body.append(button);
		expect(quickCommand({ key: "Enter", target: button }, { overlayOpen: false, fixing: false })).toBeNull();
		const input = document.createElement("input");
		expect(
			quickCommand({ key: "ArrowRight", target: input }, { overlayOpen: false, fixing: false }),
		).toBeNull();
	});
	it("resumes at the requested item, else the first unreviewed one", () => {
		const ids = ["eval-004", "eval-005", "eval-001"];
		expect(startIndex(ids, new Set(["eval-004"]))).toBe(1);
		expect(startIndex(ids, new Set(["eval-004"]), "eval-001")).toBe(2);
		expect(startIndex(ids, new Set(ids))).toBe(0);
	});
});
