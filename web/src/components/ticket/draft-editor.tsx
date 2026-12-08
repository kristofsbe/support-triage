import { useForm } from "@tanstack/react-form";
import { BookOpen, Check, PenLine, Send, X } from "lucide-react";
import { type Ref, useImperativeHandle } from "react";
import type { TicketDetail } from "#/api/types";
import { Section } from "#/components/section";
import { Button } from "#/components/ui/button";
import { Textarea } from "#/components/ui/textarea";
import { type DecisionAction, REVIEWABLE } from "#/hooks/use-decision";
import { formatDateTime } from "#/lib/format";
import { cn } from "#/lib/utils";

export function CitationChips({ ids, onOpen }: { ids: string[]; onOpen: (id: string) => void }) {
	if (ids.length === 0) return null;
	return (
		<div className="flex flex-wrap items-center gap-1.5">
			<span className="text-xs text-muted-foreground">Cites</span>
			{ids.map((id) => (
				<button
					key={id}
					type="button"
					onClick={() => onOpen(id)}
					data-testid="citation-chip"
					className="inline-flex items-center gap-1 rounded-md border bg-background px-1.5 py-0.5 font-mono text-[11px] text-foreground/80 transition-colors hover:border-primary/50 hover:text-primary"
				>
					<BookOpen className="size-3" />
					{id}
				</button>
			))}
		</div>
	);
}

/** Imperative view of the editor for keyboard shortcuts on the review page. */
export interface DraftEditorHandle {
	/** The reply differs from the AI draft (approving would silently send the original). */
	isEdited: () => boolean;
}

const isEditedReply = (reply: string, draft: string) => reply.trim() !== "" && reply !== draft;

export function DraftEditor({
	ticket,
	onDecide,
	onOpenArticle,
	busy,
	pending,
	textareaRef,
	handleRef,
	compact,
}: {
	ticket: TicketDetail;
	onDecide: (action: DecisionAction, reply?: string) => void;
	onOpenArticle: (id: string) => void;
	busy?: boolean;
	/** A decision was submitted and the worker hasn't finished yet. */
	pending?: boolean;
	textareaRef?: Ref<HTMLTextAreaElement>;
	handleRef?: Ref<DraftEditorHandle>;
	compact?: boolean;
}) {
	const reviewable = REVIEWABLE.has(ticket.status) && !pending;
	const draft = ticket.draft_reply ?? "";
	const form = useForm({
		defaultValues: { reply: ticket.final_reply ?? draft },
		onSubmit: ({ value }) => onDecide("edit", value.reply),
	});
	useImperativeHandle(handleRef, () => ({ isEdited: () => isEditedReply(form.state.values.reply, draft) }), [
		form,
		draft,
	]);

	if (!reviewable && !pending) {
		const sent = ticket.final_reply;
		return (
			<Section title={sent ? "Reply sent" : "Draft reply"} icon={<Send />} data-testid="draft-editor">
				{sent ? (
					<>
						<pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed">{sent}</pre>
						<div className="mt-3 flex flex-wrap items-center justify-between gap-2">
							<CitationChips ids={ticket.cited_article_ids} onOpen={onOpenArticle} />
							<span className="text-xs text-muted-foreground">
								Sent {formatDateTime(ticket.reply_sent_at)}
							</span>
						</div>
					</>
				) : (
					<p className="text-sm text-muted-foreground">
						{ticket.status === "processing"
							? "Drafting…"
							: draft
								? draft
								: "No reply was drafted for this ticket."}
					</p>
				)}
			</Section>
		);
	}

	return (
		<Section
			title={draft ? "Draft reply" : "Compose reply"}
			icon={<PenLine />}
			data-testid="draft-editor"
			actions={
				ticket.draft_language && (
					<span className="font-mono text-[10.5px] uppercase text-muted-foreground">
						{ticket.draft_language}
					</span>
				)
			}
		>
			<form
				onSubmit={(e) => {
					e.preventDefault();
					void form.handleSubmit();
				}}
				className="space-y-3"
			>
				<form.Field
					name="reply"
					validators={{ onSubmit: ({ value }) => (value.trim() ? undefined : "Reply can't be empty") }}
				>
					{(field) => (
						<div className="space-y-1">
							<Textarea
								ref={textareaRef}
								name={field.name}
								value={field.state.value}
								onChange={(e) => field.handleChange(e.target.value)}
								onBlur={field.handleBlur}
								disabled={!reviewable}
								placeholder={draft ? "" : "No AI draft (safety tickets never get one). Write the reply here…"}
								data-testid="reply-textarea"
								className={cn(
									"resize-y font-sans text-[13px] leading-relaxed",
									compact ? "min-h-48" : "min-h-64",
								)}
							/>
							{field.state.meta.errors.length > 0 && (
								<p className="text-xs text-destructive">{field.state.meta.errors.join(", ")}</p>
							)}
						</div>
					)}
				</form.Field>
				<CitationChips ids={ticket.cited_article_ids} onOpen={onOpenArticle} />
				{pending ? (
					<div className="flex items-center gap-2 rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
						<span className="size-1.5 rounded-full bg-sky-500 animate-pulse-dot" />
						Decision submitted — waiting for the worker to resume the workflow…
					</div>
				) : (
					<form.Subscribe selector={(s) => s.values.reply}>
						{(reply) => {
							const edited = isEditedReply(reply, draft);
							return (
								<div className="flex flex-wrap items-center gap-2">
									<Button
										type="button"
										size="sm"
										disabled={busy || !draft || edited}
										onClick={() => onDecide("approve")}
										data-testid="approve-button"
										title={edited ? "You edited the draft — use Edit & send" : undefined}
									>
										<Check className="size-3.5" /> Approve &amp; send
									</Button>
									<Button
										type="submit"
										size="sm"
										variant="secondary"
										disabled={busy || !edited}
										data-testid="edit-send-button"
									>
										<Send className="size-3.5" /> Edit &amp; send
									</Button>
									<Button
										type="button"
										size="sm"
										variant="ghost"
										className="text-destructive hover:text-destructive"
										disabled={busy}
										onClick={() => onDecide("reject")}
										data-testid="reject-button"
									>
										<X className="size-3.5" /> Reject
									</Button>
									{edited && (
										<button
											type="button"
											className="ml-auto text-xs text-muted-foreground hover:text-foreground"
											onClick={() => form.setFieldValue("reply", draft)}
										>
											Revert to AI draft
										</button>
									)}
								</div>
							);
						}}
					</form.Subscribe>
				)}
			</form>
		</Section>
	);
}
