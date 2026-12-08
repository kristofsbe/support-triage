import type { ReactNode } from "react";
import { cn } from "#/lib/utils";

/** A calm bordered panel with a small uppercase title (Linear-style). */
export function Section({
	title,
	icon,
	actions,
	children,
	className,
	bodyClassName,
	...rest
}: {
	title: ReactNode;
	icon?: ReactNode;
	actions?: ReactNode;
	children: ReactNode;
	className?: string;
	bodyClassName?: string;
	"data-testid"?: string;
}) {
	return (
		<section className={cn("rounded-lg border bg-card", className)} {...rest}>
			<header className="flex h-9 items-center gap-2 border-b px-3.5">
				{icon && <span className="text-muted-foreground [&>svg]:size-3.5">{icon}</span>}
				<h2 className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</h2>
				{actions && <div className="ml-auto flex items-center gap-1.5">{actions}</div>}
			</header>
			<div className={cn("p-3.5", bodyClassName)}>{children}</div>
		</section>
	);
}

export function KV({
	label,
	children,
	className,
}: {
	label: ReactNode;
	children: ReactNode;
	className?: string;
}) {
	return (
		<div className={cn("grid grid-cols-[7.5rem_minmax(0,1fr)] items-baseline gap-3 py-1", className)}>
			<dt className="text-xs text-muted-foreground">{label}</dt>
			<dd className="min-w-0 text-[13px]">{children}</dd>
		</div>
	);
}
