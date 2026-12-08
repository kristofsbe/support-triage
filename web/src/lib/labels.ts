/** Human-readable labels and colour tokens for backend codes (pure; unit-tested). */

export const humanize = (code: string): string => {
	const s = code.replace(/[_.-]+/g, " ").trim();
	return s.charAt(0).toUpperCase() + s.slice(1);
};

/** Routing gate reason codes (backend `app/domain/decide.py::Reason`) plus priority-rule reasons. */
export const REASON_LABELS: Record<string, { label: string; description: string }> = {
	category_not_auto_sendable: {
		label: "Category needs review",
		description: "This category is not on the auto-send list.",
	},
	safety: { label: "Safety", description: "Safety signal detected (rules or model); never auto-sent." },
	unknown_contact: { label: "Unknown contact", description: "Sender not matched to a CRM contact." },
	vulnerable_contact: {
		label: "Vulnerable customer",
		description: "CRM flags this customer as vulnerable; a human replies.",
	},
	low_confidence: { label: "Low confidence", description: "Model confidence below the auto-send threshold." },
	needs_human: { label: "Model asked for a human", description: "The classifier flagged needs_human." },
	not_enough_information: {
		label: "Missing information",
		description: "Not enough information to answer without follow-up.",
	},
	promises_action: {
		label: "Promises an action",
		description: "The draft commits to an action (visit, refund…) that needs a human.",
	},
	validation_failed: { label: "Draft failed validation", description: "Reply validators did not pass." },
	no_citations: { label: "No KB citation", description: "The draft cites no knowledge-base article." },
	has_attachments: { label: "Has attachments", description: "Attachments are reviewed by a human." },
	repeat_contact: { label: "Repeat contact", description: "Customer has another open ticket recently." },
	promise_check_failed: {
		label: "Promise check failed",
		description: "Second-pass check found an unsupported promise in the draft.",
	},
	untrusted_model_output: {
		label: "Untrusted model output",
		description:
			"Produced by the heuristic fake LLM or synthetic fixtures outside demo mode; never auto-sent.",
	},
	model_only_not_support: {
		label: "Model says not support",
		description:
			"Only the model judged this not a support email (known sender or low confidence); a human confirms before closing.",
	},
	safety_urgent: { label: "Safety → urgent", description: "Safety issues are always urgent." },
	vulnerable_breakdown_urgent: {
		label: "Vulnerable + breakdown → urgent",
		description: "Breakdown for a vulnerable customer is bumped to urgent.",
	},
	winter_no_heating_high: {
		label: "Winter, no heating → high",
		description: "No heating in the heating season is bumped to high.",
	},
};

export const HINT_LABELS: Record<string, { label: string; description: string }> = {
	handoff_claim_intake: {
		label: "Hand-off to claim intake",
		description: "Warranty claim: forward to the claim-intake service.",
	},
	safety_template_sent: {
		label: "Safety template sent",
		description: "The fixed safety instructions were emailed immediately.",
	},
};

export const reasonLabel = (code: string) => REASON_LABELS[code]?.label ?? humanize(code);
export const reasonDescription = (code: string) => REASON_LABELS[code]?.description ?? "";
export const hintLabel = (code: string) => HINT_LABELS[code]?.label ?? humanize(code);
export const hintDescription = (code: string) => HINT_LABELS[code]?.description ?? "";

/** Category → label + Tailwind classes (badge background/text/dot). */
export const CATEGORY_META: Record<string, { label: string; className: string; dot: string }> = {
	breakdown: {
		label: "Breakdown",
		className: "bg-orange-500/12 text-orange-700 dark:text-orange-300 ring-orange-500/25",
		dot: "bg-orange-500",
	},
	safety: {
		label: "Safety",
		className: "bg-red-500/12 text-red-700 dark:text-red-300 ring-red-500/30",
		dot: "bg-red-500",
	},
	maintenance_booking: {
		label: "Maintenance",
		className: "bg-sky-500/12 text-sky-700 dark:text-sky-300 ring-sky-500/25",
		dot: "bg-sky-500",
	},
	invoice_billing: {
		label: "Invoice",
		className: "bg-violet-500/12 text-violet-700 dark:text-violet-300 ring-violet-500/25",
		dot: "bg-violet-500",
	},
	warranty_claim: {
		label: "Warranty",
		className: "bg-amber-500/14 text-amber-800 dark:text-amber-300 ring-amber-500/30",
		dot: "bg-amber-500",
	},
	quote_request: {
		label: "Quote",
		className: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 ring-emerald-500/25",
		dot: "bg-emerald-500",
	},
	complaint: {
		label: "Complaint",
		className: "bg-rose-500/12 text-rose-700 dark:text-rose-300 ring-rose-500/25",
		dot: "bg-rose-500",
	},
	general_question: {
		label: "Question",
		className: "bg-teal-500/12 text-teal-700 dark:text-teal-300 ring-teal-500/25",
		dot: "bg-teal-500",
	},
	not_support: {
		label: "Not support",
		className: "bg-zinc-500/12 text-zinc-600 dark:text-zinc-400 ring-zinc-500/25",
		dot: "bg-zinc-400",
	},
};

