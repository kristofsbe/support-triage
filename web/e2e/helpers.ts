import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { APIRequestContext } from "@playwright/test";

export const API = (process.env.VITE_API_URL ?? "http://localhost:8100").replace(/\/$/, "");

interface IngestResponse {
	ticket_id: string;
	created: boolean;
	status: string;
}

type DemoInput = {
	from_email: string;
	from_name?: string;
	subject: string;
	body: string;
	attachments?: unknown[];
	headers?: Record<string, string>;
};

const DEMO = new Map<string, DemoInput>(
	readFileSync(resolve(process.cwd(), "../data/demo_emails.jsonl"), "utf-8")
		.split("\n")
		.filter(Boolean)
		.map((line) => {
			const rec = JSON.parse(line) as { id: string; input: DemoInput };
			return [rec.id, rec.input];
		}),
);

/**
 * Ingest one of the recorded demo emails under a fresh Message-ID. The backend replays model outputs from
 * cassettes (keyed by the email content, not its Message-ID), so only recorded emails can be triaged.
 */
export async function ingestRecordedEmail(
	request: APIRequestContext,
	demoId: string,
): Promise<IngestResponse> {
	const input = DEMO.get(demoId);
	if (!input) throw new Error(`no demo email ${demoId}`);
	const uid = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
	const res = await request.post(`${API}/v1/events/email`, {
		data: { ...input, message_id: `<e2e-${uid}@playwright.test>`, received_at: new Date().toISOString() },
	});
	if (!res.ok()) throw new Error(`ingest failed: ${res.status()} ${await res.text()}`);
	return (await res.json()) as IngestResponse;
}

export function demoSubject(demoId: string): string {
	return DEMO.get(demoId)?.subject ?? "";
}

export async function ticketNumber(request: APIRequestContext, id: string): Promise<number> {
	const res = await request.get(`${API}/v1/tickets/${id}`);
	return ((await res.json()) as { number: number }).number;
}

export async function ticketStatus(request: APIRequestContext, id: string): Promise<string> {
	const res = await request.get(`${API}/v1/tickets/${id}`);
	return ((await res.json()) as { status: string }).status;
}
