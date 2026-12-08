import { AlertOctagon, RotateCw } from "lucide-react";
import type { TicketDetail } from "#/api/types";
import { Button } from "#/components/ui/button";
import { useRetry } from "#/hooks/use-decision";
import { cn } from "#/lib/utils";

/** Error of a failed triage run plus a button to re-run it. */
export function FailedBanner({ ticket, className }: { ticket: TicketDetail; className?: string }) {
	const retry = useRetry();
	return (
		<div
			role="alert"
			data-testid="failed-banner"
			className={cn(
				"flex items-start gap-3 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2.5 text-sm text-red-800 dark:text-red-200",
				className,
			)}
		>
			<AlertOctagon className="mt-0.5 size-4 shrink-0" />
			<div className="min-w-0 flex-1">
				<p className="font-medium">Triage failed</p>
				<p className="mt-0.5 whitespace-pre-wrap break-words font-mono text-xs opacity-85">
					{ticket.error || "No error message recorded."}
				</p>
			</div>
			<Button
				type="button"
				size="sm"
				variant="outline"
				className="h-7"
				disabled={retry.isPending}
				onClick={() => retry.mutate({ id: ticket.id, label: `T-${ticket.number} · ${ticket.subject}` })}
				data-testid="retry-button"
			>
				<RotateCw className={cn("size-3.5", retry.isPending && "animate-spin")} />
				{retry.isPending ? "Retrying…" : "Retry triage"}
			</Button>
		</div>
	);
}
