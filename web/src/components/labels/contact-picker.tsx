import { Check, ChevronDown, HeartHandshake, Search, UserX } from "lucide-react";
import { useMemo, useState } from "react";
import type { ContactOption } from "#/api/types";
import { Button } from "#/components/ui/button";
import { Input } from "#/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "#/components/ui/popover";
import { cn } from "#/lib/utils";

export const NO_MATCH_LABEL = "No match / unknown sender";

function matches(c: ContactOption, q: string) {
	const s = q.trim().toLowerCase();
	return !s || `${c.id} ${c.name} ${c.email}`.toLowerCase().includes(s);
}

/** Searchable single-select of CRM contacts, plus "No match / unknown sender" (null). */
export function ContactPicker({
	id,
	value,
	contacts,
	onChange,
	disabled,
}: {
	id?: string;
	value: string | null;
	contacts: ContactOption[];
	onChange: (v: string | null) => void;
	disabled?: boolean;
}) {
	const [open, setOpen] = useState(false);
	const [q, setQ] = useState("");
	const current = contacts.find((c) => c.id === value);
	const shown = useMemo(() => contacts.filter((c) => matches(c, q)), [contacts, q]);
	const pick = (v: string | null) => {
		onChange(v);
		setOpen(false);
		setQ("");
	};
	const option = (key: string, selected: boolean, onPick: () => void, children: React.ReactNode) => (
		<button
			key={key}
			type="button"
			role="option"
			aria-selected={selected}
			onClick={onPick}
			className={cn(
				"flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[13px] hover:bg-accent focus-visible:bg-accent focus-visible:outline-none",
				selected && "bg-accent/60",
			)}
		>
			<Check className={cn("size-3.5 shrink-0", selected ? "opacity-100" : "opacity-0")} />
			{children}
		</button>
	);
	return (
		<Popover open={open} onOpenChange={setOpen}>
			<PopoverTrigger asChild>
				<Button
					id={id}
					type="button"
					variant="outline"
					disabled={disabled}
					data-testid="contact-picker"
					className="h-9 w-full justify-between font-normal"
				>
					<span className="flex min-w-0 items-center gap-2">
						{current ? (
							<>
								<span className="truncate">{current.name}</span>
								<span className="font-mono text-[11px] text-muted-foreground">{current.id}</span>
								{current.vulnerable && <HeartHandshake className="size-3.5 text-rose-500" />}
							</>
						) : value ? (
							<span className="font-mono text-xs">{value}</span>
						) : (
							<span className="flex items-center gap-1.5 text-muted-foreground">
								<UserX className="size-3.5" />
								{NO_MATCH_LABEL}
							</span>
						)}
					</span>
					<ChevronDown className="size-4 opacity-50" />
				</Button>
			</PopoverTrigger>
			<PopoverContent align="start" className="w-(--radix-popover-trigger-width) min-w-72 p-1.5">
				<div className="relative mb-1.5">
					<Search className="absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
					<Input
						autoFocus
						value={q}
						onChange={(e) => setQ(e.target.value)}
						placeholder="Search name, email or id…"
						className="h-8 pl-7 text-[13px]"
						aria-label="Search contacts"
						data-testid="contact-search"
					/>
				</div>
				<div role="listbox" aria-label="CRM contacts" className="max-h-64 overflow-y-auto">
					{option(
						"none",
						value === null,
						() => pick(null),
						<span className="flex items-center gap-1.5 text-muted-foreground">
							<UserX className="size-3.5" /> {NO_MATCH_LABEL}
						</span>,
					)}
					{shown.map((c) =>
						option(
							c.id,
							c.id === value,
							() => pick(c.id),
							<span className="flex min-w-0 flex-1 items-center gap-2">
								<span className="min-w-0 flex-1">
									<span className="block truncate">{c.name}</span>
									<span className="block truncate text-[11px] text-muted-foreground">{c.email}</span>
								</span>
								{c.vulnerable && (
									<HeartHandshake className="size-3.5 shrink-0 text-rose-500" aria-label="Vulnerable" />
								)}
								<span className="font-mono text-[10.5px] text-muted-foreground">{c.id}</span>
							</span>,
						),
					)}
					{shown.length === 0 && (
						<p className="px-2 py-3 text-xs text-muted-foreground">No contacts match.</p>
					)}
				</div>
			</PopoverContent>
		</Popover>
	);
}
