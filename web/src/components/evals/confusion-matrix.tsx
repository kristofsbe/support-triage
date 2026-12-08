import { Fragment } from "react";
import { categoryLabel } from "#/lib/labels";
import { cn } from "#/lib/utils";

/** Rows = expected, columns = predicted. Cell shade is the row-normalised share (single-hue sequential). */
export function ConfusionMatrix({ labels, matrix }: { labels: string[]; matrix: number[][] }) {
	const n = labels.length;
	if (n === 0) return <p className="text-sm text-muted-foreground">No confusion data.</p>;
	return (
		<div className="overflow-x-auto pr-6" data-testid="confusion-matrix">
			<div
				className="grid min-w-fit gap-[2px] text-[11px]"
				style={{ gridTemplateColumns: `8.5rem repeat(${n}, minmax(2.25rem, 1fr))` }}
			>
				<div className="flex items-end pb-1 text-[10px] text-muted-foreground">expected ↓ · predicted →</div>
				{labels.map((l) => (
					<div
						key={`h-${l}`}
						className="flex h-20 items-end justify-center pb-1 text-muted-foreground"
						title={categoryLabel(l)}
					>
						<span className="origin-bottom-left translate-x-1/2 -rotate-45 whitespace-nowrap">
							{categoryLabel(l)}
						</span>
					</div>
				))}
				{labels.map((rowLabel, i) => {
					const row = matrix[i] ?? [];
					const total = row.reduce((a, b) => a + b, 0);
					return (
						<Fragment key={rowLabel}>
							<div className="flex items-center truncate pr-2 text-muted-foreground">
								{categoryLabel(rowLabel)}
							</div>
							{labels.map((colLabel, j) => {
								const v = row[j] ?? 0;
								const share = total ? v / total : 0;
								const diag = i === j;
								return (
									<div
										key={colLabel}
										data-testid="confusion-cell"
										title={`expected ${rowLabel}, predicted ${colLabel}: ${v} of ${total}`}
										className={cn(
											"relative grid h-9 place-items-center rounded-[3px] font-mono tabular-nums",
											v === 0 && "bg-muted/50 text-muted-foreground/40",
											diag && v > 0 && "ring-1 ring-inset ring-foreground/10",
										)}
										style={
											v > 0
												? {
														backgroundColor: `color-mix(in srgb, var(--chart-${diag ? 2 : 1}) ${Math.round(15 + share * 75)}%, var(--card))`,
														color: share > 0.55 ? "white" : undefined,
													}
												: undefined
										}
									>
										{v}
									</div>
								);
							})}
						</Fragment>
					);
				})}
			</div>
			<div className="mt-2 flex gap-4 text-[11px] text-muted-foreground">
				<span className="inline-flex items-center gap-1.5">
					<span className="size-2.5 rounded-sm bg-chart-2" /> correct
				</span>
				<span className="inline-flex items-center gap-1.5">
					<span className="size-2.5 rounded-sm bg-chart-1" /> misclassified
				</span>
				<span>shade = share of the expected row</span>
			</div>
		</div>
	);
}
