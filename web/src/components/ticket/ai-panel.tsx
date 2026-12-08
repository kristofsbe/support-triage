import { Bot, ShieldAlert } from "lucide-react";
import type { TicketDetail } from "#/api/types";
import {
	CategoryBadge,
	ConfidenceBar,
	LanguagePill,
	PriorityIndicator,
	ReasonChips,
} from "#/components/badges";
import { KV, Section } from "#/components/section";
import { humanize, routeLabel } from "#/lib/labels";
import { cn } from "#/lib/utils";

interface ClassifyRaw {
	category?: string;
	priority?: string;
	language?: string;
	sentiment?: string;
	confidence?: number;
	needs_human?: boolean;
	safety_concern?: boolean;
}

function classifyOutput(t: TicketDetail): { raw: ClassifyRaw; priorityReasons: string[] } {
	const step = t.steps.find((s) => s.node === "classify");
	const out = (step?.output ?? {}) as { raw?: ClassifyRaw; priority_reasons?: string[] };
	return { raw: out.raw ?? {}, priorityReasons: out.priority_reasons ?? [] };
}

/** The value the model proposed, when code (rules / a human) changed it afterwards. */
function Proposed({ model, final }: { model?: string | null; final?: string | null }) {
	if (!model || model === final) return null;
	return (
		<span className="ml-2 text-[11px] text-muted-foreground">
			model said <span className="font-mono">{model}</span>
		</span>
	);
}

const SENTIMENT_STYLE: Record<string, string> = {
	positive: "text-emerald-600 dark:text-emerald-400",
	neutral: "text-muted-foreground",
	negative: "text-orange-600 dark:text-orange-400",
	angry: "text-red-600 dark:text-red-400",
};

export function AiPanel({ ticket, threshold }: { ticket: TicketDetail; threshold?: number }) {
	const { raw, priorityReasons } = classifyOutput(ticket);
	const extracted = Object.entries(ticket.extracted ?? {});
	const filled = extracted.filter(([, v]) => v !== null && v !== "" && v !== undefined);
	const empty = extracted.filter(([, v]) => v === null || v === "" || v === undefined);
	return (
		<Section title="AI analysis" icon={<Bot />} data-testid="ai-panel">
			{ticket.status === "processing" && !ticket.category ? (
				<p className="text-sm text-muted-foreground">Triage in progress…</p>
			) : (
				<div className="space-y-4">
					<dl>
						<KV label="Category">
							<CategoryBadge category={ticket.category} />
							<Proposed model={raw.category} final={ticket.category} />
						</KV>
						<KV label="Priority">
							<PriorityIndicator priority={ticket.priority} />
							<Proposed model={raw.priority} final={ticket.priority} />
							{priorityReasons.length > 0 && (
								<span className="ml-2">
									<ReasonChips reasons={priorityReasons} />
								</span>
							)}
						</KV>
						<KV label="Language">
							<LanguagePill language={ticket.language} />
						</KV>
						<KV label="Sentiment">
							<span className={cn("text-[13px]", SENTIMENT_STYLE[ticket.sentiment ?? ""] ?? "")}>
								{ticket.sentiment ? humanize(ticket.sentiment) : "—"}
							</span>
						</KV>
						<KV label="Safety">
							{ticket.safety ? (
								<span className="inline-flex items-center gap-1.5 font-medium text-red-600 dark:text-red-400">
									<ShieldAlert className="size-3.5" /> Safety concern
									<span className="text-xs font-normal text-muted-foreground">
										via {ticket.safety_sources.join(" + ") || "rules"}
									</span>
								</span>
							) : (
								<span className="text-muted-foreground">None detected</span>
							)}
						</KV>
						<KV label="Confidence">
							<ConfidenceBar value={ticket.confidence} threshold={threshold} className="max-w-64" />
						</KV>
						<KV label="Route">
							<span className="font-medium">{routeLabel(ticket.route)}</span>
						</KV>
						<KV label="Why">
							<ReasonChips reasons={ticket.reasons ?? []} hints={ticket.hints} />
						</KV>
					</dl>

					{ticket.summary_en && (
						<div>
							<div className="mb-1 text-xs text-muted-foreground">Summary (English)</div>
							<p className="rounded-md bg-muted/50 px-3 py-2 text-[13px] leading-relaxed">
								{ticket.summary_en}
							</p>
						</div>
					)}

					<div className="grid gap-4 md:grid-cols-2">
						<div>
							<div className="mb-1 text-xs text-muted-foreground">Extracted fields</div>
							<table className="w-full text-[13px]" data-testid="extracted-fields">
								<tbody>
									{filled.map(([k, v]) => (
										<tr key={k} className="border-b border-border/50 last:border-0">
											<td className="py-1 pr-3 text-xs text-muted-foreground">{humanize(k)}</td>
											<td className="py-1 font-mono text-xs">{String(v)}</td>
										</tr>
									))}
									{filled.length === 0 && (
										<tr>
											<td className="py-1 text-xs text-muted-foreground">Nothing extracted</td>
										</tr>
									)}
								</tbody>
							</table>
							{empty.length > 0 && (
								<div className="mt-1.5 text-[11px] text-muted-foreground/70">
									Not found: {empty.map(([k]) => humanize(k).toLowerCase()).join(", ")}
								</div>
							)}
						</div>
						<div>
							<div className="mb-1 text-xs text-muted-foreground">Missing information</div>
							{ticket.missing_info.length ? (
								<ul className="space-y-1">
									{ticket.missing_info.map((m) => (
										<li key={m} className="flex gap-2 text-[13px]">
											<span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-amber-500" />
											{m}
										</li>
									))}
								</ul>
							) : (
								<p className="text-xs text-muted-foreground">Nothing missing</p>
							)}
						</div>
					</div>
				</div>
			)}
		</Section>
	);
}
