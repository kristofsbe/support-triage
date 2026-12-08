import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ApiError } from "#/api/client";
import { keys, reassign, settingsQuery, ticketQuery } from "#/api/queries";
import { CATEGORIES, type Category, PRIORITIES, type Priority, type TicketDetail } from "#/api/types";
import { CategoryBadge, Flags, PriorityIndicator, SlaTimer, StatusChip } from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { KbArticleSheet } from "#/components/kb-article-sheet";
import { AiPanel } from "#/components/ticket/ai-panel";
import { CrmCard } from "#/components/ticket/crm-card";
import { DraftEditor } from "#/components/ticket/draft-editor";
import { EmailPanel } from "#/components/ticket/email-panel";
import { FailedBanner } from "#/components/ticket/failed-banner";
import { AiCalls, HumanActions, OutboundEmails, WorkflowTimeline } from "#/components/ticket/timeline";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "#/components/ui/select";
import { Skeleton } from "#/components/ui/skeleton";
import { REVIEWABLE, useDecision } from "#/hooks/use-decision";
import { formatUsd } from "#/lib/format";

export const Route = createFileRoute("/tickets/$id")({ component: TicketPage });

function ReassignControls({ ticket }: { ticket: TicketDetail }) {
	const qc = useQueryClient();
	const m = useMutation({
		mutationFn: (body: { category?: Category; priority?: Priority }) => reassign(ticket.id, body),
		onSuccess: (_r, body) => {
			toast.success("Ticket updated", {
				description: Object.entries(body)
					.map(([k, v]) => `${k} → ${v}`)
					.join(", "),
			});
			void qc.invalidateQueries({ queryKey: keys.ticket(ticket.id) });
			void qc.invalidateQueries({ queryKey: keys.tickets });
			void qc.invalidateQueries({ queryKey: keys.review });
		},
		onError: (e) => toast.error("Update failed", { description: e.message }),
	});
	return (
		<div className="flex items-center gap-2">
			<Select
				value={ticket.category ?? undefined}
				onValueChange={(v) => m.mutate({ category: v as Category })}
				disabled={m.isPending}
			>
				<SelectTrigger size="sm" className="h-8 w-44" aria-label="Category" data-testid="reassign-category">
					<SelectValue placeholder="Category" />
				</SelectTrigger>
				<SelectContent>
					{CATEGORIES.map((c) => (
						<SelectItem key={c} value={c}>
							<CategoryBadge category={c} />
						</SelectItem>
					))}
				</SelectContent>
			</Select>
			<Select
				value={ticket.priority ?? undefined}
				onValueChange={(v) => m.mutate({ priority: v as Priority })}
				disabled={m.isPending}
			>
				<SelectTrigger size="sm" className="h-8 w-32" aria-label="Priority" data-testid="reassign-priority">
					<SelectValue placeholder="Priority" />
				</SelectTrigger>
				<SelectContent>
					{PRIORITIES.map((p) => (
						<SelectItem key={p} value={p}>
							<PriorityIndicator priority={p} />
						</SelectItem>
					))}
				</SelectContent>
			</Select>
		</div>
	);
}

function TicketPage() {
	const { id } = Route.useParams();
	// Keyed by id so per-ticket state (pending decision, open article) never leaks into the next ticket.
	return <TicketView key={id} id={id} />;
}

function TicketView({ id }: { id: string }) {
	const [pending, setPending] = useState(false);
	const {
		data: t,
		isPending,
		error,
		refetch,
		isFetching,
	} = useQuery({
		...ticketQuery(id),
		// While triage runs or a decision is being processed, poll as a safety net next to SSE.
		refetchInterval: (q) => {
			const d = q.state.data;
			if (!d) return false;
			if (d.status === "processing" || (pending && REVIEWABLE.has(d.status))) return 1000;
			return false;
		},
	});
	const { data: settings } = useQuery(settingsQuery());
	const [article, setArticle] = useState<string | null>(null);
	const decision = useDecision({ onSuccess: () => setPending(true) });

	useEffect(() => {
		if (pending && t && !REVIEWABLE.has(t.status)) setPending(false);
	}, [pending, t]);

	if (isPending)
		return (
			<div className="space-y-4 p-5">
				<Skeleton className="h-8 w-1/2" />
				<div className="grid gap-4 lg:grid-cols-2">
					<Skeleton className="h-96" />
					<Skeleton className="h-96" />
				</div>
			</div>
		);
	if (error instanceof ApiError && error.status === 404)
		return <div className="p-10 text-center text-sm text-muted-foreground">Ticket not found.</div>;
	if (!t)
		return (
			<div className="mx-auto max-w-2xl p-10">
				<ErrorBanner
					title="Could not load this ticket"
					error={error}
					onRetry={() => void refetch()}
					retrying={isFetching}
				/>
			</div>
		);

	const reviewable = REVIEWABLE.has(t.status);
	return (
		<div className="mx-auto max-w-[1600px] space-y-4 p-5" data-testid="ticket-page" data-status={t.status}>
			<div className="flex flex-wrap items-center gap-3">
				<Link to="/" className="text-muted-foreground hover:text-foreground" aria-label="Back to inbox">
					<ArrowLeft className="size-4" />
				</Link>
				<span className="font-mono text-xs text-muted-foreground">T-{t.number}</span>
				<h2 className="min-w-0 max-w-[50ch] truncate text-base font-semibold">
					{t.subject || "(no subject)"}
				</h2>
				<StatusChip key={t.status} status={t.status} className="animate-in fade-in" />
				<SlaTimer dueAt={t.sla_due_at} status={t.status} />
				<Flags vulnerable={t.vulnerable} attachments={t.has_attachments} />
				{t.crm_case_ref && <span className="font-mono text-xs text-muted-foreground">{t.crm_case_ref}</span>}
				<span className="text-xs text-muted-foreground">cost {formatUsd(t.cost_usd)}</span>
				<div className="ml-auto">
					{(reviewable || t.status === "processing") && <ReassignControls ticket={t} />}
				</div>
			</div>
			{t.status === "failed" ? (
				<FailedBanner ticket={t} />
			) : (
				t.error && (
					<div className="rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-700 dark:text-red-300">
						{t.error}
					</div>
				)
			)}
			<div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
				<div className="space-y-4 lg:sticky lg:top-0">
					<EmailPanel ticket={t} />
				</div>
				<div className="space-y-4">
					<AiPanel ticket={t} threshold={settings?.auto_send_threshold} />
					<CrmCard ticket={t} />
					<DraftEditor
						key={`${t.id}-${t.draft_reply ?? ""}`}
						ticket={t}
						busy={decision.isPending}
						pending={pending}
						onOpenArticle={setArticle}
						onDecide={(action, reply) =>
							decision.mutate({ id: t.id, action, reply, label: `T-${t.number} · ${t.subject}` })
						}
					/>
				</div>
			</div>
			<WorkflowTimeline ticket={t} />
			<div className="grid gap-4 xl:grid-cols-3">
				<AiCalls ticket={t} />
				<HumanActions ticket={t} />
				<OutboundEmails ticket={t} />
			</div>
			<KbArticleSheet articleId={article} onClose={() => setArticle(null)} />
		</div>
	);
}
