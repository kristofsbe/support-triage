import { describe, expect, it } from "vitest";
import {
	categoryLabel,
	hintLabel,
	nodeLabel,
	REASON_LABELS,
	reasonDescription,
	reasonLabel,
	routeLabel,
} from "./labels";

describe("reason codes", () => {
	it("maps every routing gate to a human label", () => {
		const gates = [
			"category_not_auto_sendable",
			"safety",
			"unknown_contact",
			"vulnerable_contact",
			"low_confidence",
			"needs_human",
			"not_enough_information",
			"promises_action",
			"validation_failed",
			"no_citations",
			"has_attachments",
			"repeat_contact",
			"promise_check_failed",
			"untrusted_model_output",
			"model_only_not_support",
		];
		for (const g of gates) {
			expect(REASON_LABELS[g], g).toBeDefined();
			expect(reasonDescription(g)).not.toBe("");
		}
		expect(reasonLabel("vulnerable_contact")).toBe("Vulnerable customer");
		expect(reasonLabel("untrusted_model_output")).toBe("Untrusted model output");
		expect(reasonLabel("model_only_not_support")).toBe("Model says not support");
	});
	it("humanizes unknown codes instead of failing", () => {
		expect(reasonLabel("some_new_gate")).toBe("Some new gate");
		expect(reasonDescription("some_new_gate")).toBe("");
	});
	it("labels routing hints", () => {
		expect(hintLabel("handoff_claim_intake")).toBe("Hand-off to claim intake");
		expect(hintLabel("safety_template_sent")).toBe("Safety template sent");
	});
});

describe("other labels", () => {
	it("labels categories, routes and nodes", () => {
		expect(categoryLabel("invoice_billing")).toBe("Invoice");
		expect(categoryLabel(null)).toBe("Unclassified");
		expect(routeLabel("auto_send")).toBe("Auto-send");
		expect(routeLabel(null)).toBe("—");
		expect(nodeLabel("draft_reply")).toBe("Draft reply (LLM)");
		expect(nodeLabel("mystery.node")).toBe("Mystery node");
	});
});
