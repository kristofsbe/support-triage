import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { Lock, Save, SlidersHorizontal } from "lucide-react";
import { toast } from "sonner";
import { keys, saveSettings, settingsQuery } from "#/api/queries";
import type { Category, SettingsOut } from "#/api/types";
import { CategoryBadge } from "#/components/badges";
import { ErrorBanner } from "#/components/error-banner";
import { KV, Section } from "#/components/section";
import { Button } from "#/components/ui/button";
import { Checkbox } from "#/components/ui/checkbox";
import { Input } from "#/components/ui/input";
import { Skeleton } from "#/components/ui/skeleton";
import { Slider } from "#/components/ui/slider";
import { formatDuration } from "#/lib/format";

export const Route = createFileRoute("/settings")({ component: SettingsPage });

function Bool({ value }: { value: boolean }) {
	return (
		<span className={value ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground"}>
			{value ? "On" : "Off"}
		</span>
	);
}

function RoutingForm({ settings }: { settings: SettingsOut }) {
	const qc = useQueryClient();
	const save = useMutation({
		mutationFn: saveSettings,
		onSuccess: (s) => {
			qc.setQueryData(keys.settings, s);
			toast.success("Routing settings saved", {
				description: `Threshold ${Math.round(s.auto_send_threshold * 100)}% · ${s.auto_send_categories.length} auto-send categories`,
			});
		},
		onError: (e) => toast.error("Could not save", { description: e.message }),
	});
	const form = useForm({
		defaultValues: {
			auto_send_threshold: settings.auto_send_threshold,
			auto_send_categories: settings.auto_send_categories as Category[],
		},
		onSubmit: async ({ value }) => {
			await save.mutateAsync(value);
		},
	});
	return (
		<form
			onSubmit={(e) => {
				e.preventDefault();
				void form.handleSubmit();
			}}
		>
			<Section
				title="Routing"
				icon={<SlidersHorizontal />}
				actions={
					<form.Subscribe selector={(s) => [s.isDirty, s.isSubmitting] as const}>
						{([dirty, submitting]) => (
							<Button
								type="submit"
								size="sm"
								className="h-7"
								disabled={!dirty || submitting}
								data-testid="save-settings"
							>
								<Save className="size-3.5" />
								{submitting ? "Saving…" : "Save"}
							</Button>
						)}
					</form.Subscribe>
				}
				bodyClassName="space-y-6"
			>
				<form.Field
					name="auto_send_threshold"
					validators={{
						onChange: ({ value }) => (value < 0 || value > 1 ? "Must be between 0 and 1" : undefined),
					}}
				>
					{(field) => (
						<div className="space-y-2">
							<div className="flex items-baseline justify-between">
								<label htmlFor="threshold" className="text-[13px] font-medium">
									Auto-send confidence threshold
								</label>
								<div className="flex items-center gap-2">
									<Input
										id="threshold"
										type="number"
										min={0}
										max={1}
										step={0.01}
										value={field.state.value}
										onChange={(e) => field.handleChange(Number(e.target.value))}
										className="h-7 w-20 text-right font-mono text-xs"
										data-testid="threshold-input"
									/>
								</div>
							</div>
							<Slider
								min={0.5}
								max={0.99}
								step={0.01}
								value={[field.state.value]}
								onValueChange={(v) => field.handleChange(v[0] ?? field.state.value)}
							/>
							<p className="text-xs text-muted-foreground">
								A reply is only sent without review when the classifier's confidence is at least this high{" "}
								<em>and</em> every other gate passes. Higher = safer, more review work. See the threshold
								curve on the Evals page.
							</p>
							{field.state.meta.errors.length > 0 && (
								<p className="text-xs text-destructive">{field.state.meta.errors.join(", ")}</p>
							)}
						</div>
					)}
				</form.Field>
				<form.Field name="auto_send_categories">
					{(field) => (
						<div className="space-y-2">
							<div className="text-[13px] font-medium">Categories that may be auto-sent</div>
							<div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
								{settings.all_categories.map((c) => {
									const locked = c === "safety";
									const checked = field.state.value.includes(c);
									return (
										<label
											key={c}
											htmlFor={`cat-${c}`}
											className="flex items-center gap-2.5 rounded-md border px-3 py-2 has-[:disabled]:opacity-60"
										>
											<Checkbox
												id={`cat-${c}`}
												checked={checked}
												disabled={locked}
												data-testid={`cat-${c}`}
												onCheckedChange={(v) =>
													field.handleChange(
														v ? [...field.state.value, c] : field.state.value.filter((x) => x !== c),
													)
												}
											/>
											<CategoryBadge category={c} />
											{locked && (
												<span className="ml-auto inline-flex items-center gap-1 text-[11px] text-muted-foreground">
													<Lock className="size-3" /> never
												</span>
											)}
										</label>
									);
								})}
							</div>
							<p className="text-xs text-muted-foreground">
								Safety emails are always escalated to a human (and get the fixed safety template right away).
							</p>
						</div>
					)}
				</form.Field>
			</Section>
		</form>
	);
}

function SettingsPage() {
	const { data: s, isPending, error, refetch, isFetching } = useQuery(settingsQuery());
	if (!s && error)
		return (
			<div className="mx-auto max-w-4xl p-5">
				<ErrorBanner
					title="Could not load settings"
					error={error}
					onRetry={() => void refetch()}
					retrying={isFetching}
				/>
			</div>
		);
	if (isPending || !s)
		return (
			<div className="mx-auto max-w-4xl space-y-4 p-5">
				<Skeleton className="h-72" />
				<Skeleton className="h-60" />
			</div>
		);
	return (
		<div className="mx-auto max-w-4xl space-y-4 p-5">
			<RoutingForm key={`${s.auto_send_threshold}-${s.auto_send_categories.join()}`} settings={s} />
			<Section title="Environment (read-only)" icon={<Lock />}>
				<dl className="grid gap-x-8 md:grid-cols-2">
					<KV label="LLM mode">
						<span className="font-mono text-xs uppercase">{s.llm_mode}</span>
					</KV>
					<KV label="Demo mode">
						<Bool value={s.demo_mode} />
					</KV>
					<KV label="Classify model">
						<span className="font-mono text-xs">{s.classify_model}</span>
					</KV>
					<KV label="Reply model">
						<span className="font-mono text-xs">{s.reply_model}</span>
					</KV>
					<KV label="CRM backend">
						<span className="font-mono text-xs">{s.crm_backend}</span>
					</KV>
					<KV label="Auth">
						<Bool value={s.auth_enabled} />
					</KV>
					<KV label="Review SLA">{formatDuration(s.sla_review_seconds)}</KV>
					<KV label="Urgent SLA">{formatDuration(s.sla_urgent_seconds)}</KV>
					<KV label="PII masking">
						<Bool value={s.pii_masking} />
					</KV>
					<KV label="Retention">{s.retention_days} days</KV>
				</dl>
			</Section>
		</div>
	);
}
