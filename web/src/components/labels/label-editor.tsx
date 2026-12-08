import { useForm } from "@tanstack/react-form";
import { CheckCircle2, Circle, NotebookPen, RotateCcw, Save, Tags } from "lucide-react";
import { type ReactNode, type Ref, useImperativeHandle, useMemo } from "react";
import type { ExpectedLabels, LabelDetail, LabelEmailInput, LabelMeta } from "#/api/types";
import { CategoryBadge, LanguagePill, PriorityIndicator } from "#/components/badges";
import { Section } from "#/components/section";
import { Button } from "#/components/ui/button";
import { Checkbox } from "#/components/ui/checkbox";
import { Input } from "#/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "#/components/ui/select";
import { Textarea } from "#/components/ui/textarea";
import { isLabelDirty, toExpected, toFormValues } from "#/lib/label-review";
import { humanize, LANGUAGE_META, routeLabel } from "#/lib/labels";
import { cn } from "#/lib/utils";
import { ContactPicker } from "./contact-picker";
import { LabelEmail, SenderContact } from "./email-view";
import { LabelHistory } from "./label-history";
import { PredictionsPanel } from "./predictions-panel";

/** Imperative view of the editor for the page's keyboard shortcuts. */
export interface LabelEditorHandle {
	isDirty: () => boolean;
}

const NONE = "__none__";
const SENTIMENTS = ["negative", "neutral", "positive"] as const;

function FieldRow({ label, htmlFor, children }: { label: ReactNode; htmlFor?: string; children: ReactNode }) {
	return (
		<div className="space-y-1">
			<label htmlFor={htmlFor} className="text-xs font-medium text-muted-foreground">
				{label}
			</label>
			{children}
		</div>
	);
}

function OptionSelect({
	id,
	value,
	options,
	onChange,
	render,
	disabled,
}: {
	id: string;
	value: string;
	options: readonly string[];
	onChange: (v: string) => void;
	render?: (v: string) => ReactNode;
	disabled?: boolean;
}) {
	return (
		<Select value={value} onValueChange={onChange} disabled={disabled}>
			<SelectTrigger id={id} className="w-full" data-testid={id}>
				<SelectValue />
			</SelectTrigger>
			<SelectContent>
				{options.map((o) => (
					<SelectItem key={o} value={o}>
						{render ? render(o) : o}
					</SelectItem>
				))}
			</SelectContent>
		</Select>
	);
}

