import { FileText, Image as ImageIcon, Mail, Paperclip } from "lucide-react";
import { useState } from "react";
import type { TicketDetail } from "#/api/types";
import { LanguagePill } from "#/components/badges";
import { Section } from "#/components/section";
import { Switch } from "#/components/ui/switch";
import { formatBytes, formatDateTime } from "#/lib/format";

interface Attachment {
	filename?: string;
	content_type?: string;
	size_bytes?: number;
}

export function EmailPanel({ ticket }: { ticket: TicketDetail }) {
	const [normalised, setNormalised] = useState(false);
	const hasNormalised = !!ticket.body_normalised && ticket.body_normalised !== ticket.body;
	const body = normalised && ticket.body_normalised ? ticket.body_normalised : ticket.body;
	const attachments = ticket.attachments as Attachment[];
	return (
		<Section
			title="Original email"
			icon={<Mail />}
			data-testid="email-panel"
			actions={
				<label htmlFor="normalised-toggle" className="flex items-center gap-2 text-xs text-muted-foreground">
					Normalised
					<Switch
						id="normalised-toggle"
						checked={normalised}
						onCheckedChange={setNormalised}
						disabled={!ticket.body_normalised}
						aria-label="Show normalised text"
						className="scale-90"
					/>
				</label>
			}
			bodyClassName="p-0"
		>
			<div className="space-y-1 border-b px-4 py-3">
				<div className="text-[15px] font-semibold leading-snug">{ticket.subject || "(no subject)"}</div>
				<div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
					<span>
						<span className="font-medium text-foreground">{ticket.from_name ?? ticket.from_email}</span>
						{ticket.from_name && <> &lt;{ticket.from_email}&gt;</>}
					</span>
					<span>{formatDateTime(ticket.received_at)}</span>
					<LanguagePill language={ticket.language} />
				</div>
				<div className="truncate font-mono text-[10.5px] text-muted-foreground/70" title={ticket.message_id}>
					{ticket.message_id}
				</div>
			</div>
			{attachments.length > 0 && (
				<div className="flex flex-wrap gap-2 border-b px-4 py-2.5">
					{attachments.map((a) => {
						const Icon = a.content_type?.startsWith("image/")
							? ImageIcon
							: a.content_type === "application/pdf"
								? FileText
								: Paperclip;
						return (
							<span
								key={a.filename}
								className="inline-flex items-center gap-1.5 rounded-md border bg-muted/40 px-2 py-1 text-xs"
							>
								<Icon className="size-3.5 text-muted-foreground" />
								<span className="font-medium">{a.filename}</span>
								<span className="text-muted-foreground">{formatBytes(a.size_bytes)}</span>
							</span>
						);
					})}
				</div>
			)}
			<pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap break-words px-4 py-3 font-sans text-[13px] leading-relaxed">
				{body}
			</pre>
			{normalised && hasNormalised && (
				<div className="border-t px-4 py-2 text-[11px] text-muted-foreground">
					Quoted replies, signatures and forwarding headers removed before the model sees the text.
				</div>
			)}
		</Section>
	);
}
