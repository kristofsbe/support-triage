import { Activity, Bot, ExternalLink, Mail, UserRound } from "lucide-react";
import type { TicketDetail } from "#/api/types";
import { Section } from "#/components/section";
import { Button } from "#/components/ui/button";
import { formatDateTime, formatMs, formatTokens, formatUsd } from "#/lib/format";
import { humanize, nodeLabel } from "#/lib/labels";
import { cn } from "#/lib/utils";

const STEP_TONE: Record<string, { dot: string; text: string; label: string }> = {
	completed: { dot: "bg-emerald-500", text: "text-muted-foreground", label: "done" },
	running: { dot: "bg-sky-500 animate-pulse-dot", text: "text-sky-600 dark:text-sky-400", label: "running" },
	parked: {
		dot: "bg-amber-500 ring-4 ring-amber-500/20",
		text: "text-amber-700 dark:text-amber-300",
		label: "parked",
	},
	failed: {
		dot: "bg-red-500 ring-4 ring-red-500/20",
		text: "text-red-600 dark:text-red-400",
		label: "failed",
	},
	skipped: { dot: "bg-zinc-400", text: "text-muted-foreground", label: "skipped" },
};

const th = "pb-1.5 text-[11px] font-medium text-muted-foreground";
const num = "text-right font-mono text-xs tabular-nums";

function stepDetail(node: string, output: Record<string, unknown>): string | null {
	const o = output as Record<string, unknown>;
	switch (node) {
		case "triage_router":
		case "decide":
			return o.route ? `→ ${String(o.route)}` : null;
		case "safety_rules": {
			const kinds = (o.kinds as string[] | undefined) ?? [];
			return kinds.length ? `matched: ${kinds.join(", ")}` : "no match";
		}
		case "crm_lookup":
			return (o.context as { matched?: boolean } | undefined)?.matched ? "contact matched" : "no contact";
		case "retrieve":
			return `${((o.hits as unknown[]) ?? []).length} KB hits`;
		case "review":
			return typeof o.reason === "string" ? o.reason : null;
		case "escalate":
			return o.case_ref ? `case ${String(o.case_ref)}` : null;
		case "classify":
			return typeof o.category === "string" ? o.category : null;
		default:
			return null;
	}
}

export function WorkflowTimeline({ ticket }: { ticket: TicketDetail }) {
	const totals = ticket.steps.reduce(
		(a, s) => ({
			ms: a.ms + s.latency_ms,
			tin: a.tin + s.input_tokens,
			tout: a.tout + s.output_tokens,
			cost: a.cost + s.cost_usd,
		}),
		{ ms: 0, tin: 0, tout: 0, cost: 0 },
	);
	return (
		<Section
			title="Workflow"
			icon={<Activity />}
			data-testid="workflow-timeline"
			actions={
				ticket.trace_url && (
					<Button asChild variant="ghost" size="sm" className="h-6 px-2 text-xs">
						<a href={ticket.trace_url} target="_blank" rel="noreferrer" data-testid="trace-link">
							Langfuse trace <ExternalLink className="size-3" />
						</a>
					</Button>
				)
			}
		>
			<table className="w-full">
				<thead>
					<tr className="text-left">
						<th className={th}>Step</th>
						<th className={th}>Status</th>
						<th className={th}>Detail</th>
						<th className={cn(th, "text-right")}>Latency</th>
						<th className={cn(th, "text-right")}>Tokens in/out</th>
						<th className={cn(th, "text-right")}>Cost</th>
					</tr>
				</thead>
				<tbody>
					{ticket.steps.map((s, i) => {
						const tone = STEP_TONE[s.status] ?? STEP_TONE.completed;
						const last = i === ticket.steps.length - 1;
						return (
							<tr
								key={`${s.node}-${s.seq}`}
								data-testid="workflow-step"
								data-status={s.status}
								className="align-top"
							>
								<td className="relative py-1.5 pl-5">
									{!last && <span className="absolute top-4 bottom-[-6px] left-[5px] w-px bg-border" />}
									<span className={cn("absolute top-[11px] left-[2px] size-[7px] rounded-full", tone?.dot)} />
									<span className="text-[13px] font-medium">{nodeLabel(s.node)}</span>
									<span className="ml-1.5 font-mono text-[10.5px] text-muted-foreground/70">{s.node}</span>
								</td>
								<td className={cn("py-1.5 text-xs", tone?.text)}>
									{tone?.label ?? s.status}
									{s.attempts > 1 && <span className="ml-1 text-muted-foreground">×{s.attempts}</span>}
								</td>
								<td className="max-w-72 py-1.5 text-xs text-muted-foreground">
									{s.error ? (
										<span className="text-red-600 dark:text-red-400">{s.error}</span>
									) : (
										stepDetail(s.node, s.output)
									)}
								</td>
								<td className={cn(num, "py-1.5")}>{formatMs(s.latency_ms)}</td>
								<td className={cn(num, "py-1.5 text-muted-foreground")}>
									{s.input_tokens || s.output_tokens
										? `${formatTokens(s.input_tokens)} / ${formatTokens(s.output_tokens)}`
										: "—"}
								</td>
								<td className={cn(num, "py-1.5")}>{s.cost_usd ? formatUsd(s.cost_usd) : "—"}</td>
							</tr>
						);
					})}
					{ticket.steps.length === 0 && (
						<tr>
							<td colSpan={6} className="py-2 text-sm text-muted-foreground">
								Waiting for the worker…
							</td>
						</tr>
					)}
				</tbody>
				{ticket.steps.length > 0 && (
					<tfoot>
						<tr className="border-t">
							<td className="pt-1.5 pl-5 text-xs text-muted-foreground" colSpan={3}>
								Total ({ticket.steps.length} steps)
								{ticket.triage_latency_ms ? ` · end-to-end ${formatMs(ticket.triage_latency_ms)}` : ""}
							</td>
							<td className={cn(num, "pt-1.5")}>{formatMs(totals.ms)}</td>
							<td className={cn(num, "pt-1.5 text-muted-foreground")}>
								{formatTokens(totals.tin)} / {formatTokens(totals.tout)}
							</td>
							<td className={cn(num, "pt-1.5")}>{formatUsd(totals.cost)}</td>
						</tr>
					</tfoot>
				)}
			</table>
		</Section>
	);
}

