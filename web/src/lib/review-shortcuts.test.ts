import { afterEach, describe, expect, it } from "vitest";
import { decisionBlock, isInteractive, overlayOpen, reviewCommand } from "./review-shortcuts";

const el = (html: string) => {
	document.body.innerHTML = html;
	return document.body.firstElementChild as HTMLElement;
};
const cmd = (key: string, target: EventTarget | null = document.body, overlay = false, mods = {}) =>
	reviewCommand({ key, target, ...mods }, { overlayOpen: overlay });

afterEach(() => {
	document.body.innerHTML = "";
});

describe("reviewCommand", () => {
	it("maps the queue keys", () => {
		expect(cmd("j")).toBe("next");
		expect(cmd("ArrowDown")).toBe("next");
		expect(cmd("k")).toBe("prev");
		expect(cmd("a")).toBe("approve");
		expect(cmd("r")).toBe("reject");
		expect(cmd("e")).toBe("edit");
		expect(cmd("Enter")).toBe("open");
		expect(cmd("x")).toBeNull();
	});
	it("ignores modified keys", () => {
		expect(cmd("a", document.body, false, { metaKey: true })).toBeNull();
		expect(cmd("r", document.body, false, { ctrlKey: true })).toBeNull();
	});
	it("only lets Escape through while typing", () => {
		const ta = el("<textarea></textarea>");
		expect(cmd("a", ta)).toBeNull();
		expect(cmd("Enter", ta)).toBeNull();
		expect(cmd("Escape", ta)).toBe("blur");
		expect(cmd("j", el("<input />"))).toBeNull();
	});
	it("does not hijack Enter on buttons, links and summaries", () => {
		expect(cmd("Enter", el("<button>x</button>"))).toBeNull();
		expect(cmd("Enter", el('<a href="/x"><span id="s">x</span></a>').querySelector("span"))).toBeNull();
		expect(cmd("Enter", el("<details><summary>x</summary></details>").querySelector("summary"))).toBeNull();
		expect(cmd("Enter", el('<div role="button" tabindex="0">x</div>'))).toBeNull();
		// other keys still work from a focused button (e.g. a queue item)
		expect(cmd("j", el("<button>x</button>"))).toBe("next");
	});
	it("ignores everything while an overlay is open", () => {
		for (const k of ["j", "k", "a", "r", "e", "Enter"]) expect(cmd(k, document.body, true)).toBeNull();
	});
});

describe("overlayOpen / isInteractive", () => {
	it("detects open dialogs, menus and listboxes", () => {
		el("<main></main>");
		expect(overlayOpen()).toBe(false);
		for (const role of ["dialog", "menu", "listbox"]) {
			el(`<div role="${role}"></div>`);
			expect(overlayOpen(), role).toBe(true);
		}
	});
	it("treats plain elements as non-interactive", () => {
		expect(isInteractive(el("<div>x</div>"))).toBe(false);
		expect(isInteractive(null)).toBe(false);
	});
});

describe("decisionBlock", () => {
	const ok = { status: "awaiting_review", draft_reply: "Hello" };
	it("allows approving an untouched draft", () => {
		expect(decisionBlock("approve", ok)).toBeNull();
		expect(decisionBlock("reject", ok)).toBeNull();
	});
	it("blocks approve when the draft was edited", () => {
		expect(decisionBlock("approve", ok, { edited: true })).toMatch(/Edit & send/);
		expect(decisionBlock("reject", ok, { edited: true })).toBeNull();
	});
	it("blocks approve without a draft", () => {
		expect(decisionBlock("approve", { status: "escalated", draft_reply: null })).toMatch(/No AI draft/);
		expect(decisionBlock("reject", { status: "escalated", draft_reply: null })).toBeNull();
	});
	it("blocks decisions on failed, non-reviewable or unloaded tickets", () => {
		expect(decisionBlock("approve", { status: "failed", draft_reply: "x" })).toMatch(/retry/);
		expect(decisionBlock("reject", { status: "failed" })).toMatch(/retry/);
		expect(decisionBlock("approve", { status: "sent", draft_reply: "x" })).not.toBeNull();
		expect(decisionBlock("reject", undefined)).not.toBeNull();
	});
});
