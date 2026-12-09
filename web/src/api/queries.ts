import { keepPreviousData, queryOptions } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { Category, DecisionRequest, EvalReport, ExpectedLabels, Priority } from "./types";

export interface TicketFilters {
	status?: string[];
	category?: string[];
	priority?: string[];
	language?: string[];
	q?: string;
}

/** Query-key roots; SSE events invalidate by root. */
export const keys = {
	tickets: ["tickets"] as const,
	review: ["review"] as const,
	/** Prefix of every ticket-detail query. */
	ticketAll: ["ticket"] as const,
	ticket: (id: string) => ["ticket", id] as const,
	metrics: ["metrics"] as const,
	policy: ["policy"] as const,
	me: ["me"] as const,
	kbArticles: ["kb", "articles"] as const,
	kbArticle: (id: string) => ["kb", "article", id] as const,
	kbSearch: (q: string) => ["kb", "search", q] as const,
	evalReports: ["evals", "reports"] as const,
	evalReport: (name: string) => ["evals", "report", name] as const,
	/** Prefix of every eval-label query (list, meta, detail). */
	labels: ["labels"] as const,
	labelList: ["labels", "list"] as const,
	labelMeta: ["labels", "meta"] as const,
	labelCheck: ["labels", "check"] as const,
	label: (id: string) => ["labels", "item", id] as const,
};

const nonEmpty = (v?: string[]) => (v && v.length > 0 ? v : undefined);

export const ticketsQuery = (f: TicketFilters) =>
	queryOptions({
		queryKey: [...keys.tickets, f],
		queryFn: () =>
			unwrap(
				api.GET("/v1/tickets", {
					params: {
						query: {
							status: nonEmpty(f.status),
							category: nonEmpty(f.category),
							priority: nonEmpty(f.priority),
							language: nonEmpty(f.language),
							q: f.q?.trim() || undefined,
							limit: 200,
						},
					},
				}),
			),
		placeholderData: keepPreviousData,
	});

export const reviewQuery = () =>
	queryOptions({
		queryKey: keys.review,
		queryFn: () => unwrap(api.GET("/v1/review")),
	});

export const ticketQuery = (id: string) =>
	queryOptions({
		queryKey: keys.ticket(id),
		queryFn: () => unwrap(api.GET("/v1/tickets/{ticket_id}", { params: { path: { ticket_id: id } } })),
	});

export const metricsQuery = () =>
	queryOptions({ queryKey: keys.metrics, queryFn: () => unwrap(api.GET("/v1/metrics")) });

export const policyQuery = () =>
	queryOptions({
		queryKey: keys.policy,
		queryFn: () => unwrap(api.GET("/v1/policy")),
		staleTime: 60_000,
	});

export const meQuery = () =>
	queryOptions({
		queryKey: keys.me,
		queryFn: () => unwrap(api.GET("/v1/auth/me")),
		staleTime: 5 * 60_000,
		retry: 1,
	});

export const kbArticlesQuery = () =>
	queryOptions({
		queryKey: keys.kbArticles,
		queryFn: () => unwrap(api.GET("/v1/kb/articles")),
		staleTime: 5 * 60_000,
	});

export const kbArticleQuery = (id: string) =>
	queryOptions({
		queryKey: keys.kbArticle(id),
		queryFn: () => unwrap(api.GET("/v1/kb/articles/{article_id}", { params: { path: { article_id: id } } })),
		staleTime: 5 * 60_000,
	});

export const kbSearchQuery = (q: string) =>
	queryOptions({
		queryKey: keys.kbSearch(q),
		queryFn: () => unwrap(api.GET("/v1/kb/search", { params: { query: { q, limit: 10 } } })),
		enabled: q.trim().length > 1,
		placeholderData: keepPreviousData,
		staleTime: 60_000,
	});

export const evalReportsQuery = () =>
	queryOptions({ queryKey: keys.evalReports, queryFn: () => unwrap(api.GET("/v1/evals/reports")) });

export const evalReportQuery = (name: string) =>
	queryOptions({
		queryKey: keys.evalReport(name),
		queryFn: async () =>
			(await unwrap(
				api.GET("/v1/evals/reports/{name}", { params: { path: { name } } }),
			)) as unknown as EvalReport,
		staleTime: 5 * 60_000,
	});

export const labelsQuery = () =>
	queryOptions({ queryKey: keys.labelList, queryFn: () => unwrap(api.GET("/v1/evals/labels")) });

/** Quick-check order (disputed first), with the automatic field checks per item. */
export const checkQueueQuery = () =>
	queryOptions({ queryKey: keys.labelCheck, queryFn: () => unwrap(api.GET("/v1/evals/labels/check")) });

export const labelMetaQuery = () =>
	queryOptions({
		queryKey: keys.labelMeta,
		queryFn: () => unwrap(api.GET("/v1/evals/labels/meta")),
		staleTime: 5 * 60_000,
	});

export const labelQuery = (id: string) =>
	queryOptions({
		queryKey: keys.label(id),
		queryFn: () => unwrap(api.GET("/v1/evals/labels/{item_id}", { params: { path: { item_id: id } } })),
	});

// ---- mutations (plain functions; components wrap them in useMutation)
/** Actor recorded on human actions taken from the web app. */
export const WEB_ACTOR = "agent@web";

export const decide = (id: string, body: Omit<DecisionRequest, "actor">) =>
	unwrap(
		api.POST("/v1/tickets/{ticket_id}/decision", {
			params: { path: { ticket_id: id } },
			body: { ...body, actor: WEB_ACTOR },
		}),
	);

export const retryTicket = (id: string) =>
	unwrap(api.POST("/v1/tickets/{ticket_id}/retry", { params: { path: { ticket_id: id } } }));

export const reassign = (id: string, body: { category?: Category; priority?: Priority }) =>
	unwrap(
		api.PATCH("/v1/tickets/{ticket_id}", {
			params: { path: { ticket_id: id } },
			body: { ...body, actor: WEB_ACTOR },
		}),
	);

export const playDemo = () => unwrap(api.POST("/v1/demo/play", { params: { query: { interval_s: 2 } } }));

export const login = (password: string) => unwrap(api.POST("/v1/auth/login", { body: { password } }));

export const logout = () => unwrap(api.POST("/v1/auth/logout"));

/** Mark an eval item's labels as reviewed without changes (403 unless the API runs with LABEL_EDITING=true). */
export const confirmLabel = (id: string) =>
	unwrap(api.POST("/v1/evals/labels/{item_id}/confirm", { params: { path: { item_id: id } } }));

/** Save edited labels (marks the item reviewed; 422 on invalid values, 403 when editing is off). */
export const saveLabel = (id: string, expected: ExpectedLabels) =>
	unwrap(api.PUT("/v1/evals/labels/{item_id}", { params: { path: { item_id: id } }, body: { expected } }));
