import { History } from "lucide-react";
import type { LabelHistoryEntry } from "#/api/types";
import { Section } from "#/components/section";
import { formatDateTime } from "#/lib/format";
import { cn } from "#/lib/utils";

const show = (v: unknown) =>
	v === null || v === undefined ? "null" : typeof v === "string" ? `"${v}"` : JSON.stringify(v);

export function LabelHistory({ history }: { history: LabelHistoryEntry[] }) {
	const rows = [...history].reverse();
	return (
		<Section title="Edit history" icon={<History />} data-testid="label-history">
			{rows.length === 0 ? (
				<p className="text-[13px] text-muted-foreground">Not reviewed yet — no confirmations or edits.</p>
			) : (
				<ol className="space-y-2.5">
					{rows.map((h, i) => {
						const diff = Object.entries(h.diff ?? {}) as [string, { from?: unknown; to?: unknown }][];
						return (
							// biome-ignore lint/suspicious/noArrayIndexKey: history rows have no id of their own
							<li key={`${h.at}-${i}`} className="text-[13px]" data-testid="history-entry">
								<div className="flex flex-wrap items-center gap-2">
									<span
										className={cn(
											"rounded px-1.5 py-px text-[11px] font-semibold uppercase tracking-wide",
											h.action === "edit"
												? "bg-sky-500/12 text-sky-700 dark:text-sky-300"
												: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
										)}
									>
										{h.action === "edit" ? "Edited" : "Confirmed"}
									</span>
									<span className="font-medium">{h.by}</span>
									<span className="text-xs text-muted-foreground" title={h.at}>
										{formatDateTime(h.at)}
									</span>
								</div>
								{diff.length > 0 && (
									<ul className="mt-1 space-y-0.5 border-l-2 pl-2.5 font-mono text-[11px]">
										{diff.map(([k, d]) => (
											<li key={k} className="break-all">
												<span className="text-muted-foreground">{k}:</span>{" "}
												<span className="text-red-600 line-through dark:text-red-400">{show(d?.from)}</span> →{" "}
												<span className="text-emerald-700 dark:text-emerald-400">{show(d?.to)}</span>
											</li>
										))}
									</ul>
								)}
							</li>
						);
					})}
				</ol>
			)}
		</Section>
	);
}
