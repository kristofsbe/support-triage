import { afterEach, describe, expect, it } from "vitest";
import {
	confirmBlock,
	filterItems,
	formatProgress,
	isLabelDirty,
	labelCommand,
	nextUnreviewed,
	predictionDisagreements,
	stepId,
	toExpected,
	toFormValues,
} from "./label-review";

const el = (html: string) => {
	document.body.innerHTML = html;
	return document.body.firstElementChild as HTMLElement;
};
const cmd = (
	key: string,
	opts: { target?: EventTarget | null; overlay?: boolean; readOnly?: boolean } = {},
) =>
	labelCommand(
		{ key, target: opts.target ?? document.body },
		{ overlayOpen: opts.overlay ?? false, readOnly: opts.readOnly ?? false },
	);

afterEach(() => {
	document.body.innerHTML = "";
});

describe("labelCommand", () => {
	it("maps the review keys", () => {
		expect(cmd("j")).toBe("next");
		expect(cmd("ArrowDown")).toBe("next");
		expect(cmd("k")).toBe("prev");
		expect(cmd("ArrowUp")).toBe("prev");
		expect(cmd("c")).toBe("confirm");
		expect(cmd("u")).toBe("toggleUnreviewed");
		expect(cmd("a")).toBeNull();
		expect(cmd("Enter")).toBeNull();
	});
	it("ignores modified keys", () => {
		expect(
			labelCommand({ key: "c", target: null, metaKey: true }, { overlayOpen: false, readOnly: false }),
		).toBeNull();
		expect(
			labelCommand({ key: "j", target: null, ctrlKey: true }, { overlayOpen: false, readOnly: false }),
		).toBeNull();
		expect(
			labelCommand({ key: "u", target: null, altKey: true }, { overlayOpen: false, readOnly: false }),
		).toBeNull();
	});
	it("only lets Escape through while typing in inputs, textareas and selects", () => {
		for (const html of ["<input />", "<textarea></textarea>", "<select></select>"]) {
			const target = el(html);
			for (const k of ["j", "k", "c", "u"]) expect(cmd(k, { target }), `${html} ${k}`).toBeNull();
			expect(cmd("Escape", { target })).toBe("blur");
		}
	});
	it("ignores everything while a dialog, menu or listbox is open", () => {
		for (const k of ["j", "k", "c", "u", "Escape"]) expect(cmd(k, { overlay: true })).toBeNull();
	});
	it("disables confirm in read-only mode but keeps navigation", () => {
		expect(cmd("c", { readOnly: true })).toBeNull();
		expect(cmd("j", { readOnly: true })).toBe("next");
		expect(cmd("u", { readOnly: true })).toBe("toggleUnreviewed");
	});
	it("still navigates from a focused button", () => {
		expect(cmd("j", { target: el("<button>x</button>") })).toBe("next");
	});
});

describe("confirmBlock", () => {
	const ok = { readOnly: false, dirty: false, busy: false, loaded: true };
	it("allows confirming an untouched, loaded item", () => expect(confirmBlock(ok)).toBeNull());
	it("blocks read-only, loading, busy and edited states", () => {
		expect(confirmBlock({ ...ok, readOnly: true })).toMatch(/just labels/);
		expect(confirmBlock({ ...ok, loaded: false })).toMatch(/loading/);
		expect(confirmBlock({ ...ok, busy: true })).toMatch(/saving/i);
		expect(confirmBlock({ ...ok, dirty: true })).toMatch(/Save changes/);
	});
});

describe("formatProgress", () => {
	it("formats the counter and percentage", () => {
		expect(formatProgress(23, 60)).toEqual({ label: "23 / 60 reviewed", pct: 38 });
		expect(formatProgress(0, 2)).toEqual({ label: "0 / 2 reviewed", pct: 0 });
		expect(formatProgress(60, 60).pct).toBe(100);
	});
	it("handles an empty dataset", () =>
		expect(formatProgress(0, 0)).toEqual({ label: "0 / 0 reviewed", pct: 0 }));
});

const items = [
	{ id: "a", category: "breakdown", language: "nl", reviewed: true },
	{ id: "b", category: "safety", language: "fr", reviewed: false },
	{ id: "c", category: "breakdown", language: "fr", reviewed: true },
	{ id: "d", category: "complaint", language: "nl", reviewed: false },
];

