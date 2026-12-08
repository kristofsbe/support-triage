import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
	createColumnHelper,
	createSortedRowModel,
	rowSortingFeature,
	type SortingState,
	sortFn_basic,
	sortFn_text,
	tableFeatures,
	useTable,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown, Inbox as InboxIcon, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { metricsQuery, type TicketFilters, ticketsQuery } from "#/api/queries";
import { CATEGORIES, LANGUAGES, PRIORITIES, TICKET_STATUSES, type TicketSummary } from "#/api/types";
import {
	CategoryBadge,
	Flags,
	LanguagePill,
	PriorityIndicator,
	SlaTimer,
	StatusChip,
} from "#/components/badges";
import { FilterMenu } from "#/components/filter-menu";
import { Button } from "#/components/ui/button";
import { Input } from "#/components/ui/input";
import { Skeleton } from "#/components/ui/skeleton";
import { useNow } from "#/hooks/use-now";
import { formatMs, formatPct, formatUsd, relativeTime } from "#/lib/format";
import { cn } from "#/lib/utils";

const asList = (v: unknown): string[] | undefined => {
	if (v === undefined || v === null || v === "") return undefined;
	const arr = Array.isArray(v) ? v : String(v).split(",");
	const out = arr.map(String).filter(Boolean);
	return out.length ? out : undefined;
};

export const Route = createFileRoute("/")({
	validateSearch: (s: Record<string, unknown>): TicketFilters => ({
		status: asList(s.status),
		category: asList(s.category),
		priority: asList(s.priority),
		language: asList(s.language),
		q: typeof s.q === "string" && s.q ? s.q : undefined,
	}),
	component: InboxPage,
});

const features = tableFeatures({
	rowSortingFeature,
	sortedRowModel: createSortedRowModel(),
	sortFns: { text: sortFn_text, basic: sortFn_basic },
});
const col = createColumnHelper<typeof features, TicketSummary>();
const PRIORITY_RANK: Record<string, number> = { urgent: 0, high: 1, normal: 2, low: 3 };

function RelTime({ iso }: { iso: string }) {
	const now = useNow(5000);
	return (
		<span className="text-xs text-muted-foreground tabular-nums" title={new Date(iso).toLocaleString()}>
			{now ? relativeTime(iso, now) : ""}
		</span>
	);
}

const columns = col.columns([
	col.accessor("number", {
		header: "#",
		cell: (i) => <span className="font-mono text-xs text-muted-foreground">T-{i.getValue()}</span>,
		sortFn: "basic",
	}),
	col.accessor("received_at", {
		header: "Received",
		cell: (i) => <RelTime iso={i.getValue()} />,
		sortFn: "text",
		sortDescFirst: true,
	}),
	col.accessor((t) => t.from_name ?? t.from_email, {
		id: "from",
		header: "From",
		cell: (i) => (
			<div className="min-w-0 max-w-40">
				<div className="truncate text-[13px] font-medium">{i.getValue()}</div>
				{i.row.original.from_name && (
					<div className="truncate text-[11px] text-muted-foreground">{i.row.original.from_email}</div>
				)}
			</div>
		),
		sortFn: "text",
	}),
	col.accessor("subject", {
		header: "Subject",
		cell: (i) => (
			<div className="flex max-w-[19rem] min-w-0 items-center gap-2">
				<Link
					to="/tickets/$id"
					params={{ id: i.row.original.id }}
					className="truncate text-[13px] hover:underline"
					onClick={(e) => e.stopPropagation()}
				>
					{i.getValue() || <span className="text-muted-foreground italic">(no subject)</span>}
				</Link>
				<Flags vulnerable={i.row.original.vulnerable} attachments={i.row.original.has_attachments} />
			</div>
		),
		enableSorting: false,
	}),
	col.accessor("language", {
		header: "Lang",
		cell: (i) => <LanguagePill language={i.getValue()} />,
		enableSorting: false,
	}),
	col.accessor("category", {
		header: "Category",
		cell: (i) => <CategoryBadge category={i.getValue()} />,
		sortFn: "text",
		sortUndefined: "last",
	}),
	col.accessor((t) => (t.priority ? (PRIORITY_RANK[t.priority] ?? 9) : 9), {
		id: "priority",
		header: "Priority",
		cell: (i) => <PriorityIndicator priority={i.row.original.priority} />,
		sortFn: "basic",
	}),
	col.accessor("status", {
		header: "Status",
		cell: (i) => <StatusChip key={i.getValue()} status={i.getValue()} className="animate-in fade-in" />,
		sortFn: "text",
	}),
	col.accessor((t) => (t.sla_due_at ? Date.parse(t.sla_due_at) : Number.POSITIVE_INFINITY), {
		id: "sla",
		header: "SLA",
		cell: (i) => <SlaTimer dueAt={i.row.original.sla_due_at} status={i.row.original.status} />,
		sortFn: "basic",
	}),
]);

