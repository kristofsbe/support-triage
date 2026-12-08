import { useForm } from "@tanstack/react-form";
import { useQueryClient } from "@tanstack/react-query";
import { Thermometer } from "lucide-react";
import { useState } from "react";
import { keys, login } from "#/api/queries";
import { Button } from "#/components/ui/button";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";

export function LoginPage() {
	const qc = useQueryClient();
	const [error, setError] = useState<string | null>(null);
	const form = useForm({
		defaultValues: { password: "" },
		onSubmit: async ({ value }) => {
			setError(null);
			try {
				await login(value.password);
				await qc.invalidateQueries();
				await qc.refetchQueries({ queryKey: keys.me });
			} catch (e) {
				setError(e instanceof Error ? e.message : "Login failed");
			}
		},
	});
	return (
		<div className="fixed inset-0 grid place-items-center bg-muted/40 p-6">
			<form
				className="w-full max-w-sm space-y-5 rounded-xl border bg-card p-6 shadow-sm"
				onSubmit={(e) => {
					e.preventDefault();
					void form.handleSubmit();
				}}
			>
				<div className="flex items-center gap-2">
					<span className="grid size-8 place-items-center rounded-md bg-primary text-primary-foreground">
						<Thermometer className="size-4" />
					</span>
					<div>
						<div className="font-semibold">Calora support triage</div>
						<div className="text-xs text-muted-foreground">Sign in to continue</div>
					</div>
				</div>
				<form.Field
					name="password"
					validators={{ onSubmit: ({ value }) => (value ? undefined : "Required") }}
				>
					{(field) => (
						<div className="space-y-1.5">
							<Label htmlFor={field.name}>Admin password</Label>
							<Input
								id={field.name}
								type="password"
								autoFocus
								autoComplete="current-password"
								value={field.state.value}
								onChange={(e) => field.handleChange(e.target.value)}
								onBlur={field.handleBlur}
							/>
							{field.state.meta.errors.length > 0 && (
								<p className="text-xs text-destructive">{field.state.meta.errors.join(", ")}</p>
							)}
						</div>
					)}
				</form.Field>
				{error && <p className="text-sm text-destructive">{error}</p>}
				<form.Subscribe selector={(s) => s.isSubmitting}>
					{(submitting) => (
						<Button type="submit" className="w-full" disabled={submitting}>
							{submitting ? "Signing in…" : "Sign in"}
						</Button>
					)}
				</form.Subscribe>
			</form>
		</div>
	);
}
