import { useQuery } from "@tanstack/react-query";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { Search, Sparkles, Type } from "lucide-react";
import { useState } from "react";
import { kbArticlesQuery, kbSearchQuery } from "#/api/queries";
import type { KbHit } from "#/api/types";
import { LanguagePill } from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { KbArticleSheet } from "#/components/kb-article-sheet";
import { stripMarkdown } from "#/components/markdown";
import { Input } from "#/components/ui/input";
import { Skeleton } from "#/components/ui/skeleton";
import { useUrlSearchInput } from "#/hooks/use-url-search-input";
import { cn } from "#/lib/utils";

export const Route = createFileRoute("/kb")({
	validateSearch: (s: Record<string, unknown>): { q?: string } => ({
		q: typeof s.q === "string" && s.q ? s.q : undefined,
	}),
	component: KbPage,
});

const EXAMPLES = ["foutcode E12", "odeur de gaz", "how do I pay my invoice", "onderhoud plannen", "garantie"];

function Bar({ value, max, className }: { value: number; max: number; className: string }) {
	return (
		<div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
			<div
				className={cn("h-full rounded-full", className)}
				style={{ width: `${max > 0 ? Math.max(4, (value / max) * 100) : 0}%` }}
			/>
		</div>
	);
}

function RankChip({
	rank,
	icon,
	label,
}: {
	rank: number | null | undefined;
	icon: React.ReactNode;
	label: string;
}) {
	return (
		<span
			title={`${label} rank`}
			className={cn(
				"inline-flex h-5 items-center gap-1 rounded border px-1.5 font-mono text-[11px]",
				rank ? "border-border bg-background" : "border-dashed text-muted-foreground/60",
			)}
		>
			{icon}
			{rank ? `#${rank}` : "—"}
		</span>
	);
}

function HitRow({
	hit,
	maxScore,
	maxText,
	onOpen,
}: {
	hit: KbHit;
	maxScore: number;
	maxText: number;
	onOpen: () => void;
}) {
	return (
		<button
			type="button"
			onClick={onOpen}
			data-testid="kb-hit"
			className="grid w-full grid-cols-[minmax(0,1fr)_15rem] gap-5 border-b px-5 py-3 text-left transition-colors hover:bg-accent/50"
		>
			<div className="min-w-0">
				<div className="flex items-center gap-2">
					<span className="font-mono text-xs text-muted-foreground">{hit.article_id}</span>
					<LanguagePill language={hit.lang} />
					<span className="truncate text-[13px] font-medium">{hit.title}</span>
				</div>
				<p className="mt-1 line-clamp-2 text-xs leading-relaxed text-muted-foreground">
					{stripMarkdown(hit.snippet)}
				</p>
			</div>
			<div className="space-y-1.5">
				<div className="flex items-center gap-2">
					<span className="w-14 text-[11px] text-muted-foreground">RRF</span>
					<Bar value={hit.score} max={maxScore} className="bg-primary" />
					<span className="w-14 text-right font-mono text-[11px] tabular-nums">{hit.score.toFixed(4)}</span>
				</div>
				<div className="flex items-center gap-2">
					<span className="w-14 text-[11px] text-muted-foreground">Vector</span>
					<Bar value={hit.vector_score ?? 0} max={1} className="bg-sky-500" />
					<span className="w-14 text-right font-mono text-[11px] tabular-nums">
						{hit.vector_score?.toFixed(3) ?? "—"}
					</span>
				</div>
				<div className="flex items-center gap-2">
					<span className="w-14 text-[11px] text-muted-foreground">Text</span>
					<Bar value={hit.text_score ?? 0} max={maxText} className="bg-emerald-500" />
					<span className="w-14 text-right font-mono text-[11px] tabular-nums">
						{hit.text_score?.toFixed(3) ?? "—"}
					</span>
				</div>
				<div className="flex justify-end gap-1.5">
					<RankChip
						rank={hit.vector_rank}
						icon={<Sparkles className="size-3 text-sky-500" />}
						label="Vector"
					/>
					<RankChip
						rank={hit.text_rank}
						icon={<Type className="size-3 text-emerald-500" />}
						label="Full-text"
					/>
				</div>
			</div>
		</button>
	);
}

