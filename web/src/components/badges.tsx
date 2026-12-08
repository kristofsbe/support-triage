import { AlertTriangle, HeartHandshake, Paperclip } from "lucide-react";
import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "#/components/ui/tooltip";
import { useNow } from "#/hooks/use-now";
import { slaState } from "#/lib/format";
import {
	CATEGORY_META,
	categoryLabel,
	hintDescription,
	hintLabel,
	LANGUAGE_META,
	PRIORITY_META,
	reasonDescription,
	reasonLabel,
	STATUS_META,
	statusLabel,
} from "#/lib/labels";
import { cn } from "#/lib/utils";

const pill =
	"inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap";

export function CategoryBadge({ category, className }: { category: string | null; className?: string }) {
	if (!category) return <span className={cn(pill, "text-muted-foreground bg-muted", className)}>—</span>;
	const meta = CATEGORY_META[category];
	return (
		<span
			data-testid="category-badge"
			className={cn(pill, "ring-1 ring-inset", meta?.className ?? "bg-muted", className)}
		>
			<span className={cn("size-1.5 rounded-full", meta?.dot ?? "bg-zinc-400")} />
			{categoryLabel(category)}
		</span>
	);
}

export function StatusChip({ status, className }: { status: string; className?: string }) {
	const meta = STATUS_META[status];
	return (
		<span data-testid="status-chip" data-status={status} className={cn(pill, meta?.className, className)}>
			<span className={cn("size-1.5 rounded-full", meta?.dot ?? "bg-zinc-400")} />
			{statusLabel(status)}
		</span>
	);
}

export function PriorityIndicator({
	priority,
	showLabel = true,
}: {
	priority: string | null;
	showLabel?: boolean;
}) {
	if (!priority) return <span className="text-muted-foreground text-xs">—</span>;
	const meta = PRIORITY_META[priority] ?? { label: priority, bars: 0, className: "" };
	return (
		<span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", meta.className)}>
			{priority === "urgent" ? (
				<AlertTriangle className="size-3.5" aria-hidden />
			) : (
				<span className="flex h-3 items-end gap-[2px]" aria-hidden>
					{[1, 2, 3].map((b) => (
						<span
							key={b}
							className={cn(
								"w-[3px] rounded-[1px]",
								b <= meta.bars ? "bg-current" : "bg-current opacity-20",
								b === 1 ? "h-1.5" : b === 2 ? "h-2.5" : "h-3",
							)}
						/>
					))}
				</span>
			)}
			{showLabel && meta.label}
		</span>
	);
}

export function LanguagePill({ language }: { language: string | null }) {
	if (!language) return <span className="text-muted-foreground text-xs">—</span>;
	const meta = LANGUAGE_META[language];
	return (
		<span
			title={meta?.name ?? language}
			className="inline-flex h-5 min-w-7 items-center justify-center rounded border border-border bg-background px-1 font-mono text-[10.5px] font-semibold tracking-wide text-muted-foreground"
		>
			{meta?.label ?? language.toUpperCase()}
		</span>
	);
}

const SLA_OPEN = new Set(["awaiting_review", "escalated", "processing"]);

export function SlaTimer({ dueAt, status }: { dueAt: string | null; status: string }) {
	const now = useNow(1000);
	if (!dueAt || !SLA_OPEN.has(status) || now === 0)
		return <span className="text-muted-foreground/60 font-mono text-xs">—</span>;
	const s = slaState(dueAt, now);
	return (
		<span
			data-testid="sla-timer"
			data-tone={s.tone}
			className={cn(
				"inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-xs tabular-nums",
				s.tone === "overdue" && "bg-red-500/12 text-red-600 dark:text-red-400 font-semibold",
				s.tone === "soon" && "bg-amber-500/12 text-amber-700 dark:text-amber-300",
				s.tone === "ok" && "text-muted-foreground",
			)}
		>
			{s.tone === "overdue" && <span className="size-1.5 rounded-full bg-red-500 animate-pulse-dot" />}
			{s.label}
		</span>
	);
}

export function ConfidenceBar({
	value,
	threshold,
	className,
}: {
	value: number | null | undefined;
	threshold?: number;
	className?: string;
}) {
	const v = value ?? 0;
	const below = threshold !== undefined && v < threshold;
	return (
		<div className={cn("flex items-center gap-2", className)}>
			<div className="relative h-1.5 w-full min-w-16 overflow-hidden rounded-full bg-muted">
				<div
					className={cn("h-full rounded-full", below ? "bg-amber-500" : "bg-emerald-500")}
					style={{ width: `${Math.round(v * 100)}%` }}
				/>
				{threshold !== undefined && (
					<div
						className="absolute top-0 h-full w-px bg-foreground/60"
						style={{ left: `${threshold * 100}%` }}
						title={`Auto-send threshold ${Math.round(threshold * 100)}%`}
					/>
				)}
			</div>
			<span className="w-9 text-right font-mono text-xs tabular-nums">
				{value === null || value === undefined ? "—" : `${Math.round(v * 100)}%`}
			</span>
		</div>
	);
}

function CodeChip({
	label,
	description,
	tone,
	code,
}: {
	label: string;
	description: string;
	tone: "reason" | "hint";
	code: string;
}) {
	const chip = (
		<span
			className={cn(
				"inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs",
				tone === "reason"
					? "border-amber-500/30 bg-amber-500/8 text-amber-800 dark:text-amber-200"
					: "border-sky-500/30 bg-sky-500/8 text-sky-800 dark:text-sky-200",
			)}
		>
			{label}
		</span>
	);
	return (
		<Tooltip>
			<TooltipTrigger asChild>{chip}</TooltipTrigger>
			<TooltipContent className="max-w-64">
				<div className="font-mono text-[10px] opacity-70">{code}</div>
				{description || label}
			</TooltipContent>
		</Tooltip>
	);
}

export function ReasonChips({ reasons, hints = [] }: { reasons: string[]; hints?: string[] }) {
	if (reasons.length === 0 && hints.length === 0)
		return <span className="text-muted-foreground text-xs">All gates passed</span>;
	return (
		<div className="flex flex-wrap gap-1">
			{reasons.map((r) => (
				<CodeChip key={r} code={r} tone="reason" label={reasonLabel(r)} description={reasonDescription(r)} />
			))}
			{hints.map((h) => (
				<CodeChip key={h} code={h} tone="hint" label={hintLabel(h)} description={hintDescription(h)} />
			))}
		</div>
	);
}

export function Flags({ vulnerable, attachments }: { vulnerable?: boolean; attachments?: boolean }) {
	return (
		<span className="inline-flex items-center gap-1 text-muted-foreground">
			{vulnerable && (
				<span title="Vulnerable customer" className="text-rose-600 dark:text-rose-400">
					<HeartHandshake className="size-3.5" />
				</span>
			)}
			{attachments && (
				<span title="Has attachments">
					<Paperclip className="size-3.5" />
				</span>
			)}
		</span>
	);
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
	return <span className={cn("font-mono text-xs text-muted-foreground", className)}>{children}</span>;
}
