import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { policyQuery } from "#/api/queries";
import { CategoryBadge } from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { KV, Section } from "#/components/section";
import { Skeleton } from "#/components/ui/skeleton";
import { formatDuration } from "#/lib/format";

export const Route = createFileRoute("/policy")({ component: PolicyPage });

const onOff = (v: boolean) => (v ? "On" : "Off");
const mono = (v: string) => <span className="font-mono text-xs">{v}</span>;

function PolicyPage() {
	const { data: p, error, refetch, isFetching } = useQuery(policyQuery());
	return (
		<div className="mx-auto max-w-4xl space-y-4 p-5" data-testid="policy-page">
			<p className="text-sm text-muted-foreground">
				Policy lives in code (<code className="font-mono text-xs">backend/app/domain/policy.py</code>) and is
				changed by pull request, measured by the evals.
			</p>
			{error && !p ? (
				<ErrorBanner
					title="Could not load the policy"
					error={error}
					onRetry={() => void refetch()}
					retrying={isFetching}
				/>
			) : !p ? (
				<Skeleton className="h-80" />
			) : (
				<Section title="Policy">
					<dl className="grid gap-x-8 md:grid-cols-2">
						<KV label="Auto-send threshold">
							<span data-testid="policy-threshold">{Math.round(p.auto_send_threshold * 100)}%</span>
						</KV>
						<KV label="Repeat contact">{p.repeat_contact_days} days</KV>
						<KV label="Auto-send categories" className="md:col-span-2">
							<span className="flex flex-wrap gap-1.5">
								{p.auto_send_categories.map((c) => (
									<CategoryBadge key={c} category={c} />
								))}
							</span>
						</KV>
						<KV label="Review SLA">{formatDuration(p.sla_review_seconds)}</KV>
						<KV label="Urgent SLA">{formatDuration(p.sla_urgent_seconds)}</KV>
						<KV label="LLM mode">{mono(p.llm_mode)}</KV>
						<KV label="Demo mode">{onOff(p.demo_mode)}</KV>
						<KV label="Classify model">{mono(p.classify_model)}</KV>
						<KV label="Reply model">{mono(p.reply_model)}</KV>
						<KV label="CRM backend">{mono(p.crm_backend)}</KV>
						<KV label="Auth">{onOff(p.auth_enabled)}</KV>
						<KV label="PII masking">{onOff(p.pii_masking)}</KV>
						<KV label="Retention">{p.retention_days} days</KV>
						<KV label="Label editing">{onOff(p.label_editing)}</KV>
					</dl>
				</Section>
			)}
		</div>
	);
}