const EMPTY: TicketSummary[] = [];

/** Remember which ticket ids were already on screen so newly arrived rows can animate in. */
function useFreshIds(rows: TicketSummary[] | undefined) {
	const seen = useRef<Set<string> | null>(null);
	const [fresh, setFresh] = useState<Set<string>>(new Set());
	useEffect(() => {
		if (!rows) return;
		if (seen.current === null) {
			seen.current = new Set(rows.map((r) => r.id));
			return;
		}
		const known = seen.current;
		const added = rows.filter((r) => !known.has(r.id)).map((r) => r.id);
		if (added.length === 0) return;
		for (const id of added) known.add(id);
		setFresh((prev) => new Set([...prev, ...added]));
		const t = window.setTimeout(() => {
			setFresh((prev) => {
				const next = new Set(prev);
				for (const id of added) next.delete(id);
				return next;
			});
		}, 2600);
		return () => window.clearTimeout(t);
	}, [rows]);
	return fresh;
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
	return (
		<div className="min-w-24">
			<div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
			<div className={cn("mt-0.5 text-lg font-semibold tabular-nums", tone)}>{value}</div>
		</div>
	);
}

function MetricsStrip() {
	const { data: m } = useQuery(metricsQuery());
	return (
		<div className="flex flex-wrap gap-x-8 gap-y-3 border-b px-5 py-3">
			<Stat label="Tickets" value={m ? String(m.total) : "—"} />
			<Stat
				label="Auto-sent"
				value={formatPct(m?.auto_send_rate)}
				tone="text-emerald-600 dark:text-emerald-400"
			/>
			<Stat
				label="Needs review"
				value={m ? String(m.open_review) : "—"}
				tone="text-amber-600 dark:text-amber-400"
			/>
			<Stat label="Escalated" value={m ? String(m.escalated) : "—"} tone="text-red-600 dark:text-red-400" />
			<Stat label="Avg cost" value={formatUsd(m?.avg_cost_usd)} />
			<Stat
				label="Latency p50 / p95"
				value={m ? `${formatMs(m.p50_latency_ms)} / ${formatMs(m.p95_latency_ms)}` : "—"}
			/>
		</div>
	);
}

