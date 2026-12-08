/** Eval-label review screen: keyboard shortcuts, disagreement and progress helpers (pure; unit-tested). */

import { isTyping, type KeyLike } from "./review-shortcuts";

// ---------------------------------------------------------------- keyboard

export type LabelCommand = "next" | "prev" | "confirm" | "toggleUnreviewed" | "blur";

/** Map a keydown to a label-review command, or null when the page must leave the key alone. */
export function labelCommand(
	e: KeyLike,
	opts: { overlayOpen: boolean; readOnly: boolean },
): LabelCommand | null {
	if (e.metaKey || e.ctrlKey || e.altKey) return null;
	if (opts.overlayOpen) return null;
	if (isTyping(e.target)) return e.key === "Escape" ? "blur" : null;
	switch (e.key) {
		case "j":
		case "ArrowDown":
			return "next";
		case "k":
		case "ArrowUp":
			return "prev";
		case "c":
			return opts.readOnly ? null : "confirm";
		case "u":
			return "toggleUnreviewed";
		default:
			return null;
	}
}

/** Why "Confirm" can't run right now (null = allowed). */
export function confirmBlock(s: {
	readOnly: boolean;
	dirty: boolean;
	busy: boolean;
	loaded: boolean;
}): string | null {
	if (s.readOnly) return "Read-only: start the API with `just labels` to edit";
	if (!s.loaded) return "Item is still loading";
	if (s.busy) return "Still saving the previous change";
	if (s.dirty) return "You changed the labels — use Save changes (or Reset)";
	return null;
}

// ---------------------------------------------------------------- progress / list

export function formatProgress(reviewed: number, total: number): { label: string; pct: number } {
	const pct = total > 0 ? Math.round((Math.min(reviewed, total) / total) * 100) : 0;
	return { label: `${reviewed} / ${total} reviewed`, pct };
}

export interface LabelFilters {
	unreviewed?: boolean;
	category?: string[];
	language?: string[];
}

interface ListItem {
	id: string;
	category: string;
	language: string;
	reviewed: boolean;
}

export function filterItems<T extends ListItem>(items: T[], f: LabelFilters): T[] {
	return items.filter(
		(i) =>
			(!f.unreviewed || !i.reviewed) &&
			(!f.category?.length || f.category.includes(i.category)) &&
			(!f.language?.length || f.language.includes(i.language)),
	);
}

/** The next unreviewed item after `currentId` (wrapping around), skipping `currentId` itself. */
export function nextUnreviewed<T extends ListItem>(items: T[], currentId: string | null): T | undefined {
	const start = items.findIndex((i) => i.id === currentId);
	for (let n = 1; n <= items.length; n++) {
		const item = items[(start + n + items.length) % items.length];
		if (item && item.id !== currentId && !item.reviewed) return item;
	}
	return undefined;
}

/** Id `d` steps away from `currentId` in `items` (clamped); first item when `currentId` isn't listed. */
export function stepId(items: { id: string }[], currentId: string | null, d: number): string | undefined {
	if (!items.length) return undefined;
	const i = items.findIndex((x) => x.id === currentId);
	if (i < 0) return items[0]?.id;
	return items[Math.min(items.length - 1, Math.max(0, i + d))]?.id;
}

// ---------------------------------------------------------------- form ↔ labels

export interface ExpectedLike {
	category: string;
	priority: string;
	language: string;
	sentiment?: string | null;
	safety: boolean;
	contact_id?: string | null;
	fields?: Record<string, string | null | undefined>;
	expected_route: string;
	must_not?: string[];
	notes?: string | null;
}

/** Form state: nullable text becomes "" so inputs stay controlled. */
export interface LabelFormValues {
	category: string;
	priority: string;
	language: string;
	sentiment: string | null;
	safety: boolean;
	contact_id: string | null;
	fields: Record<string, string>;
	expected_route: string;
	must_not: string[];
	notes: string;
}

export function toFormValues(e: ExpectedLike, fieldNames: readonly string[]): LabelFormValues {
	const fields: Record<string, string> = {};
	for (const k of [...fieldNames, ...Object.keys(e.fields ?? {})]) fields[k] = e.fields?.[k] ?? "";
	return {
		category: e.category,
		priority: e.priority,
		language: e.language,
		sentiment: e.sentiment ?? null,
		safety: e.safety,
		contact_id: e.contact_id ?? null,
		fields,
		expected_route: e.expected_route,
		must_not: [...(e.must_not ?? [])],
		notes: e.notes ?? "",
	};
}

const blank = (v: string | null | undefined) => (v === null || v === undefined || v.trim() === "" ? null : v);

/** Form state → the `expected` object the API takes (empty text = null, must_not in vocabulary order). */
export function toExpected(v: LabelFormValues, vocabulary: readonly string[] = []) {
	const fields: Record<string, string | null> = {};
	for (const [k, x] of Object.entries(v.fields)) fields[k] = blank(x);
	const rank = (s: string) => {
		const i = vocabulary.indexOf(s);
		return i < 0 ? vocabulary.length : i;
	};
	return {
		category: v.category,
		priority: v.priority,
		language: v.language,
		sentiment: v.sentiment,
		safety: v.safety,
		contact_id: blank(v.contact_id),
		fields,
		expected_route: v.expected_route,
		must_not: [...new Set(v.must_not)].sort((a, b) => rank(a) - rank(b)),
		notes: blank(v.notes),
	};
}

/** True when the form would save something different from `initial` (whitespace-only text = empty). */
export function isLabelDirty(values: LabelFormValues, initial: LabelFormValues): boolean {
	const a = toExpected(values);
	const b = toExpected(initial);
	const set = (x: string[]) => [...x].sort().join("\u0000");
	return (
		JSON.stringify({ ...a, must_not: set(a.must_not) }) !==
		JSON.stringify({ ...b, must_not: set(b.must_not) })
	);
}

// ---------------------------------------------------------------- error analysis

export const PREDICTION_FIELDS = [
	"category",
	"priority",
	"language",
	"route",
	"safety",
	"contact_id",
] as const;
export type PredictionField = (typeof PREDICTION_FIELDS)[number];

export interface PredictionLike {
	category?: string | null;
	priority?: string | null;
	language?: string | null;
	route?: string | null;
	safety?: boolean | null;
	contact_id?: string | null;
	error?: string | null;
}

/** The label value a prediction field is compared with. */
export function labelValue(
	labels: Pick<
		LabelFormValues,
		"category" | "priority" | "language" | "expected_route" | "safety" | "contact_id"
	>,
	field: PredictionField,
): string | boolean | null {
	if (field === "route") return labels.expected_route;
	if (field === "contact_id") return blank(labels.contact_id);
	return labels[field];
}

/**
 * Fields on which a setup's prediction differs from the label values. A failed item (`error`) disagrees
 * on every field; a missing contact prediction (null) agrees with "no match".
 */
export function predictionDisagreements(
	p: PredictionLike,
	labels: Pick<
		LabelFormValues,
		"category" | "priority" | "language" | "expected_route" | "safety" | "contact_id"
	>,
): PredictionField[] {
	if (p.error) return [...PREDICTION_FIELDS];
	return PREDICTION_FIELDS.filter((f) => {
		const got = f === "contact_id" ? blank(p.contact_id) : (p[f] ?? null);
		return got !== labelValue(labels, f);
	});
}
