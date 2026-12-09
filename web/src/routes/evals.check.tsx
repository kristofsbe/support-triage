import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
	ArrowLeft,
	ArrowRight,
	Check,
	Lock,
	Paperclip,
	PartyPopper,
	Scale,
	TriangleAlert,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { ApiError } from "#/api/client";
import { checkQueueQuery, confirmLabel, keys, labelMetaQuery, labelQuery, saveLabel } from "#/api/queries";
import type { CheckItem, ExpectedLabels, LabelDetail, LabelEmailInput, LabelMeta } from "#/api/types";
import { ErrorBanner } from "#/components/error-banner";
import { Button } from "#/components/ui/button";
import { Checkbox } from "#/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "#/components/ui/select";
import { Skeleton } from "#/components/ui/skeleton";
import { formatDateTime } from "#/lib/format";
import { categoryLabel } from "#/lib/labels";
import {
	applyModels,
	type Dispute,
	disputeSide,
	mustNotWords,
	priorityWords,
	type QuickFields,
	quickCommand,
	quickFields,
	ROUTE_WORDS,
	routeWords,
	safetyWords,
	startIndex,
	withQuickFields,
} from "#/lib/quick-check";
import { overlayOpen } from "#/lib/review-shortcuts";
import { cn } from "#/lib/utils";

export const Route = createFileRoute("/evals/check")({
	validateSearch: (s: Record<string, unknown>): { id?: string } => ({
		id: typeof s.id === "string" && s.id ? s.id : undefined,
	}),
	component: QuickCheckPage,
});

const READ_ONLY = "Read-only: run `just labels` to save answers (dev only).";

// ---------------------------------------------------------------- left: the email as written

function Email({ input }: { input: LabelEmailInput }) {
	const headers = Object.entries(input.headers ?? {});
	return (
		<article className="rounded-lg border bg-card" data-testid="check-email">
			<header className="space-y-1 border-b px-5 py-4">
				<h2 className="text-base font-semibold leading-snug">{input.subject || "(no subject)"}</h2>
				<p className="text-[13px] text-muted-foreground">
					{input.from_name ? <span className="font-medium text-foreground">{input.from_name} </span> : null}
					&lt;{input.from_email}&gt; · {formatDateTime(input.received_at)}
				</p>
				{(input.attachments ?? []).length > 0 && (
					<p className="flex flex-wrap items-center gap-1.5 text-[13px] text-muted-foreground">
						<Paperclip className="size-3.5" />
						{input.attachments?.map((a) => a.filename ?? "attachment").join(", ")}
					</p>
				)}
				{headers.length > 0 && (
					<details className="text-xs text-muted-foreground">
						<summary className="cursor-pointer">Mail headers ({headers.length})</summary>
						<p className="mt-1 font-mono text-[11px]">
							{headers.map(([k, v]) => `${k}: ${String(v)}`).join(" · ")}
						</p>
					</details>
				)}
			</header>
			<pre className="whitespace-pre-wrap break-words px-5 py-4 font-sans text-[14px] leading-relaxed">
				{input.body}
			</pre>
		</article>
	);
}

// ---------------------------------------------------------------- right: five plain sentences

function Row({ label, children, testId }: { label: string; children: React.ReactNode; testId: string }) {
	return (
		<div className="border-b px-5 py-3 last:border-b-0" data-testid={testId}>
			<div className="text-xs text-muted-foreground">{label}</div>
			<div className="text-[15px]">{children}</div>
		</div>
	);
}

function AnswerKey({ e }: { e: ExpectedLabels }) {
	return (
		<div className="rounded-lg border bg-card" data-testid="check-answer-key">
			<Row label="Topic" testId="check-topic">
				{categoryLabel(e.category)}
			</Row>
			<Row label="Urgency" testId="check-urgency">
				{priorityWords(e.priority)}
				{e.notes && <span className="block text-[13px] text-muted-foreground">Because: {e.notes}</span>}
			</Row>
			<Row label="Safety issue" testId="check-safety">
				{safetyWords(e.safety)}
			</Row>
			<Row label="What should happen" testId="check-route">
				{routeWords(e.expected_route)}
			</Row>
			<Row label="The reply must not" testId="check-must-not">
				{mustNotWords(e.must_not)}
			</Row>
		</div>
	);
}