export function AiCalls({ ticket }: { ticket: TicketDetail }) {
	return (
		<Section title="AI calls" icon={<Bot />} data-testid="ai-calls">
			{ticket.ai_calls.length === 0 ? (
				<p className="text-sm text-muted-foreground">No model calls.</p>
			) : (
				<table className="w-full">
					<thead>
						<tr className="text-left">
							<th className={th}>Node</th>
							<th className={th}>Model</th>
							<th className={th}>Prompt</th>
							<th className={th}>Source</th>
							<th className={cn(th, "text-right")}>Tokens</th>
							<th className={cn(th, "text-right")}>Latency</th>
							<th className={cn(th, "text-right")}>Cost</th>
						</tr>
					</thead>
					<tbody>
						{ticket.ai_calls.map((c) => (
							<tr key={`${c.node}-${c.created_at}`} className="border-t border-border/50">
								<td className="py-1.5 text-[13px]">{nodeLabel(c.node)}</td>
								<td className="py-1.5 font-mono text-xs">{c.model}</td>
								<td className="py-1.5 font-mono text-xs text-muted-foreground">
									{c.prompt_name}@{c.prompt_version}
								</td>
								<td className="py-1.5">
									<span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10.5px] uppercase">
										{c.mode}
									</span>
								</td>
								<td className={cn(num, "py-1.5")}>
									{formatTokens(c.input_tokens)} / {formatTokens(c.output_tokens)}
								</td>
								<td className={cn(num, "py-1.5")}>{formatMs(c.latency_ms)}</td>
								<td className={cn(num, "py-1.5")}>{formatUsd(c.cost_usd)}</td>
							</tr>
						))}
					</tbody>
				</table>
			)}
		</Section>
	);
}

function diffSummary(diff: Record<string, unknown>): string {
	return Object.entries(diff)
		.map(([k, v]) => {
			const d = v as { from?: unknown; to?: unknown };
			if (k === "final_reply") return d.to ? "reply text set" : "no reply";
			return `${humanize(k)}: ${String(d.from ?? "—")} → ${String(d.to ?? "—")}`;
		})
		.join(" · ");
}

export function HumanActions({ ticket }: { ticket: TicketDetail }) {
	return (
		<Section title="Human actions" icon={<UserRound />} data-testid="human-actions">
			{ticket.actions.length === 0 ? (
				<p className="text-sm text-muted-foreground">None yet.</p>
			) : (
				<ul className="space-y-2">
					{ticket.actions.map((a) => (
						<li key={`${a.action}-${a.created_at}`} className="flex items-baseline gap-2 text-[13px]">
							<span className="rounded bg-muted px-1.5 py-0.5 text-xs font-medium">{humanize(a.action)}</span>
							<span className="text-xs text-muted-foreground">by {a.actor}</span>
							<span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">
								{diffSummary(a.diff)}
							</span>
							<span className="font-mono text-[11px] text-muted-foreground">
								{formatDateTime(a.created_at)}
							</span>
						</li>
					))}
				</ul>
			)}
		</Section>
	);
}

export function OutboundEmails({ ticket }: { ticket: TicketDetail }) {
	return (
		<Section title="Outbound emails" icon={<Mail />} data-testid="outbound-emails">
			{ticket.outbound.length === 0 ? (
				<p className="text-sm text-muted-foreground">Nothing sent.</p>
			) : (
				<ul className="space-y-2">
					{ticket.outbound.map((o) => (
						<li key={`${o.kind}-${o.subject}-${o.sent_at}`}>
							<details className="group rounded-md border">
								<summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-[13px]">
									<span
										className={cn(
											"rounded px-1.5 py-0.5 text-[11px] font-medium",
											o.kind === "safety"
												? "bg-red-500/10 text-red-700 dark:text-red-300"
												: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
										)}
									>
										{humanize(o.kind)}
									</span>
									<span className="min-w-0 flex-1 truncate">{o.subject}</span>
									<span className="text-xs text-muted-foreground">
										{o.status} · {formatDateTime(o.sent_at)}
									</span>
								</summary>
								<pre className="whitespace-pre-wrap border-t px-3 py-2 font-sans text-xs leading-relaxed text-foreground/85">
									To: {o.to_email}
									{"\n\n"}
									{o.body}
								</pre>
							</details>
						</li>
					))}
				</ul>
			)}
		</Section>
	);
}