export const categoryLabel = (c: string | null | undefined) =>
	c ? (CATEGORY_META[c]?.label ?? humanize(c)) : "Unclassified";

export const STATUS_META: Record<string, { label: string; className: string; dot: string }> = {
	processing: {
		label: "Processing",
		className: "text-sky-700 dark:text-sky-300 bg-sky-500/10",
		dot: "bg-sky-500 animate-pulse-dot",
	},
	auto_sent: {
		label: "Auto-sent",
		className: "text-emerald-700 dark:text-emerald-300 bg-emerald-500/10",
		dot: "bg-emerald-500",
	},
	awaiting_review: {
		label: "Awaiting review",
		className: "text-amber-800 dark:text-amber-300 bg-amber-500/12",
		dot: "bg-amber-500",
	},
	escalated: {
		label: "Escalated",
		className: "text-red-700 dark:text-red-300 bg-red-500/10",
		dot: "bg-red-500",
	},
	sent: {
		label: "Sent",
		className: "text-emerald-700 dark:text-emerald-300 bg-emerald-500/10",
		dot: "bg-emerald-600",
	},
	closed: { label: "Closed", className: "text-muted-foreground bg-muted", dot: "bg-zinc-400" },
	failed: {
		label: "Failed",
		className: "text-red-700 dark:text-red-300 bg-red-500/10",
		dot: "bg-red-600",
	},
};

export const statusLabel = (s: string) => STATUS_META[s]?.label ?? humanize(s);

export const PRIORITY_META: Record<string, { label: string; bars: number; className: string }> = {
	urgent: { label: "Urgent", bars: 4, className: "text-red-600 dark:text-red-400" },
	high: { label: "High", bars: 3, className: "text-orange-600 dark:text-orange-400" },
	normal: { label: "Normal", bars: 2, className: "text-foreground/70" },
	low: { label: "Low", bars: 1, className: "text-muted-foreground" },
};

export const LANGUAGE_META: Record<string, { label: string; name: string }> = {
	nl: { label: "NL", name: "Dutch" },
	fr: { label: "FR", name: "French" },
	en: { label: "EN", name: "English" },
	de: { label: "DE", name: "German" },
};

export const ROUTE_LABELS: Record<string, string> = {
	auto_send: "Auto-send",
	review: "Human review",
	close: "Close (no reply)",
	safety: "Safety escalation",
};

export const routeLabel = (r: string | null | undefined) => (r ? (ROUTE_LABELS[r] ?? humanize(r)) : "—");

/** Workflow node names (backend `app/workflows/triage`). */
export const NODE_LABELS: Record<string, string> = {
	guard: "Guard (loops, bounces)",
	normalise: "Normalise text",
	safety_rules: "Safety rules",
	crm_lookup: "CRM lookup",
	classify: "Classify (LLM)",
	triage_router: "Triage router",
	close: "Close",
	safety_template: "Safety template",
	escalate: "Escalate",
	retrieve: "KB retrieval",
	draft_reply: "Draft reply (LLM)",
	decide: "Decide route",
	review: "Human review",
	crm_write: "CRM write",
	send_reply: "Send reply",
};

export const nodeLabel = (n: string) => NODE_LABELS[n] ?? humanize(n);

export const SETUP_LABELS: Record<string, string> = {
	default: "Haiku classify + Sonnet reply",
	sonnet: "Sonnet only",
	haiku: "Haiku only",
	"openrouter-openai": "OpenRouter · OpenAI",
	"openrouter-gemini": "OpenRouter · Gemini",
	rules: "Rules baseline (no LLM)",
};