function KbPage() {
	const search = Route.useSearch();
	const navigate = useNavigate({ from: "/kb" });
	const [q, setQ] = useUrlSearchInput(
		search.q ?? "",
		(v) => navigate({ search: { q: v || undefined }, replace: true }),
		300,
	);
	const [article, setArticle] = useState<string | null>(null);
	const [lang, setLang] = useState<string | null>(null);
	const articles = useQuery(kbArticlesQuery());
	const hits = useQuery(kbSearchQuery(search.q ?? ""));

	const searching = (search.q ?? "").trim().length > 1;
	const maxScore = Math.max(0, ...(hits.data ?? []).map((h) => h.score));
	// ts_rank_cd is unbounded, so scale text bars to the best text hit.
	const maxText = Math.max(0, ...(hits.data ?? []).map((h) => h.text_score ?? 0));
	const list = (articles.data ?? []).filter((a) => !lang || a.lang === lang);

	return (
		<div className="flex h-full flex-col">
			<div className="space-y-3 border-b px-5 py-4">
				<div className="relative max-w-2xl">
					<Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
					<Input
						value={q}
						onChange={(e) => setQ(e.target.value)}
						placeholder="Hybrid search: pgvector + full-text, merged with reciprocal rank fusion…"
						className="h-10 pl-9"
						data-testid="kb-search"
					/>
				</div>
				<div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
					Try:
					{EXAMPLES.map((ex) => (
						<button
							key={ex}
							type="button"
							onClick={() => setQ(ex)}
							className="rounded-md border px-2 py-0.5 hover:border-primary/50 hover:text-foreground"
						>
							{ex}
						</button>
					))}
				</div>
			</div>
			<div className="min-h-0 flex-1 overflow-y-auto">
				{searching ? (
					<div data-testid="kb-results">
						<div className="flex items-center gap-4 border-b bg-muted/30 px-5 py-2 text-[11px] text-muted-foreground">
							<span>
								{hits.data && !hits.error ? `${hits.data.length} results for ` : "Searching for "}
								<span className="font-medium text-foreground">“{search.q}”</span>
							</span>
							<span className="ml-auto inline-flex items-center gap-1.5">
								<span className="size-2 rounded-full bg-primary" /> RRF = Σ 1 / (60 + rank)
							</span>
							<span className="inline-flex items-center gap-1.5">
								<span className="size-2 rounded-full bg-sky-500" /> vector (cosine)
							</span>
							<span className="inline-flex items-center gap-1.5">
								<span className="size-2 rounded-full bg-emerald-500" /> full-text (ts_rank_cd)
							</span>
						</div>
						{hits.error ? (
							<ErrorBanner
								className="m-5"
								title="Search failed"
								error={hits.error}
								onRetry={() => void hits.refetch()}
								retrying={hits.isFetching}
							/>
						) : (
							hits.isPending && <Skeleton className="m-5 h-20" />
						)}
						{!hits.error &&
							hits.data?.map((h) => (
								<HitRow
									key={h.article_id}
									hit={h}
									maxScore={maxScore}
									maxText={maxText}
									onOpen={() => setArticle(h.article_id)}
								/>
							))}
						{!hits.error && hits.data?.length === 0 && (
							<p className="p-5 text-sm text-muted-foreground">No matches.</p>
						)}
					</div>
				) : (
					<div>
						<div className="flex items-center gap-2 px-5 py-2.5">
							<span className="text-xs text-muted-foreground">
								{articles.data ? `${list.length} articles` : ""}
							</span>
							<div className="ml-auto flex gap-1">
								{[null, "nl", "fr", "en"].map((l) => (
									<button
										key={l ?? "all"}
										type="button"
										onClick={() => setLang(l)}
										className={cn(
											"rounded-md px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground",
											lang === l && "bg-accent text-foreground",
										)}
									>
										{l ? l.toUpperCase() : "All"}
									</button>
								))}
							</div>
						</div>
						<table className="w-full text-left" data-testid="kb-articles">
							<thead>
								<tr className="border-y text-[11px] uppercase tracking-wide text-muted-foreground">
									<th className="h-8 px-5 font-medium">ID</th>
									<th className="font-medium">Lang</th>
									<th className="font-medium">Title</th>
									<th className="px-5 font-medium">Tags</th>
								</tr>
							</thead>
							<tbody>
								{list.map((a) => (
									<tr
										key={a.id}
										onClick={() => setArticle(a.id)}
										data-testid="kb-article-row"
										className="h-10 cursor-pointer border-b border-border/60 hover:bg-accent/50 focus-within:bg-accent/50"
									>
										<td className="px-5 font-mono text-xs text-muted-foreground">{a.id}</td>
										<td>
											<LanguagePill language={a.lang} />
										</td>
										<td className="text-[13px]">
											{/* Real button so the row is reachable and operable by keyboard. */}
											<button
												type="button"
												onClick={(e) => {
													e.stopPropagation();
													setArticle(a.id);
												}}
												className="rounded-sm text-left hover:underline focus-visible:outline-2 focus-visible:outline-ring"
											>
												{a.title}
											</button>
										</td>
										<td className="px-5">
											<div className="flex flex-wrap gap-1">
												{a.tags.slice(0, 5).map((t) => (
													<span
														key={t}
														className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground"
													>
														{t}
													</span>
												))}
											</div>
										</td>
									</tr>
								))}
							</tbody>
						</table>
						{articles.error ? (
							<ErrorBanner
								className="m-5"
								title="Could not load knowledge-base articles"
								error={articles.error}
								onRetry={() => void articles.refetch()}
								retrying={articles.isFetching}
							/>
						) : (
							articles.isPending && <Skeleton className="m-5 h-40" />
						)}
					</div>
				)}
			</div>
			<KbArticleSheet articleId={article} onClose={() => setArticle(null)} />
		</div>
	);
}
