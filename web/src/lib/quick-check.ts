/** Quick check: the five judgment calls of an eval label in plain words (pure; unit-tested). */

import type { ExpectedLabels } from "#/api/types";
import { categoryLabel, PRIORITY_META } from "./labels";
import { isInteractive, isTyping, type KeyLike } from "./review-shortcuts";

export type DisputeField = "category" | "priority" | "safety" | "route";
export interface Dispute {
	field: DisputeField;
	models?: string | boolean | null;
	key?: string | boolean | null;
}

export const ROUTE_WORDS: Record<string, string> = {
	auto_send: "Send automatically",
	review: "A person reviews the draft first",
	close: "Close, no reply",
};

export const routeWords = (r: string | null | undefined) => (r ? (ROUTE_WORDS[r] ?? r) : "—");
export const priorityWords = (p: string | null | undefined) => (p ? (PRIORITY_META[p]?.label ?? p) : "—");
export const safetyWords = (s: boolean | null | undefined) => (s ? "Yes" : "No");

/** "promise a date, offer a refund" or a calm "nothing specific". */
export const mustNotWords = (list: readonly string[] | null | undefined) =>
	list?.length ? list.join(", ") : "nothing specific";

/** One value of a disputed field in words ("Breakdown", "High", "safety issue", "Send automatically"). */
export function valueWords(field: DisputeField, v: string | boolean | null | undefined): string {
	switch (field) {
		case "category":
			return categoryLabel(v as string | null);
		case "priority":
			return priorityWords(v as string | null);
		case "safety":
			return v ? "a safety issue" : "no safety issue";
		case "route":
			return routeWords(v as string | null);
	}
}

/** "Repair request · Normal" for the models' side or the answer key's side of the disputes. */
export const disputeSide = (disputes: readonly Dispute[], side: "models" | "key") =>
	disputes.map((d) => valueWords(d.field, d[side])).join(" · ");

/** The answer key with the models' values for the disputed fields (the "Models are right" choice). */
export function applyModels(expected: ExpectedLabels, disputes: readonly Dispute[]): ExpectedLabels {
	const out: ExpectedLabels = { ...expected };
	for (const d of disputes) {
		if (d.field === "category") out.category = d.models as ExpectedLabels["category"];
		if (d.field === "priority") out.priority = d.models as ExpectedLabels["priority"];
		if (d.field === "safety") out.safety = Boolean(d.models);
		if (d.field === "route") out.expected_route = d.models as ExpectedLabels["expected_route"];
	}
	return out;
}

/** The five things a person judges; everything else in the label is checked automatically. */
export type QuickFields = Pick<
	ExpectedLabels,
	"category" | "priority" | "safety" | "expected_route" | "must_not"
>;

export const quickFields = (e: ExpectedLabels): QuickFields => ({
	category: e.category,
	priority: e.priority,
	safety: e.safety,
	expected_route: e.expected_route,
	must_not: [...(e.must_not ?? [])],
});

export const withQuickFields = (e: ExpectedLabels, q: QuickFields): ExpectedLabels => ({ ...e, ...q });

export type QuickCommand = "correct" | "next" | "prev" | "cancel";

/** Enter = all correct, ←/→ = previous/next, Esc = leave "Fix something". Nothing while typing or in a dialog. */
export function quickCommand(
	e: KeyLike,
	opts: { overlayOpen: boolean; fixing: boolean },
): QuickCommand | null {
	if (e.metaKey || e.ctrlKey || e.altKey || opts.overlayOpen) return null;
	if (e.key === "Escape") return opts.fixing ? "cancel" : null;
	if (isTyping(e.target)) return null;
	switch (e.key) {
		case "Enter":
			// a focused button or link handles Enter itself (no double confirm)
			return opts.fixing || isInteractive(e.target) ? null : "correct";
		case "ArrowRight":
			return opts.fixing ? null : "next";
		case "ArrowLeft":
			return opts.fixing ? null : "prev";
		default:
			return null;
	}
}

/** Where to start: the requested item, else the first unreviewed one in queue order, else the first. */
export function startIndex(
	ids: readonly string[],
	reviewed: ReadonlySet<string>,
	requested?: string,
): number {
	if (requested) {
		const i = ids.indexOf(requested);
		if (i >= 0) return i;
	}
	const i = ids.findIndex((id) => !reviewed.has(id));
	return Math.max(i, 0);
}
