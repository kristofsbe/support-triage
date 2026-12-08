import { CartesianGrid, Line, LineChart, ReferenceLine, XAxis, YAxis } from "recharts";
import type { ThresholdPoint } from "#/api/types";
import {
	type ChartConfig,
	ChartContainer,
	ChartLegend,
	ChartLegendContent,
	ChartTooltip,
	ChartTooltipContent,
} from "#/components/ui/chart";
import { formatPct } from "#/lib/format";

const config = {
	wrong_auto_send_rate: { label: "Wrong auto-send rate", color: "var(--chart-1)" },
	review_share: { label: "Review share", color: "var(--chart-2)" },
} satisfies ChartConfig;

/** Trade-off as the auto-send threshold rises: fewer wrong auto-sends, more human review. Both are shares of n. */
export function ThresholdCurveChart({ points, current }: { points: ThresholdPoint[]; current?: number }) {
	if (points.length === 0)
		return <p className="text-sm text-muted-foreground">No threshold sweep in this report.</p>;
	return (
		<ChartContainer config={config} className="aspect-auto h-64 w-full" data-testid="threshold-curve-chart">
			<LineChart data={points} margin={{ left: 4, right: 12, top: 8, bottom: 4 }}>
				<CartesianGrid vertical={false} strokeDasharray="3 3" />
				<XAxis
					dataKey="threshold"
					type="number"
					domain={["dataMin", "dataMax"]}
					tickFormatter={(v: number) => v.toFixed(2)}
					tickLine={false}
					axisLine={false}
				/>
				<YAxis
					domain={[0, 1]}
					tickFormatter={(v: number) => formatPct(v)}
					tickLine={false}
					axisLine={false}
					width={40}
				/>
				{current !== undefined && (
					<ReferenceLine
						x={current}
						stroke="var(--muted-foreground)"
						strokeDasharray="4 4"
						label={{
							value: `current ${current.toFixed(2)}`,
							position: "insideTopRight",
							fontSize: 10,
							fill: "var(--muted-foreground)",
						}}
					/>
				)}
				<ChartTooltip
					content={
						<ChartTooltipContent
							labelFormatter={(_, p) => `threshold ${Number(p?.[0]?.payload?.threshold ?? 0).toFixed(2)}`}
							formatter={(v, name) => (
								<span className="flex w-full justify-between gap-4">
									<span className="text-muted-foreground">
										{config[name as keyof typeof config]?.label ?? name}
									</span>
									<span className="font-mono">{formatPct(Number(v), 1)}</span>
								</span>
							)}
						/>
					}
				/>
				<ChartLegend content={<ChartLegendContent />} />
				<Line
					dataKey="wrong_auto_send_rate"
					stroke="var(--color-wrong_auto_send_rate)"
					strokeWidth={2}
					dot={{ r: 3 }}
				/>
				<Line
					dataKey="review_share"
					stroke="var(--color-review_share)"
					strokeWidth={2}
					dot={{ r: 3, strokeDasharray: "0" }}
					strokeDasharray="5 3"
				/>
			</LineChart>
		</ChartContainer>
	);
}
