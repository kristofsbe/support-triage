import { useQueries, useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { evalReportQuery, evalReportsQuery } from "#/api/queries";
import type { EvalReport } from "#/api/types";
import { ComparisonTable } from "#/components/evals/comparison-table";
import { ReportDetail } from "#/components/evals/report-detail";
import { Section } from "#/components/section";
import { Skeleton } from "#/components/ui/skeleton";

export const Route = createFileRoute("/evals")({ component: EvalsPage });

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

function EvalsPage() {
	const list = useQuery(evalReportsQuery());
	const details = useQueries({
		queries: (list.data ?? []).map((r) => evalReportQuery(r.name)),
	});
	const reports = details.map((d) => d.data).filter((r): r is EvalReport => !!r);
	const [selected, setSelected] = useState<string | undefined>();
	const current = reports.find((r) => r.name === selected) ?? reports.find((r) => !r.synthetic) ?? reports[0];

	if (list.isPending)
		return (
			<div className="space-y-4 p-5">
				<Skeleton className="h-40" />
				<Skeleton className="h-80" />
			</div>
		);
	if (list.error)
		return <p className="p-5 text-sm text-destructive">Could not load reports: {list.error.message}</p>;
	if (!list.data.length) return <EmptyState />;

	return (
		<div className="mx-auto max-w-[1600px] space-y-5 p-5" data-testid="evals-page">
			<Section title="Model comparison" bodyClassName="p-0">
				{reports.length < list.data.length && <Skeleton className="m-3 h-10" />}
				<ComparisonTable reports={reports} selected={current?.name} onSelect={setSelected} />
			</Section>
			{current && <ReportDetail report={current} all={reports} />}
		</div>
	);
}