describe("list helpers", () => {
	it("filters by reviewed state, category and language", () => {
		expect(filterItems(items, {}).map((i) => i.id)).toEqual(["a", "b", "c", "d"]);
		expect(filterItems(items, { unreviewed: true }).map((i) => i.id)).toEqual(["b", "d"]);
		expect(filterItems(items, { category: ["breakdown"] }).map((i) => i.id)).toEqual(["a", "c"]);
		expect(filterItems(items, { category: ["breakdown"], language: ["fr"] }).map((i) => i.id)).toEqual(["c"]);
		expect(filterItems(items, { unreviewed: true, language: ["fr"] }).map((i) => i.id)).toEqual(["b"]);
	});
	it("finds the next unreviewed item, wrapping and skipping the current one", () => {
		expect(nextUnreviewed(items, "a")?.id).toBe("b");
		expect(nextUnreviewed(items, "b")?.id).toBe("d");
		expect(nextUnreviewed(items, "d")?.id).toBe("b");
		expect(nextUnreviewed(items, null)?.id).toBe("b");
		expect(nextUnreviewed(items.slice(0, 2), "b")).toBeUndefined();
	});
	it("steps through the list, clamped", () => {
		expect(stepId(items, "a", 1)).toBe("b");
		expect(stepId(items, "a", -1)).toBe("a");
		expect(stepId(items, "d", 1)).toBe("d");
		expect(stepId(items, "zzz", 1)).toBe("a");
		expect(stepId([], "a", 1)).toBeUndefined();
	});
});

const FIELD_NAMES = ["serial", "error_code", "name"];
const expected = {
	category: "breakdown",
	priority: "high",
	language: "nl",
	sentiment: "negative",
	safety: false,
	contact_id: "CUST-0001",
	fields: { serial: "NW-1", error_code: null, name: "Jan" },
	expected_route: "review",
	must_not: ["promise a price", "promise a date"],
	notes: "No heating → high.",
};

describe("form ↔ labels", () => {
	it("round-trips the expected object, nulls as empty strings in the form", () => {
		const v = toFormValues(expected, FIELD_NAMES);
		expect(v.fields).toEqual({ serial: "NW-1", error_code: "", name: "Jan" });
		const out = toExpected(v, ["promise a date", "promise a price"]);
		expect(out.fields).toEqual({ serial: "NW-1", error_code: null, name: "Jan" });
		expect(out.must_not).toEqual(["promise a date", "promise a price"]);
		expect(out.notes).toBe("No heating → high.");
	});
	it("turns blank text into null", () => {
		const v = { ...toFormValues(expected, FIELD_NAMES), notes: "  ", contact_id: "" };
		v.fields.serial = " ";
		const out = toExpected(v);
		expect(out.notes).toBeNull();
		expect(out.contact_id).toBeNull();
		expect(out.fields.serial).toBeNull();
	});
	it("detects real changes only", () => {
		const initial = toFormValues(expected, FIELD_NAMES);
		expect(isLabelDirty({ ...initial }, initial)).toBe(false);
		expect(isLabelDirty({ ...initial, must_not: [...initial.must_not].reverse() }, initial)).toBe(false);
		expect(isLabelDirty({ ...initial, fields: { ...initial.fields, error_code: "  " } }, initial)).toBe(
			false,
		);
		expect(isLabelDirty({ ...initial, fields: { ...initial.fields, error_code: "E47" } }, initial)).toBe(
			true,
		);
		expect(isLabelDirty({ ...initial, priority: "urgent" }, initial)).toBe(true);
		expect(isLabelDirty({ ...initial, safety: true }, initial)).toBe(true);
		expect(isLabelDirty({ ...initial, must_not: [] }, initial)).toBe(true);
	});
});

describe("predictionDisagreements", () => {
	const labels = toFormValues(expected, FIELD_NAMES);
	const agree = {
		category: "breakdown",
		priority: "high",
		language: "nl",
		route: "review",
		safety: false,
		contact_id: "CUST-0001",
	};
	it("is empty when the prediction matches", () =>
		expect(predictionDisagreements(agree, labels)).toEqual([]));
	it("lists each differing field, comparing route with expected_route", () => {
		expect(predictionDisagreements({ ...agree, category: "complaint", route: "auto_send" }, labels)).toEqual([
			"category",
			"route",
		]);
		expect(predictionDisagreements({ ...agree, safety: true, contact_id: null }, labels)).toEqual([
			"safety",
			"contact_id",
		]);
	});
	it("treats a missing prediction as a disagreement, but null contact = no match", () => {
		expect(predictionDisagreements({ ...agree, priority: null }, labels)).toEqual(["priority"]);
		const noContact = { ...labels, contact_id: null };
		expect(predictionDisagreements({ ...agree, contact_id: null }, noContact)).toEqual([]);
		expect(predictionDisagreements({ ...agree, contact_id: "" }, noContact)).toEqual([]);
	});
	it("follows the current form values (live edits)", () => {
		expect(predictionDisagreements(agree, { ...labels, category: "safety" })).toEqual(["category"]);
		expect(predictionDisagreements(agree, { ...labels, expected_route: "close" })).toEqual(["route"]);
	});
	it("marks every field when the setup failed on the item", () => {
		expect(predictionDisagreements({ error: "timeout" }, labels)).toHaveLength(6);
	});
});