function Choice<T extends string>({
	value,
	options,
	onChange,
	testId,
}: {
	value: T;
	options: [T, string][];
	onChange: (v: T) => void;
	testId: string;
}) {
	return (
		<div className="flex flex-wrap gap-1.5" data-testid={testId}>
			{options.map(([v, label]) => (
				<button
					key={v}
					type="button"
					onClick={() => onChange(v)}
					aria-pressed={v === value}
					className={cn(
						"rounded-md border px-3 py-1.5 text-[13px]",
						v === value ? "border-primary bg-primary text-primary-foreground" : "hover:bg-accent",
					)}
				>
					{label}
				</button>
			))}
		</div>
	);
}

/** "Fix something": only the five judgment calls, nothing else. */
function Fix({
	initial,
	meta,
	busy,
	onSave,
	onCancel,
}: {
	initial: QuickFields;
	meta: LabelMeta;
	busy: boolean;
	onSave: (q: QuickFields) => void;
	onCancel: () => void;
}) {
	const [q, setQ] = useState<QuickFields>(initial);
	const set = (patch: Partial<QuickFields>) => setQ((prev) => ({ ...prev, ...patch }));
	return (
		<div className="rounded-lg border bg-card" data-testid="check-fix">
			<Row label="Topic" testId="fix-topic">
				<Select value={q.category} onValueChange={(v) => set({ category: v as QuickFields["category"] })}>
					<SelectTrigger className="mt-1 w-64" data-testid="fix-topic-select">
						<SelectValue />
					</SelectTrigger>
					<SelectContent>
						{meta.categories.map((c) => (
							<SelectItem key={c} value={c}>
								{categoryLabel(c)}
							</SelectItem>
						))}
					</SelectContent>
				</Select>
			</Row>
			<Row label="Urgency" testId="fix-urgency">
				<Choice
					value={q.priority}
					options={meta.priorities.map((p) => [p, priorityWords(p)] as [typeof p, string])}
					onChange={(v) => set({ priority: v })}
					testId="fix-urgency-choice"
				/>
			</Row>
			<Row label="Safety issue" testId="fix-safety">
				<Choice
					value={q.safety ? "yes" : "no"}
					options={[
						["no", "No"],
						["yes", "Yes"],
					]}
					onChange={(v) => set({ safety: v === "yes" })}
					testId="fix-safety-choice"
				/>
			</Row>
			<Row label="What should happen" testId="fix-route">
				<Choice
					value={q.expected_route}
					options={Object.entries(ROUTE_WORDS) as [QuickFields["expected_route"], string][]}
					onChange={(v) => set({ expected_route: v })}
					testId="fix-route-choice"
				/>
			</Row>
			<Row label="The reply must not" testId="fix-must-not">
				<div className="mt-1 grid gap-1.5 sm:grid-cols-2">
					{meta.must_not_vocabulary.map((m) => {
						const on = q.must_not?.includes(m as never) ?? false;
						return (
							// biome-ignore lint/a11y/noLabelWithoutControl: the Checkbox inside is the control
							<label key={m} className="flex items-center gap-2 text-[13px]">
								<Checkbox
									checked={on}
									onCheckedChange={(c) =>
										set({
											must_not: (c
												? [...(q.must_not ?? []), m]
												: (q.must_not ?? []).filter((x) => x !== m)) as QuickFields["must_not"],
										})
									}
								/>
								{m}
							</label>
						);
					})}
				</div>
			</Row>
			<div className="flex gap-2 border-t px-5 py-3">
				<Button onClick={() => onSave(q)} disabled={busy} data-testid="fix-save">
					Save and next
				</Button>
				<Button variant="ghost" onClick={onCancel}>
					Cancel (Esc)
				</Button>
			</div>
		</div>
	);
}

/** "Models said … Answer key says … Which is right?" for an item most model setups disagree with. */
function DisputeBox({
	disputes,
	disabled,
	onKey,
	onModels,
	onOther,
}: {
	disputes: Dispute[];
	disabled: boolean;
	onKey: () => void;
	onModels: () => void;
	onOther: () => void;
}) {
	const models = disputeSide(disputes, "models");
	const key = disputeSide(disputes, "key");
	return (
		<div
			className="space-y-3 rounded-lg border border-amber-500/40 bg-amber-500/8 px-5 py-4"
			data-testid="check-dispute"
		>
			<p className="flex gap-2 text-[15px]">
				<Scale className="mt-1 size-4 shrink-0 text-amber-600" />
				<span>
					Models said: <strong>{models}</strong>. Answer key says: <strong>{key}</strong>. Which is right?
				</span>
			</p>
			<div className="flex flex-wrap gap-2">
				<Button size="lg" onClick={onKey} disabled={disabled} data-testid="dispute-key">
					<Check /> Answer key: {key} <kbd className="ml-1 text-[11px] opacity-70">Enter</kbd>
				</Button>
				<Button
					size="lg"
					variant="outline"
					onClick={onModels}
					disabled={disabled}
					data-testid="dispute-models"
				>
					Models: {models}
				</Button>
				<Button size="lg" variant="ghost" onClick={onOther} disabled={disabled} data-testid="dispute-other">
					Something else
				</Button>
			</div>
		</div>
	);
}

