import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { CheckCircle2, ExternalLink, ShieldAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { keys, reviewQuery, settingsQuery, ticketQuery } from "#/api/queries";
import type { TicketDetail, TicketSummary } from "#/api/types";
import {
	CategoryBadge,
	ConfidenceBar,
	Flags,
	LanguagePill,
	PriorityIndicator,
	ReasonChips,
	SlaTimer,
	StatusChip,
} from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { KbArticleSheet } from "#/components/kb-article-sheet";
import { Section } from "#/components/section";
import { DraftEditor, type DraftEditorHandle } from "#/components/ticket/draft-editor";
import { FailedBanner } from "#/components/ticket/failed-banner";
import { Skeleton } from "#/components/ui/skeleton";
import { type DecisionAction, useDecision } from "#/hooks/use-decision";
import { formatDateTime } from "#/lib/format";
import { decisionBlock, overlayOpen, reviewCommand } from "#/lib/review-shortcuts";
import { cn } from "#/lib/utils";

export const Route = createFileRoute("/review")({ component: ReviewPage });

const SHORTCUTS: [string, string][] = [
	["j", "next"],
	["k", "previous"],
	["a", "approve & send"],
	["e", "edit draft"],
	["r", "reject"],
	["↵", "open ticket"],
	["esc", "leave editor"],
];

function QueueItem({ t, selected, onSelect }: { t: TicketSummary; selected: boolean; onSelect: () => void }) {
	const ref = useRef<HTMLButtonElement>(null);
	useEffect(() => {
		if (selected) ref.current?.scrollIntoView({ block: "nearest" });
	}, [selected]);
	return (
		<button
			ref={ref}
			type="button"
			onClick={onSelect}
			data-testid="review-item"
			data-ticket-id={t.id}
			data-selected={selected}
			className={cn(
				"block w-full border-b border-l-2 border-l-transparent px-4 py-2.5 text-left transition-colors hover:bg-accent/50",
				selected && "border-l-primary bg-accent",
			)}
		>
			<div className="flex items-center gap-2">
				{t.safety && <ShieldAlert className="size-3.5 shrink-0 text-red-500" />}
				<span className="min-w-0 flex-1 truncate text-[13px] font-medium">{t.subject || "(no subject)"}</span>
				<SlaTimer dueAt={t.sla_due_at} status={t.status} />
			</div>
			<div className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
				<span className="font-mono">T-{t.number}</span>
				<span className="min-w-0 flex-1 truncate">{t.from_name ?? t.from_email}</span>
				<Flags vulnerable={t.vulnerable} attachments={t.has_attachments} />
				<LanguagePill language={t.language} />
			</div>
			<div className="mt-1.5 flex items-center gap-2">
				<CategoryBadge category={t.category} />
				<PriorityIndicator priority={t.priority} />
				{(t.status === "escalated" || t.status === "failed") && <StatusChip status={t.status} />}
			</div>
		</button>
	);
}

function Preview({
	id,
	onDecide,
	busy,
	textareaRef,
	handleRef,
}: {
	id: string;
	onDecide: (action: DecisionAction, reply?: string) => void;
	busy: boolean;
	textareaRef: React.RefObject<HTMLTextAreaElement | null>;
	handleRef: React.RefObject<DraftEditorHandle | null>;
}) {
	const { data: t, error, refetch, isFetching } = useQuery(ticketQuery(id));
	const { data: settings } = useQuery(settingsQuery());
	const [article, setArticle] = useState<string | null>(null);
	if (!t && error)
		return (
			<div className="p-5">
				<ErrorBanner
					title="Could not load this ticket"
					error={error}
					onRetry={() => void refetch()}
					retrying={isFetching}
				/>
			</div>
		);
	if (!t)
		return (
			<div className="space-y-3 p-5">
				<Skeleton className="h-6 w-2/3" />
				<Skeleton className="h-40" />
				<Skeleton className="h-64" />
			</div>
		);
	return (
		<div className="space-y-4 p-5" data-testid="review-preview">
			<div className="flex items-start gap-3">
				<div className="min-w-0 flex-1">
					<div className="flex items-center gap-2 text-xs text-muted-foreground">
						<span className="font-mono">T-{t.number}</span>
						<span>·</span>
						<span>{t.from_name ?? t.from_email}</span>
						<span>·</span>
						<span>{formatDateTime(t.received_at)}</span>
					</div>
					<h2 className="mt-0.5 text-base font-semibold">{t.subject || "(no subject)"}</h2>
				</div>
				<Link
					to="/tickets/$id"
					params={{ id: t.id }}
					className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
				>
					Open ticket <ExternalLink className="size-3" />
				</Link>
			</div>
			{t.status === "failed" && <FailedBanner ticket={t} />}
			<Section title="Why it needs a human" bodyClassName="space-y-2.5">
				<ReasonChips reasons={t.reasons ?? []} hints={t.hints} />
				<div className="flex items-center gap-3">
					<span className="text-xs text-muted-foreground">Confidence</span>
					<ConfidenceBar value={t.confidence} threshold={settings?.auto_send_threshold} className="w-56" />
				</div>
				{t.summary_en && <p className="text-[13px] leading-relaxed text-foreground/85">{t.summary_en}</p>}
			</Section>
			<details className="group rounded-lg border bg-card">
				<summary className="cursor-pointer list-none px-3.5 py-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
					Original email
				</summary>
				<pre className="max-h-72 overflow-auto whitespace-pre-wrap border-t px-3.5 py-3 font-sans text-[13px] leading-relaxed">
					{t.body}
				</pre>
			</details>
			<DraftEditor
				key={`${t.id}-${t.draft_reply ?? ""}`}
				ticket={t}
				compact
				busy={busy}
				onOpenArticle={setArticle}
				onDecide={onDecide}
				textareaRef={textareaRef}
				handleRef={handleRef}
			/>
			<KbArticleSheet articleId={article} onClose={() => setArticle(null)} />
		</div>
	);
}

function ReviewPage() {
	const navigate = useNavigate();
	const qc = useQueryClient();
	const { data, isPending, error, refetch, isFetching } = useQuery(reviewQuery());
	// Hide decided tickets immediately; the server drops them once the worker has resumed the workflow.
	const [decided, setDecided] = useState<Set<string>>(new Set());
	const items = useMemo(() => (data?.items ?? []).filter((t) => !decided.has(t.id)), [data, decided]);
	const [selectedId, setSelectedId] = useState<string | null>(null);
	const textareaRef = useRef<HTMLTextAreaElement | null>(null);
	const editorRef = useRef<DraftEditorHandle | null>(null);
	const decision = useDecision();

	const index = Math.max(
		0,
		items.findIndex((t) => t.id === selectedId),
	);
	const selected = items[index];

	// Keep a valid selection as the queue changes.
	useEffect(() => {
		if (items.length && !items.some((t) => t.id === selectedId)) setSelectedId(items[0]?.id ?? null);
	}, [items, selectedId]);

	// Forget decided ids once the server no longer returns them.
	useEffect(() => {
		if (!data) return;
		const live = new Set(data.items.map((t) => t.id));
		setDecided((prev) => {
			const next = new Set([...prev].filter((id) => live.has(id)));
			return next.size === prev.size ? prev : next;
		});
	}, [data]);

	const act = (t: TicketSummary | undefined, action: DecisionAction, reply?: string) => {
		if (!t || decision.isPending) return;
		const nextId = items[index + 1]?.id ?? items[index - 1]?.id ?? null;
		decision.mutate(
			{ id: t.id, action, reply, label: `T-${t.number} · ${t.subject}` },
			{
				onSuccess: () => {
					setDecided((prev) => new Set(prev).add(t.id));
					setSelectedId(nextId);
				},
			},
		);
	};

	/** Keyboard decisions go through the same gates as the buttons in the draft editor. */
	const actFromKeyboard = (action: "approve" | "reject") => {
		if (!selected || decision.isPending) return;
		const detail = qc.getQueryData<TicketDetail>(keys.ticket(selected.id));
		const blocked = decisionBlock(action, detail, { edited: editorRef.current?.isEdited() ?? false });
		if (blocked) {
			toast.warning(blocked, { id: "review-shortcut-blocked" });
			return;
		}
		act(selected, action);
	};

	useEffect(() => {
		const onKey = (e: KeyboardEvent) => {
			const command = reviewCommand(e, { overlayOpen: overlayOpen() });
			if (!command) return;
			const move = (d: number) => {
				const next = items[Math.min(items.length - 1, Math.max(0, index + d))];
				if (next) setSelectedId(next.id);
			};
			switch (command) {
				case "blur":
					(e.target as HTMLElement).blur();
					return;
				case "next":
					move(1);
					break;
				case "prev":
					move(-1);
					break;
				case "approve":
					actFromKeyboard("approve");
					break;
				case "reject":
					actFromKeyboard("reject");
					break;
				case "edit":
					textareaRef.current?.focus();
					break;
				case "open":
					if (selected) void navigate({ to: "/tickets/$id", params: { id: selected.id } });
					break;
			}
			e.preventDefault();
		};
		window.addEventListener("keydown", onKey);
		return () => window.removeEventListener("keydown", onKey);
	});

	return (
		<div className="flex h-full">
			<div className="flex w-[400px] shrink-0 flex-col border-r">
				<div className="flex items-center justify-between border-b px-4 py-2.5">
					<span className="text-xs text-muted-foreground">
						<span className="font-semibold text-foreground tabular-nums">{items.length}</span> waiting ·
						sorted by SLA risk
					</span>
				</div>
				<div className="min-h-0 flex-1 overflow-y-auto" data-testid="review-list">
					{error && (
						<ErrorBanner
							className="m-3"
							title="Could not load the review queue"
							error={error}
							onRetry={() => void refetch()}
							retrying={isFetching}
						/>
					)}
					{isPending &&
						Array.from({ length: 6 }, (_, i) => (
							// biome-ignore lint/suspicious/noArrayIndexKey: skeleton rows
							<Skeleton key={i} className="m-3 h-16" />
						))}
					{items.map((t) => (
						<QueueItem
							key={t.id}
							t={t}
							selected={t.id === selected?.id}
							onSelect={() => setSelectedId(t.id)}
						/>
					))}
					{!isPending && !error && items.length === 0 && (
						<div className="flex flex-col items-center gap-2 px-6 py-20 text-center text-muted-foreground">
							<CheckCircle2 className="size-8 text-emerald-500/70" />
							<p className="text-sm font-medium text-foreground">Queue is empty</p>
							<p className="text-xs">Everything that needs a human has been handled.</p>
						</div>
					)}
				</div>
				<div className="flex flex-wrap gap-x-3 gap-y-1.5 border-t px-4 py-2.5" data-testid="shortcut-legend">
					{SHORTCUTS.map(([k, label]) => (
						<span key={k} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
							<kbd>{k}</kbd> {label}
						</span>
					))}
				</div>
			</div>
			<div className="min-w-0 flex-1 overflow-y-auto">
				{selected ? (
					<Preview
						key={selected.id}
						id={selected.id}
						busy={decision.isPending}
						textareaRef={textareaRef}
						handleRef={editorRef}
						onDecide={(action, reply) => act(selected, action, reply)}
					/>
				) : (
					!isPending &&
					!error && (
						<div className="grid h-full place-items-center text-sm text-muted-foreground">
							Nothing selected
						</div>
					)
				)}
			</div>
		</div>
	);
}
