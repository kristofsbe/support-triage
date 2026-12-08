import { FlaskConical, ScanSearch } from "lucide-react";
import type { ReactNode } from "react";
import type { LabelPrediction } from "#/api/types";
import { CategoryBadge, LanguagePill, PriorityIndicator } from "#/components/badges";
import { Section } from "#/components/section";
import { formatPct } from "#/lib/format";
import {
	type LabelFormValues,
	labelValue,
	PREDICTION_FIELDS,
	type PredictionField,
	predictionDisagreements,
} from "#/lib/label-review";
import { routeLabel, SETUP_LABELS } from "#/lib/labels";
import { cn } from "#/lib/utils";

const ROW_LABELS: Record<PredictionField, string> = {
	category: "Category",
	priority: "Priority",
	language: "Language",
	route: "Route",
	safety: "Safety",
	contact_id: "Contact",
};

function Value({ field, value }: { field: PredictionField; value: string | boolean | null | undefined }) {
	if (value === null || value === undefined) {
		if (field === "contact_id") return <span className="text-muted-foreground">No match</span>;
		return <span className="text-muted-foreground">—</span>;
	}
	switch (field) {
		case "category":
			return <CategoryBadge category={String(value)} />;
		case "priority":
			return <PriorityIndicator priority={String(value)} />;
		case "language":
			return <LanguagePill language={String(value)} />;
		case "route":
			return <span>{routeLabel(String(value))}</span>;
		case "safety":
			return value ? (
				<span className="font-medium text-red-600 dark:text-red-400">Yes</span>
			) : (
				<span>No</span>
			);
		default:
			return <span className="font-mono text-xs">{String(value)}</span>;
	}
}

function SetupHeader({ p }: { p: LabelPrediction }) {
	return (
		<div className="space-y-0.5">
			<div className="text-xs font-semibold text-foreground">{SETUP_LABELS[p.setup] ?? p.setup}</div>
			<div className="font-mono text-[10.5px] font-normal text-muted-foreground" title="Eval report">
				{p.report}
				{p.llm_mode ? ` · ${p.llm_mode}` : ""}
			</div>
			{p.synthetic && (
				<span
					data-testid="prediction-synthetic"
					title="Synthetic / fake-mode report: these predictions say nothing about model quality."
					className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/12 px-1 py-px font-mono text-[10px] font-semibold uppercase text-amber-800 dark:text-amber-300"
				>
					<FlaskConical className="size-2.5" /> synthetic
				</span>
			)}
		</div>
	);
}

/** Per-setup predictions for one eval item next to the (live) label values; disagreements in red. */
export function PredictionsPanel({
	predictions,
	labels,
}: {
	predictions: LabelPrediction[];
	labels: LabelFormValues;
}) {
	const total = predictions.filter((p) => predictionDisagreements(p, labels).length > 0).length;
	return (
		<Section
			title="Predictions (error analysis)"
			icon={<ScanSearch />}
			data-testid="predictions-panel"
			bodyClassName="p-0"
			actions={
				predictions.length > 0 && (
					<span
						className={cn(
							"text-[11px]",
							total ? "font-medium text-red-600 dark:text-red-400" : "text-muted-foreground",
						)}
					>
						{total ? `${total} of ${predictions.length} disagree` : "all agree"}
					</span>
				)
			}
		>
			{predictions.length === 0 ? (
				<p className="p-3.5 text-[13px] text-muted-foreground">
					No eval report covers this item yet. Run <code className="font-mono text-xs">just eval</code> to see
					what each setup predicts.
				</p>
			) : (
				<div className="overflow-x-auto">
					<table className="w-full text-[13px]">
						<thead>
							<tr className="border-b text-left align-bottom text-[11px] font-semibold text-muted-foreground">
								<th className="px-3 py-2 font-semibold"> </th>
								<th className="px-3 py-2 font-semibold uppercase tracking-wide">Label (form)</th>
								{predictions.map((p) => (
									<th key={p.setup} className="px-3 py-2" data-testid="prediction-setup">
										<SetupHeader p={p} />
									</th>
								))}
							</tr>
						</thead>
						<tbody>
							{predictions.some((p) => p.error) && (
								<tr className="border-b">
									<td className="px-3 py-1.5 text-xs text-muted-foreground">Error</td>
									<td />
									{predictions.map((p) => (
										<td key={p.setup} className="px-3 py-1.5 text-xs text-red-600 dark:text-red-400">
											{p.error ?? ""}
										</td>
									))}
								</tr>
							)}
							{PREDICTION_FIELDS.map((f) => (
								<tr key={f} className="border-b last:border-b-0">
									<td className="px-3 py-1.5 text-xs text-muted-foreground">{ROW_LABELS[f]}</td>
									<td className="px-3 py-1.5">
										<Value field={f} value={labelValue(labels, f)} />
									</td>
									{predictions.map((p) => {
										const disagree = predictionDisagreements(p, labels).includes(f);
										return (
											<PredictionCell
												key={p.setup}
												testId={`pred-${p.setup}-${f}`}
												disagree={disagree}
												label={
													disagree && !p.error ? <Value field={f} value={labelValue(labels, f)} /> : null
												}
											>
												{p.error ? (
													<span className="text-muted-foreground">—</span>
												) : (
													<Value field={f} value={p[f]} />
												)}
											</PredictionCell>
										);
									})}
								</tr>
							))}
							<tr>
								<td className="px-3 py-1.5 text-xs text-muted-foreground">Confidence</td>
								<td className="px-3 py-1.5 text-muted-foreground">—</td>
								{predictions.map((p) => (
									<td key={p.setup} className="px-3 py-1.5 font-mono text-xs tabular-nums">
										{formatPct(p.confidence)}
									</td>
								))}
							</tr>
						</tbody>
					</table>
				</div>
			)}
		</Section>
	);
}

function PredictionCell({
	disagree,
	label,
	testId,
	children,
}: {
	disagree: boolean;
	label: ReactNode;
	testId: string;
	children: ReactNode;
}) {
	return (
		<td
			data-testid={testId}
			data-disagree={disagree}
			className={cn("px-3 py-1.5", disagree && "bg-red-500/10 shadow-[inset_2px_0_0] shadow-red-500")}
		>
			<div className="flex flex-col items-start gap-0.5">
				{children}
				{label && (
					<span className="inline-flex items-center gap-1 text-[10.5px] text-red-700 dark:text-red-300">
						label: {label}
					</span>
				)}
			</div>
		</td>
	);
}