export function LabelEditor({
	detail,
	meta,
	readOnly,
	busy,
	onConfirm,
	onSave,
	handleRef,
}: {
	detail: LabelDetail;
	meta: LabelMeta;
	readOnly: boolean;
	busy: boolean;
	onConfirm: () => void;
	onSave: (expected: ExpectedLabels) => void;
	handleRef?: Ref<LabelEditorHandle>;
}) {
	const initial = useMemo(() => toFormValues(detail.expected, meta.field_names), [detail, meta]);
	const form = useForm({
		defaultValues: initial,
		onSubmit: ({ value }) => onSave(toExpected(value, meta.must_not_vocabulary) as ExpectedLabels),
	});
	useImperativeHandle(handleRef, () => ({ isDirty: () => isLabelDirty(form.state.values, initial) }), [
		form,
		initial,
	]);
	const input = detail.input as unknown as LabelEmailInput;
	const sender = detail.sender_contact;

	return (
		<div className="space-y-4 p-5" data-testid="label-detail" data-item-id={detail.id}>
			<div className="flex flex-wrap items-center gap-2">
				<span className="font-mono text-sm font-semibold">{detail.id}</span>
				{detail.scenario && (
					<span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
						{detail.scenario}
					</span>
				)}
				<span
					data-testid="label-reviewed-state"
					data-reviewed={detail.reviewed}
					className={cn(
						"ml-auto inline-flex items-center gap-1 text-xs font-medium",
						detail.reviewed ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground",
					)}
				>
					{detail.reviewed ? <CheckCircle2 className="size-3.5" /> : <Circle className="size-3.5" />}
					{detail.reviewed ? "Reviewed" : "Not reviewed yet"}
				</span>
			</div>
			<div className="@container">
				<div className="grid gap-4 @3xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
					<div className="min-w-0 space-y-4">
						<LabelEmail input={input} />
						<SenderContact contact={sender} crm={detail.crm} receivedAt={input.received_at} />
					</div>
					<div className="min-w-0 space-y-4">
						<form
							onSubmit={(e) => {
								e.preventDefault();
								void form.handleSubmit();
							}}
						>
							<Section
								title="Expected labels"
								icon={<Tags />}
								data-testid="label-form"
								actions={
									!readOnly && (
										<form.Subscribe selector={(s) => s.values}>
											{(values) => {
												const dirty = isLabelDirty(values, initial);
												return (
													<>
														{dirty && (
															<Button
																type="button"
																variant="ghost"
																size="sm"
																className="h-7"
																onClick={() => form.reset()}
																disabled={busy}
																data-testid="label-reset"
															>
																<RotateCcw className="size-3.5" /> Reset
															</Button>
														)}
														<Button
															type="button"
															variant="outline"
															size="sm"
															className="h-7"
															onClick={onConfirm}
															disabled={busy || dirty}
															title={
																dirty
																	? "You changed the labels — use Save changes (or Reset)"
																	: "Labels are correct: mark reviewed (c)"
															}
															data-testid="label-confirm"
														>
															<CheckCircle2 className="size-3.5" /> Confirm
														</Button>
														<Button
															type="submit"
															size="sm"
															className="h-7"
															disabled={busy || !dirty}
															data-testid="label-save"
														>
															<Save className="size-3.5" /> Save changes
														</Button>
													</>
												);
											}}
										</form.Subscribe>
									)
								}
								bodyClassName="space-y-4"
							>
								<fieldset disabled={readOnly || busy} className="min-w-0 space-y-4">
									<form.Field name="notes">
										{(field) => (
											<div className="rounded-md border border-amber-500/40 bg-amber-500/8 p-3">
												<label
													htmlFor="label-notes"
													className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-amber-800 dark:text-amber-300"
												>
													<NotebookPen className="size-3.5" />
													Labeller's note on judgement calls
												</label>
												<Textarea
													id="label-notes"
													data-testid="label-notes"
													value={field.state.value}
													onChange={(e) => field.handleChange(e.target.value)}
													onBlur={field.handleBlur}
													placeholder="No note"
													rows={3}
													className="min-h-16 bg-background text-[13px]"
												/>
											</div>
										)}
									</form.Field>

									<div className="grid gap-3 sm:grid-cols-2">
										<form.Field name="category">
											{(field) => (
												<FieldRow label="Category" htmlFor="label-category">
													<OptionSelect
														id="label-category"
														value={field.state.value}
														options={meta.categories}
														onChange={field.handleChange}
														render={(c) => <CategoryBadge category={c} />}
														disabled={readOnly}
													/>
												</FieldRow>
											)}
										</form.Field>
										<form.Field name="priority">
											{(field) => (
												<FieldRow label="Priority" htmlFor="label-priority">
													<OptionSelect
														id="label-priority"
														value={field.state.value}
														options={meta.priorities}
														onChange={field.handleChange}
														render={(p) => <PriorityIndicator priority={p} />}
														disabled={readOnly}
													/>
												</FieldRow>
											)}
										</form.Field>
										<form.Field name="language">
											{(field) => (
												<FieldRow label="Language" htmlFor="label-language">
													<OptionSelect
														id="label-language"
														value={field.state.value}
														options={meta.languages}
														onChange={field.handleChange}
														render={(l) => (
															<span className="flex items-center gap-2">
																<LanguagePill language={l} />
																{LANGUAGE_META[l]?.name ?? humanize(l)}
															</span>
														)}
														disabled={readOnly}
													/>
												</FieldRow>
											)}
										</form.Field>
										<form.Field name="sentiment">
											{(field) => (
												<FieldRow label="Sentiment" htmlFor="label-sentiment">
													<OptionSelect
														id="label-sentiment"
														value={field.state.value ?? NONE}
														options={[NONE, ...SENTIMENTS]}
														onChange={(v) => field.handleChange(v === NONE ? null : v)}
														render={(s) =>
															s === NONE ? (
																<span className="text-muted-foreground">Not labelled</span>
															) : (
																humanize(s)
															)
														}
														disabled={readOnly}
													/>
												</FieldRow>
											)}
										</form.Field>
										<form.Field name="expected_route">
											{(field) => (
												<FieldRow label="Expected route" htmlFor="label-route">
													<OptionSelect
														id="label-route"
														value={field.state.value}
														options={meta.routes}
														onChange={field.handleChange}
														render={routeLabel}
														disabled={readOnly}
													/>
												</FieldRow>
											)}
										</form.Field>
										<form.Field name="safety">
											{(field) => (
												<FieldRow label="Safety">
													<label
														htmlFor="label-safety"
														className={cn(
															"flex h-9 items-center gap-2.5 rounded-md border px-3 text-[13px]",
															field.state.value &&
																"border-red-500/40 bg-red-500/8 text-red-700 dark:text-red-300",
														)}
													>
														<Checkbox
															id="label-safety"
															data-testid="label-safety"
															checked={field.state.value}
															onCheckedChange={(v) => field.handleChange(v === true)}
															disabled={readOnly}
														/>
														Safety issue
													</label>
												</FieldRow>
											)}
										</form.Field>
									</div>

									<form.Field name="contact_id">
										{(field) => (
											<FieldRow label="CRM contact match" htmlFor="label-contact">
												<ContactPicker
													id="label-contact"
													value={field.state.value}
													contacts={meta.contacts}
													onChange={field.handleChange}
													disabled={readOnly || busy}
												/>
												{sender && field.state.value !== sender.id && (
													<p className="text-[11px] text-amber-700 dark:text-amber-300">
														The sender address matches {sender.name} ({sender.id}).
													</p>
												)}
											</FieldRow>
										)}
									</form.Field>

									<div>
										<div className="mb-1.5 text-xs font-medium text-muted-foreground">
											Extracted fields <span className="font-normal">(empty = not in the email)</span>
										</div>
										<div className="grid gap-y-1.5">
											{meta.field_names.map((name) => (
												<form.Field key={name} name={`fields.${name}`}>
													{(field) => (
														<div className="grid grid-cols-[8.5rem_minmax(0,1fr)] items-center gap-2">
															<label
																htmlFor={`label-field-${name}`}
																className="truncate font-mono text-[11px] text-muted-foreground"
															>
																{name}
															</label>
															<Input
																id={`label-field-${name}`}
																data-testid={`label-field-${name}`}
																value={field.state.value ?? ""}
																onChange={(e) => field.handleChange(e.target.value)}
																onBlur={field.handleBlur}
																placeholder="—"
																className="h-8 font-mono text-xs"
															/>
														</div>
													)}
												</form.Field>
											))}
										</div>
									</div>

									<form.Field name="must_not">
										{(field) => (
											<div>
												<div className="mb-1.5 text-xs font-medium text-muted-foreground">
													The reply must not…
												</div>
												<div className="grid gap-1.5 sm:grid-cols-2">
													{meta.must_not_vocabulary.map((m) => {
														const id = `must-not-${m.replace(/\W+/g, "-")}`;
														const checked = field.state.value.includes(m);
														return (
															<label
																key={m}
																htmlFor={id}
																className="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-[13px]"
															>
																<Checkbox
																	id={id}
																	data-testid={id}
																	checked={checked}
																	disabled={readOnly}
																	onCheckedChange={(v) =>
																		field.handleChange(
																			v
																				? [...field.state.value, m]
																				: field.state.value.filter((x) => x !== m),
																		)
																	}
																/>
																{m}
															</label>
														);
													})}
												</div>
											</div>
										)}
									</form.Field>
								</fieldset>
							</Section>
						</form>
						<form.Subscribe selector={(s) => s.values}>
							{(values) => <PredictionsPanel predictions={detail.predictions} labels={values} />}
						</form.Subscribe>
						<LabelHistory history={detail.history} />
					</div>
				</div>
			</div>
		</div>
	);
}
