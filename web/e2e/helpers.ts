import type { APIRequestContext } from "@playwright/test";

export const API = (process.env.VITE_API_URL ?? "http://localhost:8100").replace(/\/$/, "");

interface IngestResponse {
	ticket_id: string;
	created: boolean;
	status: string;
}

/** Ingest an email with a unique Message-ID straight into the API. */
export async function ingestEmail(
	request: APIRequestContext,
	email: { subject: string; body: string; from_email?: string; from_name?: string },
): Promise<IngestResponse> {
	const uid = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
	const res = await request.post(`${API}/v1/events/email`, {
		data: {
			message_id: `<e2e-${uid}@playwright.test>`,
			from_email: email.from_email ?? "jan.peeters@inbox.example",
			from_name: email.from_name ?? "Jan Peeters",
			subject: email.subject,
			body: email.body,
			received_at: new Date().toISOString(),
		},
	});
	if (!res.ok()) throw new Error(`ingest failed: ${res.status()} ${await res.text()}`);
	return (await res.json()) as IngestResponse;
}

export async function ticketStatus(request: APIRequestContext, id: string): Promise<string> {
	const res = await request.get(`${API}/v1/tickets/${id}`);
	return ((await res.json()) as { status: string }).status;
}

export const uniqueTag = () => Math.random().toString(36).slice(2, 7).toUpperCase();
