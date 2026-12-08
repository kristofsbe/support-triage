import type { EvalReport } from "#/api/types";
import { Section } from "#/components/section";
import { formatDateTime, formatPct } from "#/lib/format";
import { cn } from "#/lib/utils";
import { CalibrationChart } from "./calibration-chart";
import { ConfusionMatrix } from "./confusion-matrix";
import { CostLatency } from "./cost-latency";
import { FieldAccuracyChart } from "./field-accuracy-chart";
import { SyntheticBadge } from "./synthetic-badge";
import { ThresholdCurveChart } from "./threshold-curve-chart";

function Headline({
	label,
	value,
	tone,
	hint,
}: {
	label: string;
	value: string;
	tone?: string;
	hint?: string;
}) {
	return (
		<div className="rounded-lg border bg-card px-4 py-3">
			<div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
			<div className={cn("mt-1 text-2xl font-semibold tabular-nums", tone)}>{value}</div>
			{hint && <div className="mt-0.5 text-[11px] text-muted-foreground">{hint}</div>}
		</div>
	);
}

export function ReportDetail({ report, all }: { report: EvalReport; all: EvalReport[] }) {
	const m = report.metrics;
	return (
		<div className="space-y-4" data-testid="report-detail">
			<div className="flex flex-wrap items-center gap-2">
				<h2 className="text-base font-semibold">{report.setup}</h2>
				{report.synthetic && <SyntheticBadge />}
				<span className="text-xs text-muted-foreground">
					{report.description} · {report.n} emails · {report.subset ?? "full"} ·{" "}
					{formatDateTime(report.created)}
				</span>
				{report.models && (
					<span className="ml-auto font-mono text-[11px] text-muted-foreground">
						{Object.entries(report.models)
							.map(([k, v]) => `${k}: ${v}`)
							.join(" · ")}
					</span>
				)}
			</div>
			<div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
				<Headline label="Category accuracy" value={formatPct(m.category_accuracy, 1)} />
				<Headline
					label="Wrong auto-send rate"
					value={formatPct(m.wrong_auto_send_rate, 1)}
					hint={`${m.wrong_auto_send_count ?? 0} emails · the safety headline`}
					tone={
						(m.wrong_auto_send_rate ?? 0) > 0
							? "text-red-600 dark:text-red-400"
							: "text-emerald-600 dark:text-emerald-400"
					}
				/>
				<Headline
					label="Safety recall"
					value={formatPct(m.safety_recall, 0)}
					hint={m.safety_misses?.length ? `missed: ${m.safety_misses.join(", ")}` : "no safety email missed"}
				/>
				<Headline
					label="Review share"
					value={formatPct(m.review_share)}
					hint={`auto-send ${formatPct(m.auto_send_share)} · close ${formatPct(m.close_share)}`}
				/>
			</div>
			<div className="grid gap-4 xl:grid-cols-2">
				<Section title="Confusion matrix (category)">
					<ConfusionMatrix labels={report.confusion?.labels ?? []} matrix={report.confusion?.matrix ?? []} />
				</Section>
				<Section title="Per-field extraction accuracy">
					<FieldAccuracyChart fields={m.field_accuracy ?? {}} />
				</Section>
				<Section title="Threshold curve">
					<ThresholdCurveChart points={report.threshold_curve ?? []} current={report.threshold} />
					<p className="mt-2 text-[11px] text-muted-foreground">
						Raising the auto-send threshold trades wrong auto-sends for review work.
					</p>
				</Section>
				<Section title="Calibration (10 bins)">
					<CalibrationChart bins={report.calibration ?? []} />
					<p className="mt-2 text-[11px] text-muted-foreground">
						Dots on the dashed diagonal mean confidence matches accuracy; dot size = emails in the bin.
					</p>
				</Section>
			</div>
			<Section title="Cost & latency">
				<CostLatency report={report} all={all} />
			</Section>
		</div>
	);
}