function InboxPage() {
	const search = Route.useSearch();
	const navigate = useNavigate({ from: "/" });
	const { data, isPending, error, isFetching } = useQuery(ticketsQuery(search));
	const [sorting, setSorting] = useState<SortingState>([]);
	const [q, setQ] = useState(search.q ?? "");
	const fresh = useFreshIds(data?.items);

	// Debounce the search box into the URL.
	useEffect(() => {
		const t = window.setTimeout(() => {
			if ((search.q ?? "") !== q)
				void navigate({ search: (s) => ({ ...s, q: q || undefined }), replace: true });
		}, 250);
		return () => window.clearTimeout(t);
	}, [q, search.q, navigate]);

	const table = useTable({
		features,
		columns,
		data: data?.items ?? EMPTY,
		getRowId: (r) => r.id,
		state: { sorting },
		onSortingChange: setSorting,
	});

	const setFilter = (key: keyof TicketFilters) => (v: string[]) =>
		void navigate({ search: (s) => ({ ...s, [key]: v.length ? v : undefined }) });
	const anyFilter = !!(search.status || search.category || search.priority || search.language || search.q);

	return (
		<div className="flex h-full flex-col">
			<MetricsStrip />
			<div className="flex flex-wrap items-center gap-2 px-5 py-3">
				<div className="relative">
					<Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
					<Input
						value={q}
						onChange={(e) => setQ(e.target.value)}
						placeholder="Search subject, sender, summary, number…"
						className="h-8 w-72 pl-8 text-[13px]"
						data-testid="inbox-search"
					/>
				</div>
				<FilterMenu
					label="Status"
					options={TICKET_STATUSES}
					selected={search.status ?? []}
					onChange={setFilter("status")}
					render={(s) => <StatusChip status={s} />}
				/>
				<FilterMenu
					label="Category"
					options={CATEGORIES}
					selected={search.category ?? []}
					onChange={setFilter("category")}
					render={(c) => <CategoryBadge category={c} />}
				/>
				<FilterMenu
					label="Priority"
					options={PRIORITIES}
					selected={search.priority ?? []}
					onChange={setFilter("priority")}
					render={(p) => <PriorityIndicator priority={p} />}
				/>
				<FilterMenu
					label="Language"
					options={LANGUAGES}
					selected={search.language ?? []}
					onChange={setFilter("language")}
					render={(l) => <LanguagePill language={l} />}
				/>
				{anyFilter && (
					<Button
						variant="ghost"
						size="sm"
						className="h-8 text-muted-foreground"
						onClick={() => {
							setQ("");
							void navigate({ search: {} });
						}}
					>
						<X className="size-3.5" /> Reset
					</Button>
				)}
				<span className="ml-auto text-xs text-muted-foreground tabular-nums">
					{isFetching && !isPending ? "Updating… " : ""}
					{data ? `${data.items.length} of ${data.total}` : ""}
				</span>
			</div>
			<div className="min-h-0 flex-1 overflow-auto border-t">
				<table className="w-full border-collapse text-left" data-testid="ticket-table">
					<thead className="sticky top-0 z-10 bg-background/95 backdrop-blur">
						{table.getHeaderGroups().map((hg) => (
							<tr key={hg.id} className="border-b">
								{hg.headers.map((h) => {
									const sorted = h.column.getIsSorted();
									const canSort = h.column.getCanSort();
									return (
										<th
											key={h.id}
											className="h-8 whitespace-nowrap px-2.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground first:pl-5"
										>
											{canSort ? (
												<button
													type="button"
													onClick={h.column.getToggleSortingHandler()}
													className="inline-flex items-center gap-1 uppercase hover:text-foreground"
												>
													<table.FlexRender header={h} />
													{sorted === "asc" ? (
														<ArrowUp className="size-3" />
													) : sorted === "desc" ? (
														<ArrowDown className="size-3" />
													) : (
														<ChevronsUpDown className="size-3 opacity-40" />
													)}
												</button>
											) : (
												<table.FlexRender header={h} />
											)}
										</th>
									);
								})}
							</tr>
						))}
					</thead>
					<tbody>
						{table.getRowModel().rows.map((row) => (
							<tr
								key={row.id}
								data-testid="ticket-row"
								data-ticket-id={row.id}
								onClick={() => void navigate({ to: "/tickets/$id", params: { id: row.id } })}
								className={cn(
									"h-11 cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/60",
									fresh.has(row.id) && "animate-row-in",
								)}
							>
								{row.getAllCells().map((cell) => (
									<td key={cell.id} className="whitespace-nowrap px-2.5 first:pl-5 last:pr-5">
										<table.FlexRender cell={cell} />
									</td>
								))}
							</tr>
						))}
					</tbody>
				</table>
				{isPending && (
					<div className="space-y-2 p-5">
						{Array.from({ length: 8 }, (_, i) => (
							// biome-ignore lint/suspicious/noArrayIndexKey: skeleton rows
							<Skeleton key={i} className="h-8 w-full" />
						))}
					</div>
				)}
				{error && <p className="p-5 text-sm text-destructive">Could not load tickets: {error.message}</p>}
				{data && data.items.length === 0 && (
					<div className="flex flex-col items-center gap-2 py-20 text-center text-muted-foreground">
						<InboxIcon className="size-8 opacity-40" />
						<p className="text-sm font-medium text-foreground">
							{anyFilter ? "No matching tickets" : "Inbox zero"}
						</p>
						<p className="text-xs">
							{anyFilter ? "Try clearing the filters." : "Press “Play demo” to stream 20 sample emails in."}
						</p>
					</div>
				)}
			</div>
		</div>
	);
}
