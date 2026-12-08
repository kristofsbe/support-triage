import { HeartHandshake, UserRound, UserX } from "lucide-react";
import type { TicketDetail } from "#/api/types";
import { CategoryBadge } from "#/components/badges";
import { KV, Section } from "#/components/section";
import { humanize } from "#/lib/labels";

interface Contact {
	id?: string;
	first_name?: string;
	last_name?: string;
	email?: string;
	phone?: string;
	language?: string;
	account_id?: string;
	account_name?: string;
	account_type?: string;
	customer_since?: string;
	vulnerable?: boolean;
	vulnerable_note?: string | null;
	address?: { street?: string; postal_code?: string; city?: string } | null;
}
interface Asset {
	id: string;
	brand_id?: string;
	model_code?: string;
	serial?: string;
	status?: string;
	install_date?: string;
}
interface Contract {
	id?: string;
	type?: string;
	status?: string;
	end_date?: string;
	response_time_hours?: number;
	annual_service?: boolean;
}
interface RecentTicket {
	id: string;
	subject?: string;
	status?: string;
	category?: string;
	created_at?: string;
}
interface CrmContext {
	matched?: boolean;
	contact?: Contact | null;
	assets?: Asset[];
	contract?: Contract | null;
	recent_tickets?: RecentTicket[];
}

const brand = (id?: string) => (id ? humanize(id) : "—");

export function CrmCard({ ticket }: { ticket: TicketDetail }) {
	const ctx = (ticket.crm_context ?? {}) as CrmContext;
	const c = ctx.contact;
	if (!ctx.matched || !c) {
		return (
			<Section title="CRM context" icon={<UserX />} data-testid="crm-card">
				<p className="text-sm text-muted-foreground">
					No CRM contact matched <span className="font-mono text-xs">{ticket.from_email}</span>. A human
					should verify the sender.
				</p>
			</Section>
		);
	}
	const name = [c.first_name, c.last_name].filter(Boolean).join(" ") || c.email;
	return (
		<Section title="CRM context" icon={<UserRound />} data-testid="crm-card" bodyClassName="space-y-3">
			{c.vulnerable && (
				<div
					data-testid="vulnerable-flag"
					className="flex items-start gap-2.5 rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-800 dark:text-rose-200"
				>
					<HeartHandshake className="mt-0.5 size-4 shrink-0" />
					<div>
						<div className="text-[13px] font-semibold">Vulnerable customer</div>
						{c.vulnerable_note && <div className="text-xs opacity-90">{c.vulnerable_note}</div>}
					</div>
				</div>
			)}
			<dl>
				<KV label="Customer">
					<span className="font-medium">{name}</span>{" "}
					<span className="font-mono text-xs text-muted-foreground">{c.id}</span>
				</KV>
				<KV label="Account">
					{c.account_name ?? "—"}{" "}
					<span className="font-mono text-xs text-muted-foreground">{c.account_id}</span>
					{c.account_type && (
						<span className="ml-1.5 text-xs text-muted-foreground">· {humanize(c.account_type)}</span>
					)}
				</KV>
				{c.address && (
					<KV label="Address">
						{[c.address.street, [c.address.postal_code, c.address.city].filter(Boolean).join(" ")]
							.filter(Boolean)
							.join(", ")}
					</KV>
				)}
				<KV label="Phone">
					<span className="font-mono text-xs">{c.phone ?? "—"}</span>
				</KV>
				{c.customer_since && <KV label="Customer since">{c.customer_since}</KV>}
				<KV label="Contract">
					{ctx.contract ? (
						<span>
							<span className="font-medium">{humanize(ctx.contract.type ?? "")}</span>{" "}
							<span className="font-mono text-xs text-muted-foreground">{ctx.contract.id}</span>
							<span className="ml-1.5 text-xs text-muted-foreground">
								· {ctx.contract.status} until {ctx.contract.end_date}
								{ctx.contract.response_time_hours ? ` · ${ctx.contract.response_time_hours} h response` : ""}
							</span>
						</span>
					) : (
						<span className="text-muted-foreground">No contract</span>
					)}
				</KV>
			</dl>
			{(ctx.assets?.length ?? 0) > 0 && (
				<div>
					<div className="mb-1 text-xs text-muted-foreground">Installed assets</div>
					<table className="w-full text-xs">
						<thead>
							<tr className="text-left text-[11px] text-muted-foreground">
								<th className="pb-1 font-medium">Brand</th>
								<th className="pb-1 font-medium">Model</th>
								<th className="pb-1 font-medium">Serial</th>
								<th className="pb-1 font-medium">Installed</th>
							</tr>
						</thead>
						<tbody>
							{ctx.assets?.map((a) => (
								<tr key={a.id} className="border-t border-border/50">
									<td className="py-1">{brand(a.brand_id)}</td>
									<td className="py-1 font-mono">{a.model_code}</td>
									<td className="py-1 font-mono">{a.serial}</td>
									<td className="py-1 text-muted-foreground">{a.install_date}</td>
								</tr>
							))}
						</tbody>
					</table>
				</div>
			)}
			{(ctx.recent_tickets?.length ?? 0) > 0 && (
				<div>
					<div className="mb-1 text-xs text-muted-foreground">Recent CRM tickets</div>
					<ul className="space-y-1">
						{ctx.recent_tickets?.map((r) => (
							<li key={r.id} className="flex items-center gap-2 text-xs">
								<span className="font-mono text-muted-foreground">{r.id}</span>
								<span className="min-w-0 flex-1 truncate">{r.subject}</span>
								{r.category && <CategoryBadge category={r.category} />}
								<span className="text-muted-foreground">{r.status}</span>
							</li>
						))}
					</ul>
				</div>
			)}
		</Section>
	);
}
