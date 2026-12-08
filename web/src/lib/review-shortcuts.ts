/** Review-queue keyboard shortcuts as pure functions (unit-tested). */

export type ReviewCommand = "next" | "prev" | "approve" | "reject" | "edit" | "open" | "blur";

const TYPING_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT"]);
const INTERACTIVE =
	'button, a[href], summary, select, [role="button"], [role="link"], [role="checkbox"], [role="tab"]';
/** Open Radix overlays (Sheet/Dialog/Popover, DropdownMenu, Select). */
const OVERLAY = '[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]';

export function isTyping(el: EventTarget | null): boolean {
	const e = el as HTMLElement | null;
	return !!e && typeof e.tagName === "string" && (TYPING_TAGS.has(e.tagName) || e.isContentEditable);
}

/** Focus sits on (or inside) an element that handles Enter itself. */
export function isInteractive(el: EventTarget | null): boolean {
	const e = el as HTMLElement | null;
	return !!e && typeof e.closest === "function" && e.closest(INTERACTIVE) !== null;
}

export function overlayOpen(root: ParentNode = document): boolean {
	return root.querySelector(OVERLAY) !== null;
}

export interface KeyLike {
	key: string;
	target: EventTarget | null;
	metaKey?: boolean;
	ctrlKey?: boolean;
	altKey?: boolean;
}

/** Map a keydown to a review command, or null when the page must leave the key alone. */
export function reviewCommand(e: KeyLike, opts: { overlayOpen: boolean }): ReviewCommand | null {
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
		case "a":
			return "approve";
		case "r":
			return "reject";
		case "e":
			return "edit";
		case "Enter":
			return isInteractive(e.target) ? null : "open";
		default:
			return null;
	}
}

export const REVIEWABLE = new Set(["awaiting_review", "escalated"]);

/** Why a decision can't be taken right now (null = allowed). */
export function decisionBlock(
	action: "approve" | "reject",
	t: { status: string; draft_reply?: string | null } | undefined,
	opts: { edited?: boolean } = {},
): string | null {
	if (!t) return "Ticket is still loading";
	if (t.status === "failed") return "Triage failed — retry it first";
	if (!REVIEWABLE.has(t.status)) return "This ticket is not waiting for review";
	if (action === "reject") return null;
	if (!t.draft_reply) return "No AI draft to approve — write a reply and use Edit & send";
	if (opts.edited) return "You edited the draft — use Edit & send (or revert to the AI draft)";
	return null;
}
