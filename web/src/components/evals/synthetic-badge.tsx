import { FlaskConical } from "lucide-react";
import { cn } from "#/lib/utils";

/** Shown wherever a report with `synthetic: true` (fake mode / sample data) is displayed. */
export function SyntheticBadge({ className }: { className?: string }) {
	return (
		<span
			data-testid="synthetic-badge"
			title="Produced by the deterministic fake LLM or sample data. These numbers say nothing about model quality."
			className={cn(
				"inline-flex items-center gap-1 rounded-md border border-amber-500/40 bg-amber-500/12 px-1.5 py-0.5 font-mono text-[10.5px] font-semibold uppercase tracking-wide text-amber-800 dark:text-amber-300",
				className,
			)}
		>
			<FlaskConical className="size-3" />
			Synthetic / fake mode — not a result
		</span>
	);
}
