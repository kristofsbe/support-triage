import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "#/components/ui/button";
import { cn } from "#/lib/utils";

/** Inline error with a retry button, shown instead of skeletons/empty states when a query fails. */
export function ErrorBanner({
	title,
	error,
	onRetry,
	retrying,
	className,
}: {
	title: string;
	error?: Error | null;
	onRetry?: () => void;
	retrying?: boolean;
	className?: string;
}) {
	return (
		<div
			role="alert"
			data-testid="error-banner"
			className={cn(
				"flex items-start gap-3 rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2.5 text-sm text-red-800 dark:text-red-200",
				className,
			)}
		>
			<AlertTriangle className="mt-0.5 size-4 shrink-0" />
			<div className="min-w-0 flex-1">
				<p className="font-medium">{title}</p>
				{error?.message && <p className="mt-0.5 break-words text-xs opacity-85">{error.message}</p>}
			</div>
			{onRetry && (
				<Button
					type="button"
					size="xs"
					variant="outline"
					onClick={onRetry}
					disabled={retrying}
					data-testid="error-retry"
				>
					<RotateCw className={cn("size-3", retrying && "animate-spin")} />
					Retry
				</Button>
			)}
		</div>
	);
}
