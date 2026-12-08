import { ChevronRight } from "lucide-react";
import { useState } from "react";
import type { LabelPrediction } from "#/api/types";
import { KbArticleSheet } from "#/components/kb-article-sheet";
import { formatPct } from "#/lib/format";
import { reasonLabel, routeLabel, SETUP_LABELS } from "#/lib/labels";
import { cn } from "#/lib/utils";

const yesNo = (v: boolean | null | undefined) => (v === null || v === undefined ? "—" : v ? "yes" : "no");

function Field({ label, children }: { label: string; children: React.ReactNode }) {
	return (
		<div className="space-y-1">
			<div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</div>
			{children}
		</div>
	);
}

/** Why the route came out as it did: every failing gate with its meaning and the values behind it. */
function Gates({ p }: { p: LabelPrediction }) {
	const gates = p.gates ?? [];
	return (
		<Field label={`Why: ${routeLabel(p.route ?? "")}`}>
			{gates.length === 0 ? (
				<p className="text-[13px] text-muted-foreground">
					{p.route === "auto_send" ? "Every gate passed." : "No gate reasons in the report."}
				</p>
			) : (
				<ul className="space-y-1" data-testid={`gates-${p.setup}`}>
					{gates.map((g) => (
						<li key={g.code} className="text-[13px]">
							<span className="font-medium">{reasonLabel(g.code)}</span>
							<span className="font-mono text-[11px] text-muted-foreground"> {g.code}</span>
							<span className="text-muted-foreground"> — {g.explanation}</span>
							{g.detail && <span className="ml-1 font-mono text-xs">({g.detail})</span>}
						</li>
					))}
				</ul>
			)}
			{p.jev !== null && p.jev !== undefined && (
				<p className="text-xs text-muted-foreground">Jev: P(category is right) = {formatPct(p.jev)}</p>
			)}
		</Field>
	);
}

function SetupOutput({ p, onArticle }: { p: LabelPrediction; onArticle: (id: string) => void }) {
	const d = p.draft;
	const j = p.judge;
	return (
		<details className="group border-t" data-testid={`ai-output-${p.setup}`}>
			<summary className="flex cursor-pointer list-none items-center gap-2 px-3.5 py-2 text-[13px] hover:bg-accent/40">
				<ChevronRight className="size-3.5 text-muted-foreground transition-transform group-open:rotate-90" />
				<span className="font-semibold">{SETUP_LABELS[p.setup] ?? p.setup}</span>
				<span className="text-muted-foreground">→ {routeLabel(p.route ?? "")}</span>
				<span className="ml-auto truncate font-mono text-[11px] text-muted-foreground">
					{(p.gates ?? []).map((g) => g.code).join(" · ")}
				</span>
			</summary>
			<div className="space-y-3 px-3.5 pb-3.5 pt-1">
				<Gates p={p} />
				{d ? (
					<>
						<Field label="Draft reply">
							<pre
								className="max-h-96 overflow-auto whitespace-pre-wrap rounded-md border bg-muted/30 px-3 py-2 font-sans text-[13px] leading-relaxed"
								data-testid={`draft-${p.setup}`}
							>
								{d.reply}
							</pre>
						</Field>
						<Field label="Drafter">
							<dl className="grid grid-cols-[10rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-[13px]">
								<dt className="text-xs text-muted-foreground">enough_information</dt>
								<dd
									className={cn(
										d.enough_information === false && "font-medium text-amber-700 dark:text-amber-300",
									)}
								>
									{yesNo(d.enough_information)}
								</dd>
								<dt className="text-xs text-muted-foreground">promises_action</dt>
								<dd className={cn(d.promises_action && "font-medium text-amber-700 dark:text-amber-300")}>
									{yesNo(d.promises_action)}
								</dd>
								<dt className="text-xs text-muted-foreground">reasoning</dt>
								<dd className="whitespace-pre-wrap">{d.reasoning || "—"}</dd>
								{(d.validation_errors ?? []).length > 0 && (
									<>
										<dt className="text-xs text-muted-foreground">validation errors</dt>
										<dd className="text-red-700 dark:text-red-300">{d.validation_errors?.join("; ")}</dd>
									</>
								)}
							</dl>
						</Field>
						<Field label="Cited KB articles">
							{(d.cited ?? []).length === 0 ? (
								<p className="text-[13px] text-muted-foreground">None.</p>
							) : (
								<ul className="space-y-0.5">
									{d.cited?.map((a) => (
										<li key={a.id} className="text-[13px]">
											<button
												type="button"
												onClick={() => onArticle(a.id)}
												className="text-left underline-offset-2 hover:underline"
												data-testid="cited-article"
											>
												<span className="font-mono text-xs text-muted-foreground">{a.id}</span>{" "}
												{a.title ?? <em className="text-red-700 dark:text-red-300">not in the KB</em>}
											</button>
										</li>
									))}
								</ul>
							)}
						</Field>
					</>
				) : (
					<p className="text-[13px] text-muted-foreground">No draft for this setup (no reply was written).</p>
				)}
				{j && (
					<Field label="Judge (eval only)">
						<p className="font-mono text-xs tabular-nums" data-testid={`judge-${p.setup}`}>
							overall {j.overall} · answers {j.answers_question} · facts {j.factual_accuracy} · tone {j.tone}
						</p>
						<p className="text-[13px]">{j.rationale}</p>
						<p className="text-[13px]">
							<span className="text-xs text-muted-foreground">must-not violations: </span>
							{(j.violations ?? []).length ? (
								<span className="font-medium text-red-700 dark:text-red-300">{j.violations?.join("; ")}</span>
							) : (
								"none"
							)}
						</p>
					</Field>
				)}
			</div>
		</details>
	);
}

/** What each setup actually wrote and why it routed as it did (one collapsible section per setup). */
export function AiOutputs({ predictions }: { predictions: LabelPrediction[] }) {
	const [article, setArticle] = useState<string | null>(null);
	const shown = predictions.filter((p) => p.draft || (p.gates ?? []).length > 0 || p.judge);
	if (shown.length === 0) return null;
	return (
		<div data-testid="ai-outputs">
			<div className="border-t px-3.5 py-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
				What the AI wrote and why
			</div>
			{shown.map((p) => (
				<SetupOutput key={p.setup} p={p} onArticle={setArticle} />
			))}
			<KbArticleSheet articleId={article} onClose={() => setArticle(null)} />
		</div>
	);
}
