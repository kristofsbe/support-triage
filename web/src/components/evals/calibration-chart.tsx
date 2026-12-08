import { CartesianGrid, ComposedChart, Line, Scatter, XAxis, YAxis, ZAxis } from "recharts";
import type { CalibrationBin } from "#/api/types";
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "#/components/ui/chart";
import { formatPct } from "#/lib/format";

const config = {
	accuracy: { label: "Observed accuracy", color: "var(--chart-2)" },
	ideal: { label: "Perfect calibration", color: "var(--muted-foreground)" },
} satisfies ChartConfig;

const DIAGONAL = [
	{ x: 0, y: 0 },
	{ x: 1, y: 1 },
];

/** Reliability diagram: mean confidence per bin (x) vs accuracy (y); points on the diagonal are well calibrated. */
export function CalibrationChart({ bins }: { bins: CalibrationBin[] }) {
	const points = bins
		.filter((b) => b.count > 0 && b.mean_confidence !== null && b.accuracy !== null)
		.map((b) => ({
			x: b.mean_confidence as number,
			y: b.accuracy as number,
			count: b.count,
			bin: `${b.lo.toFixed(1)}–${b.hi.toFixed(1)}`,
		}));
	if (points.length === 0) return <p className="text-sm text-muted-foreground">No calibration data.</p>;
	return (
		<ChartContainer config={config} className="aspect-auto h-64 w-full" data-testid="calibration-chart">
			<ComposedChart margin={{ left: 4, right: 12, top: 8, bottom: 4 }}>
				<CartesianGrid strokeDasharray="3 3" />
				<XAxis
					dataKey="x"
					type="number"
					domain={[0, 1]}
					ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
					tickFormatter={(v: number) => formatPct(v)}
					tickLine={false}
					axisLine={false}
					label={{
						value: "confidence",
						position: "insideBottomRight",
						offset: -2,
						fontSize: 10,
						fill: "var(--muted-foreground)",
					}}
				/>
				<YAxis
					dataKey="y"
					type="number"
					domain={[0, 1]}
					ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
					tickFormatter={(v: number) => formatPct(v)}
					tickLine={false}
					axisLine={false}
					width={40}
				/>
				<ZAxis dataKey="count" range={[60, 360]} />
				<Line
					data={DIAGONAL}
					dataKey="y"
					stroke="var(--color-ideal)"
					strokeDasharray="4 4"
					strokeWidth={1.5}
					dot={false}
					activeDot={false}
					isAnimationActive={false}
					legendType="none"
					tooltipType="none"
				/>
				<Line
					data={points}
					dataKey="y"
					stroke="var(--color-accuracy)"
					strokeWidth={2}
					dot={false}
					activeDot={false}
					tooltipType="none"
				/>
				<Scatter
					data={points}
					dataKey="y"
					fill="var(--color-accuracy)"
					stroke="var(--card)"
					strokeWidth={2}
				/>
				<ChartTooltip
					cursor={false}
					content={
						<ChartTooltipContent
							hideIndicator
							labelFormatter={(_, p) => {
								const d = p?.[0]?.payload as { bin?: string; count?: number } | undefined;
								return d?.bin ? `bin ${d.bin} · n=${d.count}` : "";
							}}
							formatter={(_v, _n, item) => {
								const d = item.payload as { x: number; y: number };
								return (
									<span className="font-mono">
										conf {formatPct(d.x)} → acc {formatPct(d.y)}
									</span>
								);
							}}
						/>
					}
				/>
			</ComposedChart>
		</ChartContainer>
	);
}
