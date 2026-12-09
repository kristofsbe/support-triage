import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { AlertTriangle, CheckCircle2, Circle, Lock, ShieldAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { ApiError } from "#/api/client";
import { confirmLabel, keys, labelMetaQuery, labelQuery, labelsQuery, saveLabel } from "#/api/queries";
import type { ExpectedLabels, LabelDetail, LabelList, LabelSummary } from "#/api/types";
import { CategoryBadge, LanguagePill, PriorityIndicator } from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { FilterMenu } from "#/components/filter-menu";
import { LabelEditor, type LabelEditorHandle } from "#/components/labels/label-editor";
import { Skeleton } from "#/components/ui/skeleton";
import { Switch } from "#/components/ui/switch";
import {
	confirmBlock,
	filterItems,
	formatProgress,
	type LabelFilters,
	labelCommand,
	nextUnreviewed,
	stepId,
} from "#/lib/label-review";
import { categoryLabel, LANGUAGE_META, routeLabel } from "#/lib/labels";
import { overlayOpen } from "#/lib/review-shortcuts";
import { cn } from "#/lib/utils";

interface LabelSearch extends LabelFilters {
	id?: string;
}

const asList = (v: unknown): string[] | undefined => {
	if (v === undefined || v === null || v === "") return undefined;
	const arr = Array.isArray(v) ? v : String(v).split(",");
	const out = arr.map(String).filter(Boolean);
	return out.length ? out : undefined;
};

export const Route = createFileRoute("/evals/labels")({
	validateSearch: (s: Record<string, unknown>): LabelSearch => ({
		id: typeof s.id === "string" && s.id ? s.id : undefined,
		unreviewed: s.unreviewed === true || s.unreviewed === "true" || s.unreviewed === 1 ? true : undefined,
		category: asList(s.category),
		language: asList(s.language),
	}),
	component: LabelsPage,
});

const SHORTCUTS: [string, string][] = [
	["j", "next"],
	["k", "previous"],
	["c", "confirm"],
	["u", "unreviewed only"],
	["esc", "leave field"],
];

const READ_ONLY_HINT = "Read-only. Run `just labels` to enable editing (dev only).";

function ReadOnlyBanner() {
	return (
		<div
			role="status"
			data-testid="labels-readonly-banner"
			className="flex items-center gap-2 border-b border-amber-500/40 bg-amber-500/10 px-5 py-2 text-[13px] text-amber-900 dark:text-amber-200"
		>
			<Lock className="size-3.5 shrink-0" />
			<span>
				<span className="font-semibold">Read-only.</span> Run{" "}
				<code className="rounded bg-amber-500/15 px-1 py-px font-mono text-xs">just labels</code> to enable
				editing (dev only).
			</span>
		</div>
	);
}

function Progress({ reviewed, total }: { reviewed: number; total: number }) {
	const p = formatProgress(reviewed, total);
	return (
		<div className="space-y-1.5 border-b px-4 py-3" data-testid="label-progress">
			<div className="flex items-baseline justify-between text-xs">
				<span className="font-semibold tabular-nums" data-testid="label-progress-text">
					{p.label}
				</span>
				<span className="text-muted-foreground tabular-nums">{p.pct}%</span>
			</div>
			<div
				className="h-1.5 overflow-hidden rounded-full bg-muted"
				role="progressbar"
				aria-valuemin={0}
				aria-valuemax={total}
				aria-valuenow={reviewed}
				aria-label="Labels reviewed"
			>
				<div
					className={cn(
						"h-full rounded-full transition-[width]",
						p.pct === 100 ? "bg-emerald-500" : "bg-primary",
					)}
					style={{ width: `${p.pct}%` }}
				/>
			</div>
		</div>
	);
}

function ListItem({
	item,
	selected,
	onSelect,
}: {
	item: LabelSummary;
	selected: boolean;
	onSelect: () => void;
}) {
	const ref = useRef<HTMLButtonElement>(null);
	useEffect(() => {
		if (selected) ref.current?.scrollIntoView({ block: "nearest" });
	}, [selected]);
	const disagreements = item.disagreements ?? [];
	return (
		<button
			ref={ref}
			type="button"
			onClick={onSelect}
			data-testid="label-item"
			data-item-id={item.id}
			data-selected={selected}
			data-reviewed={item.reviewed}
			className={cn(
				"block w-full border-b border-l-2 border-l-transparent px-4 py-2.5 text-left transition-colors hover:bg-accent/50",
				selected && "border-l-primary bg-accent",
			)}
		>
			<div className="flex items-center gap-2">
				{item.reviewed ? (
					<CheckCircle2
						className="size-3.5 shrink-0 text-emerald-500"
						aria-label="Reviewed"
						data-testid="label-item-reviewed"
					/>
				) : (
					<Circle className="size-3.5 shrink-0 text-muted-foreground/50" aria-label="Not reviewed" />
				)}
				<span className="font-mono text-xs text-muted-foreground">{item.id}</span>
				{item.safety && <ShieldAlert className="size-3.5 shrink-0 text-red-500" aria-label="Safety" />}
				<span className="min-w-0 flex-1 truncate text-[13px] font-medium">
					{item.subject || "(no subject)"}
				</span>
				{disagreements.length > 0 && (
					<span
						data-testid="label-item-disagree"
						title={`Disagrees with the label (category or route): ${disagreements.join(", ")}`}
						className="inline-flex items-center gap-0.5 rounded bg-red-500/12 px-1 py-px text-[10.5px] font-semibold text-red-700 dark:text-red-300"
					>
						<AlertTriangle className="size-3" />
						{disagreements.length}
					</span>
				)}
			</div>
			<div className="mt-1.5 flex flex-wrap items-center gap-2 pl-5.5">
				<LanguagePill language={item.language} />
				<CategoryBadge category={item.category} />
				<PriorityIndicator priority={item.priority} />
				<span className="text-xs text-muted-foreground">→ {routeLabel(item.expected_route)}</span>
			</div>
		</button>
	);
}

/** Apply a saved/confirmed item to the cached list so the ✓ and progress update before the refetch. */
function patchList(prev: LabelList | undefined, d: LabelDetail): LabelList | undefined {
	if (!prev) return prev;
	const items = prev.items.map((i) =>
		i.id === d.id
			? {
					...i,
					category: d.expected.category,
					priority: d.expected.priority,
					language: d.expected.language,
					expected_route: d.expected.expected_route,
					safety: d.expected.safety,
					reviewed: d.reviewed,
				}
			: i,
	);
	return { ...prev, items, reviewed: items.filter((i) => i.reviewed).length };
}

function LabelsPage() {
	const search = Route.useSearch();
	const navigate = useNavigate({ from: "/evals/labels" });
	const qc = useQueryClient();
	const list = useQuery(labelsQuery());
	const meta = useQuery(labelMetaQuery());
	const [forbidden, setForbidden] = useState(false);
	const editorRef = useRef<LabelEditorHandle | null>(null);

	const { unreviewed, category, language } = search;
	const filters: LabelFilters = useMemo(
		() => ({ unreviewed, category, language }),
		[unreviewed, category, language],
	);
	const items = useMemo(() => filterItems(list.data?.items ?? [], filters), [list.data, filters]);
	const selectedId = search.id ?? items[0]?.id ?? null;
	const detail = useQuery({ ...labelQuery(selectedId ?? ""), enabled: !!selectedId });
	const readOnly = forbidden || list.data?.editing_enabled === false || meta.data?.editing_enabled === false;

	const setSearch = (patch: Partial<LabelSearch>, replace = false) =>
		void navigate({ search: (prev) => ({ ...prev, ...patch }), replace });
	const select = (id: string | undefined) => {
		if (id && id !== selectedId) setSearch({ id }, true);
	};
	const leaveOk = () =>
		!editorRef.current?.isDirty() || window.confirm("Discard your unsaved label changes for this item?");

	const onError = (e: Error) => {
		if (e instanceof ApiError && e.status === 403) {
			setForbidden(true);
			toast.error("Label editing is off", { description: READ_ONLY_HINT });
			return;
		}
		toast.error("Could not save the labels", { description: e.message });
	};
	const onDone = (d: LabelDetail, verb: string) => {
		qc.setQueryData(keys.label(d.id), d);
		qc.setQueryData<LabelList>(keys.labelList, (prev) => patchList(prev, d));
		void qc.invalidateQueries({ queryKey: keys.labels });
		const next = nextUnreviewed(items, d.id);
		toast.success(`${d.id} ${verb}`, {
			description: next ? `Next: ${next.id}` : "No unreviewed items left in this view.",
		});
		if (next) setSearch({ id: next.id }, true);
	};
	const confirm = useMutation({
		mutationFn: confirmLabel,
		onSuccess: (d) => onDone(d, "confirmed"),
		onError,
	});
	const save = useMutation({
		mutationFn: ({ id, expected }: { id: string; expected: ExpectedLabels }) => saveLabel(id, expected),
		onSuccess: (d) => onDone(d, "saved"),
		onError,
	});
	const busy = confirm.isPending || save.isPending;

	const tryConfirm = () => {
		if (!selectedId) return;
		const blocked = confirmBlock({
			readOnly,
			dirty: editorRef.current?.isDirty() ?? false,
			busy,
			loaded: detail.data?.id === selectedId,
		});
		if (blocked) {
			toast.warning(blocked, { id: "labels-shortcut-blocked" });
			return;
		}
		confirm.mutate(selectedId);
	};

	useEffect(() => {
		const onKey = (e: KeyboardEvent) => {
			const command = labelCommand(e, { overlayOpen: overlayOpen(), readOnly });
			if (!command) return;
			switch (command) {
				case "blur":
					(e.target as HTMLElement).blur();
					return;
				case "next":
				case "prev": {
					if (editorRef.current?.isDirty()) {
						toast.warning("Unsaved label changes — Save changes or Reset first", {
							id: "labels-shortcut-blocked",
						});
						break;
					}
					select(stepId(items, selectedId, command === "next" ? 1 : -1));
					break;
				}
				case "confirm":
					tryConfirm();
					break;
				case "toggleUnreviewed":
					setSearch({ unreviewed: search.unreviewed ? undefined : true }, true);
					break;
			}
			e.preventDefault();
		};
		window.addEventListener("keydown", onKey);
		return () => window.removeEventListener("keydown", onKey);
	});

	const total = list.data?.total ?? 0;
	const filtered = !!(filters.unreviewed || filters.category?.length || filters.language?.length);

	return (
		<div className="flex h-full flex-col" data-testid="labels-page" data-read-only={readOnly}>
			{readOnly && list.data && <ReadOnlyBanner />}
			<div className="flex min-h-0 flex-1">
				<div className="flex w-[360px] shrink-0 flex-col border-r">
					{list.data && <Progress reviewed={list.data.reviewed} total={total} />}
					<Link
						to="/evals/check"
						search={{ id: selectedId ?? undefined }}
						className="border-b px-4 py-2 text-xs font-medium text-primary hover:underline"
						data-testid="labels-quick-check-link"
					>
						← Quick check (only the five judgment calls)
					</Link>
					<div className="flex flex-wrap items-center gap-2 border-b px-4 py-2">
						<label
							htmlFor="unreviewed-only"
							className="flex basis-full items-center gap-2 text-xs text-muted-foreground"
						>
							<Switch
								id="unreviewed-only"
								data-testid="unreviewed-only"
								checked={!!search.unreviewed}
								onCheckedChange={(v) => setSearch({ unreviewed: v ? true : undefined }, true)}
								className="scale-90"
							/>
							Unreviewed only
						</label>
						<FilterMenu
							label="Category"
							options={meta.data?.categories ?? []}
							selected={search.category ?? []}
							onChange={(v) => setSearch({ category: v.length ? v : undefined }, true)}
							render={(c) => <CategoryBadge category={c} />}
						/>
						<FilterMenu
							label="Language"
							options={meta.data?.languages ?? []}
							selected={search.language ?? []}
							onChange={(v) => setSearch({ language: v.length ? v : undefined }, true)}
							render={(l) => LANGUAGE_META[l]?.name ?? l}
						/>
					</div>
					{filtered && list.data && (
						<div className="border-b px-4 py-1.5 text-[11px] text-muted-foreground">
							{items.length} of {total} shown
							{search.category?.length ? ` · ${search.category.map(categoryLabel).join(", ")}` : ""}
						</div>
					)}
					<div className="min-h-0 flex-1 overflow-y-auto" data-testid="label-list">
						{list.error && (
							<ErrorBanner
								className="m-3"
								title="Could not load the eval labels"
								error={list.error}
								onRetry={() => void list.refetch()}
								retrying={list.isFetching}
							/>
						)}
						{list.isPending &&
							Array.from({ length: 8 }, (_, i) => (
								// biome-ignore lint/suspicious/noArrayIndexKey: skeleton rows
								<Skeleton key={i} className="m-3 h-14" />
							))}
						{items.map((i) => (
							<ListItem
								key={i.id}
								item={i}
								selected={i.id === selectedId}
								onSelect={() => {
									if (i.id !== selectedId && leaveOk()) select(i.id);
								}}
							/>
						))}
						{list.data && items.length === 0 && (
							<div className="flex flex-col items-center gap-2 px-6 py-16 text-center text-muted-foreground">
								<CheckCircle2 className="size-8 text-emerald-500/70" />
								<p className="text-sm font-medium text-foreground">
									{total === 0 ? "No eval items" : "Nothing matches these filters"}
								</p>
								{search.unreviewed && total > 0 && (
									<p className="text-xs">Every item here has been reviewed.</p>
								)}
							</div>
						)}
					</div>
					<div
						className="flex flex-wrap gap-x-3 gap-y-1.5 border-t px-4 py-2.5"
						data-testid="shortcut-legend"
					>
						{SHORTCUTS.filter(([k]) => !(readOnly && k === "c")).map(([k, label]) => (
							<span key={k} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
								<kbd>{k}</kbd> {label}
							</span>
						))}
					</div>
				</div>
				<div className="min-w-0 flex-1 overflow-y-auto">
					{detail.error && !detail.data ? (
						<div className="p-5">
							<ErrorBanner
								title={`Could not load ${selectedId}`}
								error={detail.error}
								onRetry={() => void detail.refetch()}
								retrying={detail.isFetching}
							/>
						</div>
					) : meta.error ? (
						<div className="p-5">
							<ErrorBanner
								title="Could not load the label vocabulary"
								error={meta.error}
								onRetry={() => void meta.refetch()}
								retrying={meta.isFetching}
							/>
						</div>
					) : detail.data && meta.data && detail.data.id === selectedId ? (
						<LabelEditor
							key={`${detail.data.id}-${JSON.stringify(detail.data.expected)}-${detail.data.reviewed}`}
							detail={detail.data}
							meta={meta.data}
							readOnly={readOnly}
							busy={busy}
							handleRef={editorRef}
							onConfirm={tryConfirm}
							onSave={(expected) => save.mutate({ id: detail.data.id, expected })}
						/>
					) : selectedId ? (
						<div className="space-y-3 p-5">
							<Skeleton className="h-6 w-1/3" />
							<div className="grid grid-cols-2 gap-4">
								<Skeleton className="h-96" />
								<Skeleton className="h-96" />
							</div>
						</div>
					) : (
						!list.isPending && (
							<div className="grid h-full place-items-center text-sm text-muted-foreground">
								Nothing selected
							</div>
						)
					)}
				</div>
			</div>
		</div>
	);
}
