import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import type { EvalReport } from "#/api/types";
import {
	type ChartConfig,
	ChartContainer,
	ChartLegend,
	ChartLegendContent,
	ChartTooltip,
	ChartTooltipContent,
} from "#/components/ui/chart";
import { formatMs, formatUsd } from "#/lib/format";

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
	return (
		<div className="rounded-md border px-3 py-2">
			<div className="text-[11px] text-muted-foreground">{label}</div>
			<div className="text-lg font-semibold tabular-nums">{value}</div>
			{hint && <div className="text-[11px] text-muted-foreground">{hint}</div>}
		</div>
	);
}

const config = {
	p50: { label: "p50 latency", color: "var(--chart-2)" },
	p95: { label: "p95 latency", color: "var(--chart-1)" },
} satisfies ChartConfig;

export function CostLatency({ report, all }: { report: EvalReport; all: EvalReport[] }) {
	const m = report.metrics;
	const data = all.map((r) => ({
		setup: r.setup,
		p50: r.metrics.latency_p50_ms ?? 0,
		p95: r.metrics.latency_p95_ms ?? 0,
	}));
	return (
		<div className="space-y-4" data-testid="cost-latency">
			<div className="grid grid-cols-2 gap-2 md:grid-cols-4">
				<Tile label="Cost / email" value={formatUsd(m.cost_per_email_usd)} />
				<Tile label="Total cost" value={formatUsd(m.total_cost_usd)} hint={`${report.n} emails`} />
				<Tile label="Latency p50" value={formatMs(m.latency_p50_ms)} />
				<Tile label="Latency p95" value={formatMs(m.latency_p95_ms)} />
			</div>
			{data.length > 1 && (
				<ChartContainer config={config} className="aspect-auto h-52 w-full">
					<BarChart data={data} margin={{ left: 4, right: 8, top: 8, bottom: 4 }} barGap={2}>
						<CartesianGrid vertical={false} strokeDasharray="3 3" />
						<XAxis dataKey="setup" tickLine={false} axisLine={false} />
						<YAxis tickFormatter={(v: number) => formatMs(v)} tickLine={false} axisLine={false} width={48} />
						<ChartTooltip
							content={
								<ChartTooltipContent
									formatter={(v, n) => `${config[n as "p50"]?.label ?? n}: ${formatMs(Number(v))}`}
								/>
							}
						/>
						<ChartLegend content={<ChartLegendContent />} />
						<Bar dataKey="p50" fill="var(--color-p50)" radius={[4, 4, 0, 0]} maxBarSize={44} />
						<Bar dataKey="p95" fill="var(--color-p95)" radius={[4, 4, 0, 0]} maxBarSize={44} />
					</BarChart>
				</ChartContainer>
			)}
		</div>
	);
}
