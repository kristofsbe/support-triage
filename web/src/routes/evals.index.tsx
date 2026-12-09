import { useQueries, useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { evalReportQuery, evalReportsQuery } from "#/api/queries";
import type { EvalReport } from "#/api/types";
import { ErrorBanner } from "#/components/error-banner";
import { ComparisonTable } from "#/components/evals/comparison-table";
import { ReportDetail } from "#/components/evals/report-detail";
import { Section } from "#/components/section";
import { Skeleton } from "#/components/ui/skeleton";

export const Route = createFileRoute("/evals/")({ component: EvalsPage });

function EmptyState() {
	return (
		<div className="flex flex-col items-center gap-3 py-24 text-center" data-testid="evals-empty">
			<span className="grid size-12 place-items-center rounded-full bg-muted">
				<FlaskConical className="size-5 text-muted-foreground" />
			</span>
			<div>
				<p className="font-medium">No eval runs yet</p>
				<p className="mt-1 text-sm text-muted-foreground">
					Run <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">just eval-all</code> after
					adding an API key. Reports land in <code className="font-mono text-xs">evals/reports/</code>.
				</p>
			</div>
		</div>
	);
}

function LabelsLink() {
	return (
		<span className="flex items-center gap-4">
			<Link
				to="/evals/check"
				className="text-sm font-medium text-primary hover:underline"
				data-testid="quick-check-link"
			>
				Check labels (quick) →
			</Link>
			<Link
				to="/evals/labels"
				className="text-sm text-muted-foreground hover:underline"
				data-testid="labels-link"
			>
				Edit everything
			</Link>
		</span>
	);
}

function EvalsPage() {
	const list = useQuery(evalReportsQuery());
	const details = useQueries({
		queries: (list.data ?? []).map((r) => evalReportQuery(r.name)),
	});
	const reports = details.map((d) => d.data).filter((r): r is EvalReport => !!r);
	const [selected, setSelected] = useState<string | undefined>();
	const current =
		reports.find((r) => r.name === selected) ?? reports.find((r) => r.setup === "default") ?? reports[0];

	if (list.isPending)
		return (
			<div className="space-y-4 p-5">
				<Skeleton className="h-40" />
				<Skeleton className="h-80" />
			</div>
		);
	if (list.error)
		return (
			<div className="p-5">
				<ErrorBanner
					title="Could not load eval reports"
					error={list.error}
					onRetry={() => void list.refetch()}
					retrying={list.isFetching}
				/>
			</div>
		);
	if (!list.data.length)
		return (
			<div className="p-5 text-right">
				<LabelsLink />
				<EmptyState />
			</div>
		);

	const failed = list.data.filter((_, i) => details[i]?.error);
	const firstError = details.find((d) => d.error)?.error;

	return (
		<div className="mx-auto max-w-[1600px] space-y-5 p-5" data-testid="evals-page">
			<Section title="Model comparison" bodyClassName="p-0" actions={<LabelsLink />}>
				{failed.length > 0 && (
					<ErrorBanner
						className="m-3"
						title={`Could not load ${failed.length === 1 ? "report" : "reports"} ${failed.map((r) => r.name).join(", ")}`}
						error={firstError}
						onRetry={() => {
							for (const d of details) if (d.error) void d.refetch();
						}}
						retrying={details.some((d) => d.error && d.isFetching)}
					/>
				)}
				{details.some((d) => d.isPending && !d.error) && <Skeleton className="m-3 h-10" />}
				<ComparisonTable reports={reports} selected={current?.name} onSelect={setSelected} />
			</Section>
			{current && <ReportDetail report={current} all={reports} />}
		</div>
	);
}
