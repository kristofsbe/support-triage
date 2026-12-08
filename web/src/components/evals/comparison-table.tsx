import type { EvalReport } from "#/api/types";
import { formatMs, formatPct, formatUsd } from "#/lib/format";
import { SETUP_LABELS } from "#/lib/labels";
import { cn } from "#/lib/utils";
import { SyntheticBadge } from "./synthetic-badge";

const th =
	"h-8 whitespace-nowrap px-3 text-right text-[11px] font-medium uppercase tracking-wide text-muted-foreground";
const td = "whitespace-nowrap px-3 py-2 text-right font-mono text-xs tabular-nums";

/** Best value per column gets emphasis (lower is better for rates of harm, cost and latency). */
function best(
	reports: EvalReport[],
	pick: (r: EvalReport) => number | null | undefined,
	lowerIsBetter: boolean,
) {
	const vals = reports.map(pick).filter((v): v is number => typeof v === "number");
	if (vals.length < 2) return undefined;
	return lowerIsBetter ? Math.min(...vals) : Math.max(...vals);
}

export function ComparisonTable({
	reports,
	selected,
	onSelect,
}: {
	reports: EvalReport[];
	selected?: string;
	onSelect?: (name: string) => void;
}) {
	const cols: {
		key: string;
		label: string;
		pick: (r: EvalReport) => number | null | undefined;
		fmt: (v: number | null | undefined) => string;
		lower: boolean;
	}[] = [
		{
			key: "acc",
			label: "Category acc.",
			pick: (r) => r.metrics.category_accuracy,
			fmt: (v) => formatPct(v, 1),
			lower: false,
		},
		{
			key: "was",
			label: "Wrong auto-send",
			pick: (r) => r.metrics.wrong_auto_send_rate,
			fmt: (v) => formatPct(v, 1),
			lower: true,
		},
		{
			key: "rev",
			label: "Review share",
			pick: (r) => r.metrics.review_share,
			fmt: (v) => formatPct(v),
			lower: true,
		},
		{
			key: "cost",
			label: "Cost / email",
			pick: (r) => r.metrics.cost_per_email_usd,
			fmt: formatUsd,
			lower: true,
		},
		{ key: "p50", label: "p50", pick: (r) => r.metrics.latency_p50_ms, fmt: formatMs, lower: true },
		{ key: "p95", label: "p95", pick: (r) => r.metrics.latency_p95_ms, fmt: formatMs, lower: true },
	];
	const bests = Object.fromEntries(
		cols.map((c) => [
			c.key,
			best(
				reports.filter((r) => !r.synthetic),
				c.pick,
				c.lower,
			),
		]),
	);
	return (
		<div className="overflow-x-auto">
			<table className="w-full" data-testid="comparison-table">
				<thead>
					<tr className="border-b">
						<th className={cn(th, "pl-4 text-left")}>Setup</th>
						<th className={cn(th, "text-left")}>Mode</th>
						<th className={th}>n</th>
						{cols.map((c) => (
							<th key={c.key} className={th}>
								{c.label}
							</th>
						))}
					</tr>
				</thead>
				<tbody>
					{reports.map((r) => (
						<tr
							key={r.name}
							onClick={() => onSelect?.(r.name)}
							data-testid="comparison-row"
							className={cn(
								"border-b border-border/60 last:border-0",
								onSelect && "cursor-pointer hover:bg-accent/50",
								selected === r.name && "bg-accent",
							)}
						>
							<td className="py-2 pr-3 pl-4">
								<div className="flex flex-wrap items-center gap-2">
									{onSelect ? (
										// Real button so rows can be selected from the keyboard.
										<button
											type="button"
											onClick={(e) => {
												e.stopPropagation();
												onSelect(r.name);
											}}
											aria-pressed={selected === r.name}
											data-testid="comparison-select"
											className="rounded-sm text-left text-[13px] font-medium hover:underline focus-visible:outline-2 focus-visible:outline-ring"
										>
											{r.setup}
										</button>
									) : (
										<span className="text-[13px] font-medium">{r.setup}</span>
									)}
									{r.synthetic && <SyntheticBadge />}
								</div>
								<div className="text-[11px] text-muted-foreground">
									{r.description ?? SETUP_LABELS[r.setup] ?? ""} · <span className="font-mono">{r.name}</span>
								</div>
							</td>
							<td className="whitespace-nowrap px-3 py-2">
								<span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10.5px] uppercase">
									{r.llm_mode ?? "—"}
								</span>
							</td>
							<td className={td}>{r.n}</td>
							{cols.map((c) => {
								const v = c.pick(r);
								const isBest = !r.synthetic && v !== undefined && v !== null && v === bests[c.key];
								return (
									<td
										key={c.key}
										className={cn(td, isBest && "font-semibold text-emerald-600 dark:text-emerald-400")}
									>
										{c.fmt(v)}
									</td>
								);
							})}
						</tr>
					))}
				</tbody>
			</table>
		</div>
	);
}
