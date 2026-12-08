import { ChevronDown, X } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "#/components/ui/button";
import {
	DropdownMenu,
	DropdownMenuCheckboxItem,
	DropdownMenuContent,
	DropdownMenuLabel,
	DropdownMenuSeparator,
	DropdownMenuTrigger,
} from "#/components/ui/dropdown-menu";
import { cn } from "#/lib/utils";

export function FilterMenu({
	label,
	options,
	selected,
	onChange,
	render,
}: {
	label: string;
	options: readonly string[];
	selected: string[];
	onChange: (next: string[]) => void;
	render?: (value: string) => ReactNode;
}) {
	const active = selected.length > 0;
	return (
		<DropdownMenu>
			<DropdownMenuTrigger asChild>
				<Button
					variant="outline"
					size="sm"
					className={cn("h-8 gap-1.5 border-dashed font-normal", active && "border-solid bg-accent")}
					data-testid={`filter-${label.toLowerCase()}`}
				>
					{label}
					{active && (
						<span className="rounded bg-primary/15 px-1 font-mono text-[11px] text-primary">
							{selected.length}
						</span>
					)}
					<ChevronDown className="size-3.5 opacity-60" />
				</Button>
			</DropdownMenuTrigger>
			<DropdownMenuContent align="start" className="min-w-48">
				<DropdownMenuLabel className="text-xs text-muted-foreground">{label}</DropdownMenuLabel>
				{options.map((o) => (
					<DropdownMenuCheckboxItem
						key={o}
						checked={selected.includes(o)}
						onSelect={(e) => e.preventDefault()}
						onCheckedChange={(c) => onChange(c ? [...selected, o] : selected.filter((x) => x !== o))}
					>
						{render ? render(o) : o}
					</DropdownMenuCheckboxItem>
				))}
				{active && (
					<>
						<DropdownMenuSeparator />
						<DropdownMenuCheckboxItem checked={false} onSelect={() => onChange([])}>
							<X className="size-3.5" /> Clear
						</DropdownMenuCheckboxItem>
					</>
				)}
			</DropdownMenuContent>
		</DropdownMenu>
	);
}
