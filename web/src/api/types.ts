import type { components } from "./schema";

type S = components["schemas"];

export type TicketSummary = S["TicketSummary"];
export type TicketDetail = S["TicketDetail"];
export type TicketList = S["TicketList"];
export type StepOut = S["StepOut"];
export type AiCallOut = S["AiCallOut"];
export type HumanActionOut = S["HumanActionOut"];
export type OutboundOut = S["OutboundOut"];
export type DecisionRequest = S["DecisionRequest"];
export type KbArticleSummary = S["KbArticleSummary"];
export type KbArticleOut = S["KbArticleOut"];
export type KbHit = S["KbHit"];
export type MetricsOut = S["MetricsOut"];
export type SettingsOut = S["SettingsOut"];
export type SettingsUpdate = S["SettingsUpdate"];
export type EvalReportSummary = S["EvalReportSummary"];
export type MeResponse = S["MeResponse"];
export type Category = S["Category"];
export type Priority = S["Priority"];
export type LabelList = S["LabelList"];
export type LabelSummary = S["LabelSummary"];
export type LabelDetail = S["LabelDetail"];
export type LabelMeta = S["LabelMeta"];
export type ExpectedLabels = S["ExpectedLabels"];
export type LabelPrediction = S["Prediction"];
export type LabelHistoryEntry = S["HistoryEntry"];
export type ContactOption = S["ContactOption"];

/** `LabelDetail.input` (free-form on the API side; shape of an eval email). */
export interface LabelEmailInput {
	message_id?: string;
	from_email: string;
	from_name?: string | null;
	to?: string | null;
	subject?: string;
	body?: string;
	attachments?: { filename?: string; content_type?: string; size_bytes?: number }[];
	headers?: Record<string, string> | null;
	received_at?: string | null;
}

export type TicketStatus =
	| "processing"
	| "auto_sent"
	| "awaiting_review"
	| "escalated"
	| "sent"
	| "closed"
	| "failed";

export const TICKET_STATUSES: TicketStatus[] = [
	"processing",
	"auto_sent",
	"awaiting_review",
	"escalated",
	"sent",
	"closed",
	"failed",
];
export const CATEGORIES: Category[] = [
	"breakdown",
	"safety",
	"maintenance_booking",
	"invoice_billing",
	"warranty_claim",
	"quote_request",
	"complaint",
	"general_question",
	"not_support",
];
export const PRIORITIES: Priority[] = ["urgent", "high", "normal", "low"];
export const LANGUAGES = ["nl", "fr", "en"] as const;

/** Server publishes `{event, ticket_id, ...}` on `event: ticket` SSE messages. */
export interface TicketEvent {
	event: string;
	ticket_id: string;
	[key: string]: unknown;
}

// ---- Eval report (GET /v1/evals/reports/{name} returns free-form JSON; shape per eval-report-schema.md)
export interface EvalMetrics {
	category_accuracy: number | null;
	priority_accuracy: number | null;
	language_accuracy: number | null;
	sentiment_accuracy: number | null;
	contact_match_accuracy: number | null;
	route_accuracy: number | null;
	wrong_auto_send_rate: number | null;
	wrong_auto_send_count: number | null;
	auto_send_share: number | null;
	review_share: number | null;
	close_share: number | null;
	safety_recall: number | null;
	safety_misses: string[];
	field_accuracy: Record<string, number | null>;
	reply_language_match: number | null;
	citation_validity: number | null;
	must_not_violations: number | null;
	judge: {
		answers_question: number;
		factual_accuracy: number;
		tone: number;
		overall: number;
		n: number;
		model: string;
	} | null;
	cost_per_email_usd: number | null;
	total_cost_usd: number | null;
	latency_p50_ms: number | null;
	latency_p95_ms: number | null;
}

export interface ThresholdPoint {
	threshold: number;
	wrong_auto_send_rate: number;
	review_share: number;
	auto_send_count: number;
}

export interface CalibrationBin {
	lo: number;
	hi: number;
	count: number;
	mean_confidence: number | null;
	accuracy: number | null;
}

export interface EvalReport {
	name: string;
	setup: string;
	description?: string;
	created?: string;
	llm_mode?: string;
	synthetic?: boolean;
	subset?: string;
	n: number;
	labels_reviewed_by_human?: boolean;
	models?: Record<string, string>;
	threshold?: number;
	metrics: Partial<EvalMetrics>;
	confusion?: { labels: string[]; matrix: number[][] };
	threshold_curve?: ThresholdPoint[];
	calibration?: CalibrationBin[];
	per_item?: unknown[];
}
