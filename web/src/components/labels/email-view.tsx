import {
	FileText,
	HeartHandshake,
	Image as ImageIcon,
	Mail,
	Paperclip,
	UserRound,
	UserX,
} from "lucide-react";
import type { ContactOption, LabelEmailInput } from "#/api/types";
import { KV, Section } from "#/components/section";
import { formatBytes, formatDateTime } from "#/lib/format";

/** The eval email as the pipeline receives it (left column of the label detail). */
export function LabelEmail({ input }: { input: LabelEmailInput }) {
	const attachments = input.attachments ?? [];
	const headers = Object.entries(input.headers ?? {});
	return (
		<Section title="Email" icon={<Mail />} bodyClassName="p-0" data-testid="label-email">
			<div className="space-y-1.5 border-b px-4 py-3">
				<div className="text-[15px] font-semibold leading-snug" data-testid="label-email-subject">
					{input.subject || "(no subject)"}
				</div>
				<dl className="space-y-0.5 text-xs">
					<div className="flex gap-2">
						<dt className="w-10 shrink-0 text-muted-foreground">From</dt>
						<dd className="min-w-0 break-all">
							{input.from_name && <span className="font-medium">{input.from_name} </span>}
							<span className="text-muted-foreground">&lt;{input.from_email}&gt;</span>
						</dd>
					</div>
					<div className="flex gap-2">
						<dt className="w-10 shrink-0 text-muted-foreground">To</dt>
						<dd className="min-w-0 break-all">{input.to || "—"}</dd>
					</div>
					<div className="flex gap-2">
						<dt className="w-10 shrink-0 text-muted-foreground">Date</dt>
						<dd>
							{formatDateTime(input.received_at)}
							{input.received_at && (
								<span className="ml-2 font-mono text-[10.5px] text-muted-foreground/70">
									{input.received_at}
								</span>
							)}
						</dd>
					</div>
				</dl>
				{input.message_id && (
					<div className="truncate font-mono text-[10.5px] text-muted-foreground/70" title={input.message_id}>
						{input.message_id}
					</div>
				)}
			</div>
			{attachments.length > 0 && (
				<div className="flex flex-wrap gap-2 border-b px-4 py-2.5" data-testid="label-attachments">
					{attachments.map((a, i) => {
						const Icon = a.content_type?.startsWith("image/")
							? ImageIcon
							: a.content_type === "application/pdf"
								? FileText
								: Paperclip;
						return (
							<span
								// biome-ignore lint/suspicious/noArrayIndexKey: attachments may share a filename
								key={`${a.filename}-${i}`}
								className="inline-flex items-center gap-1.5 rounded-md border bg-muted/40 px-2 py-1 text-xs"
							>
								<Icon className="size-3.5 text-muted-foreground" />
								<span className="font-medium">{a.filename ?? "(unnamed)"}</span>
								<span className="text-muted-foreground">{a.content_type ?? "?"}</span>
								<span className="text-muted-foreground">{formatBytes(a.size_bytes)}</span>
							</span>
						);
					})}
				</div>
			)}
			{headers.length > 0 && (
				<details className="border-b px-4 py-2 text-xs">
					<summary className="cursor-pointer text-muted-foreground">Headers ({headers.length})</summary>
					<dl className="mt-1.5 space-y-0.5 font-mono text-[11px]">
						{headers.map(([k, v]) => (
							<div key={k} className="flex gap-2">
								<dt className="shrink-0 text-muted-foreground">{k}:</dt>
								<dd className="min-w-0 break-all">{String(v)}</dd>
							</div>
						))}
					</dl>
				</details>
			)}
			<pre
				className="overflow-auto whitespace-pre-wrap break-words px-4 py-3 font-sans text-[13px] leading-relaxed"
				data-testid="label-email-body"
			>
				{input.body}
			</pre>
		</Section>
	);
}

/** CRM contact whose address matches the sender (what `crm_lookup` would find). */
export function SenderContact({ contact }: { contact: ContactOption | null | undefined }) {
	if (!contact)
		return (
			<Section title="CRM match for sender" icon={<UserX />} data-testid="sender-contact">
				<p className="text-[13px] text-muted-foreground">
					No CRM contact has this address — an unknown sender (expect <em>No match</em> unless the email
					identifies a customer some other way).
				</p>
			</Section>
		);
	return (
		<Section title="CRM match for sender" icon={<UserRound />} data-testid="sender-contact">
			{contact.vulnerable && (
				<div
					className="mb-2.5 flex items-center gap-2 rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-[13px] font-semibold text-rose-700 dark:text-rose-300"
					data-testid="sender-vulnerable"
				>
					<HeartHandshake className="size-4" />
					Vulnerable customer — never auto-sent; a human replies
				</div>
			)}
			<dl>
				<KV label="Name">{contact.name}</KV>
				<KV label="Email">{contact.email}</KV>
				<KV label="Contact id">
					<span className="font-mono text-xs">{contact.id}</span>
				</KV>
			</dl>
		</Section>
	);
}