function Issues({ item, id }: { item: CheckItem; id: string }) {
	if (!item.issues?.length) return null;
	return (
		<div
			className="space-y-1.5 rounded-lg border border-red-500/40 bg-red-500/8 px-5 py-3"
			data-testid="check-issues"
		>
			{item.issues.map((i) => (
				<p key={i.field} className="flex gap-2 text-[13px]">
					<TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-red-600" />
					{i.message}
				</p>
			))}
			<Link to="/evals/labels" search={{ id }} className="text-[13px] underline underline-offset-2">
				Fix it in the full editor
			</Link>
		</div>
	);
}

// ---------------------------------------------------------------- page

function QuickCheckPage() {
	const { id: requested } = Route.useSearch();
	const navigate = useNavigate({ from: Route.fullPath });
	const qc = useQueryClient();
	const queue = useQuery(checkQueueQuery());
	const meta = useQuery(labelMetaQuery());
	const [order, setOrder] = useState<string[] | null>(null);
	const [fixing, setFixing] = useState(false);
	const [forbidden, setForbidden] = useState(false);

	// the order is fixed for the session, so answering a dispute doesn't reshuffle the queue
	useEffect(() => {
		if (queue.data && !order) setOrder(queue.data.items.map((i) => i.id));
	}, [queue.data, order]);

	const byId = useMemo(() => new Map((queue.data?.items ?? []).map((i) => [i.id, i])), [queue.data]);
	const reviewed = useMemo(
		() => new Set((queue.data?.items ?? []).filter((i) => i.reviewed).map((i) => i.id)),
		[queue.data],
	);
	const ids = order ?? [];
	const index = ids.length ? startIndex(ids, reviewed, requested) : 0;
	const currentId = ids[index];
	const item = currentId ? byId.get(currentId) : undefined;
	const detail = useQuery({ ...labelQuery(currentId ?? ""), enabled: !!currentId });
	const readOnly = forbidden || queue.data?.editing_enabled === false;

	useEffect(() => {
		if (currentId && requested !== currentId) void navigate({ search: { id: currentId }, replace: true });
	}, [currentId, requested, navigate]);
	useEffect(() => {
		const next = ids[index + 1];
		if (next) void qc.prefetchQuery(labelQuery(next));
	}, [ids, index, qc]);

	const go = (i: number) => {
		if (i < 0 || i >= ids.length) return;
		setFixing(false);
		(document.activeElement as HTMLElement | null)?.blur?.();
		void navigate({ search: { id: ids[i] }, replace: true });
	};
	const onDone = (d: LabelDetail) => {
		qc.setQueryData(keys.label(d.id), d);
		void qc.invalidateQueries({ queryKey: keys.labels });
		go(index + 1);
		if (index + 1 >= ids.length) setFixing(false);
	};
	const onError = (e: Error) => {
		if (e instanceof ApiError && e.status === 403) {
			setForbidden(true);
			toast.error("Label editing is off", { description: READ_ONLY });
			return;
		}
		toast.error("Could not save", { description: e.message });
	};
	const confirm = useMutation({ mutationFn: confirmLabel, onSuccess: onDone, onError });
	const save = useMutation({
		mutationFn: ({ id, expected }: { id: string; expected: ExpectedLabels }) => saveLabel(id, expected),
		onSuccess: onDone,
		onError,
	});
	const busy = confirm.isPending || save.isPending;
	const loaded = !!detail.data && detail.data.id === currentId;

	const allCorrect = () => {
		if (!currentId || !loaded || busy) return;
		if (readOnly) {
			toast.warning(READ_ONLY, { id: "check-readonly" });
			return;
		}
		if (detail.data?.reviewed)
			go(index + 1); // already confirmed: don't log it twice
		else confirm.mutate(currentId);
	};

	useEffect(() => {
		const onKey = (e: KeyboardEvent) => {
			const cmd = quickCommand(e, { overlayOpen: overlayOpen(), fixing });
			if (!cmd) return;
			e.preventDefault();
			if (cmd === "correct") allCorrect();
			if (cmd === "next") go(index + 1);
			if (cmd === "prev") go(index - 1);
			if (cmd === "cancel") setFixing(false);
		};
		window.addEventListener("keydown", onKey);
		return () => window.removeEventListener("keydown", onKey);
	});

	if (queue.error)
		return (
			<ErrorBanner
				title="Could not load the quick check"
				error={queue.error}
				onRetry={() => void queue.refetch()}
			/>
		);
	if (!queue.data || !order) return <Skeleton className="m-6 h-96" />;

	const total = queue.data.total;
	const done = queue.data.reviewed;
	const disputed = queue.data.disputed;
	const disputes = (item?.disputes ?? []) as Dispute[];
	const e = detail.data?.expected;
	const input = detail.data?.input as unknown as LabelEmailInput | undefined;

	return (
		<div className="mx-auto max-w-[1400px] space-y-4 p-6" data-testid="quick-check" data-item-id={currentId}>
			<div className="flex flex-wrap items-center gap-3 text-[13px]">
				<span className="text-base font-semibold tabular-nums" data-testid="check-progress">
					{done} / {total}
				</span>
				<span className="text-muted-foreground">checked</span>
				<div className="h-1.5 w-40 overflow-hidden rounded-full bg-muted">
					<div
						className={cn("h-full rounded-full", done === total ? "bg-emerald-500" : "bg-primary")}
						style={{ width: `${total ? (done / total) * 100 : 0}%` }}
					/>
				</div>
				<span className="text-muted-foreground" data-testid="check-position">
					Email {index + 1} of {total}
					{index < disputed ? ` · disputed ${index + 1} of ${disputed}` : " · the models agreed"}
					{item?.reviewed ? " · already checked" : ""}
				</span>
				<span className="ml-auto flex items-center gap-2">
					<Button variant="ghost" size="sm" onClick={() => go(index - 1)} disabled={index === 0}>
						<ArrowLeft /> Back
					</Button>
					<Button variant="ghost" size="sm" onClick={() => go(index + 1)} disabled={index >= total - 1}>
						Forward <ArrowRight />
					</Button>
					<Link
						to="/evals/labels"
						search={{ id: currentId }}
						className="text-muted-foreground underline underline-offset-2"
						data-testid="check-edit-everything"
					>
						Edit everything
					</Link>
				</span>
			</div>
			{readOnly && (
				<div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-[13px]">
					<Lock className="size-3.5" /> {READ_ONLY}
				</div>
			)}
			{done === total && (
				<div
					className="flex items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-[13px]"
					data-testid="check-all-done"
				>
					<PartyPopper className="size-4" /> All {total} emails checked. The dataset now says the labels were
					reviewed by a person (topic, urgency, safety, route, must-not); the rest is checked automatically.
				</div>
			)}
			{detail.error && (
				<ErrorBanner
					title="Could not load this email"
					error={detail.error}
					onRetry={() => void detail.refetch()}
				/>
			)}
			{!loaded || !e || !input || !item ? (
				<Skeleton className="h-96" />
			) : (
				<div className="grid gap-5 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
					<Email input={input} />
					<div className="space-y-3">
						{disputes.length > 0 && !fixing && (
							<DisputeBox
								disputes={disputes}
								disabled={busy || readOnly}
								onKey={allCorrect}
								onModels={() => save.mutate({ id: item.id, expected: applyModels(e, disputes) })}
								onOther={() => setFixing(true)}
							/>
						)}
						<Issues item={item} id={item.id} />
						{fixing && meta.data ? (
							<Fix
								key={item.id}
								initial={quickFields(e)}
								meta={meta.data}
								busy={busy || readOnly}
								onSave={(q) => save.mutate({ id: item.id, expected: withQuickFields(e, q) })}
								onCancel={() => setFixing(false)}
							/>
						) : (
							<AnswerKey e={e} />
						)}
						{!fixing && disputes.length === 0 && (
							<div className="flex gap-2">
								<Button
									size="lg"
									className="h-12 flex-1 text-base"
									onClick={allCorrect}
									disabled={busy || readOnly}
									data-testid="check-all-correct"
								>
									<Check /> All correct <kbd className="ml-1 text-[11px] opacity-70">Enter</kbd>
								</Button>
								<Button
									size="lg"
									variant="outline"
									className="h-12"
									onClick={() => setFixing(true)}
									disabled={readOnly}
									data-testid="check-fix-something"
								>
									Fix something
								</Button>
							</div>
						)}
						<p className="text-xs text-muted-foreground">
							Language, contact and the extracted details are checked automatically
							{item.issues?.length ? "; the problem above needs a look." : " and look fine."} ←/→ to move.
						</p>
					</div>
				</div>
			)}
		</div>
	);
}
