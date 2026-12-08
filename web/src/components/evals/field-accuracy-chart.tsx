import { Bar, BarChart, CartesianGrid, LabelList, XAxis, YAxis } from "recharts";
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "#/components/ui/chart";
import { formatPct } from "#/lib/format";
import { humanize } from "#/lib/labels";

const config = { accuracy: { label: "Accuracy", color: "var(--chart-2)" } } satisfies ChartConfig;

export function FieldAccuracyChart({ fields }: { fields: Record<string, number | null | undefined> }) {
	const data = Object.entries(fields)
		.filter((e): e is [string, number] => typeof e[1] === "number")
		.map(([field, accuracy]) => ({ field: humanize(field), accuracy }))
		.sort((a, b) => b.accuracy - a.accuracy);
	if (data.length === 0) return <p className="text-sm text-muted-foreground">No field accuracy data.</p>;
	return (
		<ChartContainer
			config={config}
			className="aspect-auto w-full"
			style={{ height: Math.max(160, data.length * 28 + 30) }}
			data-testid="field-accuracy-chart"
		>
			<BarChart data={data} layout="vertical" margin={{ left: 4, right: 44, top: 4, bottom: 4 }}>
				<CartesianGrid horizontal={false} strokeDasharray="3 3" />
				<XAxis
					type="number"
					domain={[0, 1]}
					tickFormatter={(v: number) => formatPct(v)}
					tickLine={false}
					axisLine={false}
				/>
				<YAxis type="category" dataKey="field" width={112} tickLine={false} axisLine={false} />
				<ChartTooltip
					cursor={false}
					content={<ChartTooltipContent formatter={(v) => formatPct(Number(v), 1)} hideIndicator />}
				/>
				<Bar dataKey="accuracy" fill="var(--color-accuracy)" radius={4} barSize={14} minPointSize={2}>
					<LabelList
						dataKey="accuracy"
						position="right"
						className="fill-foreground"
						fontSize={11}
						formatter={(v: unknown) => formatPct(Number(v))}
					/>
				</Bar>
			</BarChart>
		</ChartContainer>
	);
}
