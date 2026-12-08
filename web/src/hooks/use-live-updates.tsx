import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { keys } from "#/api/queries";
import type { TicketEvent } from "#/api/types";
import { API_URL } from "#/lib/env";

export type LiveStatus = "connecting" | "live" | "offline";

const LiveContext = createContext<LiveStatus>("connecting");

/** Parse an SSE `ticket` payload; returns null for anything malformed. */
export function parseTicketEvent(raw: string): TicketEvent | null {
	try {
		const data = JSON.parse(raw) as unknown;
		if (data && typeof data === "object" && "ticket_id" in data && "event" in data) {
			return data as TicketEvent;
		}
	} catch {
		// ignore
	}
	return null;
}

/**
 * Subscribes to `${API}/v1/stream` and invalidates TanStack Query caches on ticket events.
 * Invalidations are batched (~250 ms) because one triage run emits an event per workflow step.
 * EventSource reconnects by itself on network errors; when the browser gives up (CLOSED) we
 * reconnect with backoff.
 */
export function LiveUpdatesProvider({
	children,
	enabled = true,
}: {
	children: ReactNode;
	enabled?: boolean;
}) {
	const qc = useQueryClient();
	const [status, setStatus] = useState<LiveStatus>("connecting");

	useEffect(() => {
		if (!enabled) return;
		let es: EventSource | null = null;
		let retry = 0;
		let retryTimer: number | undefined;
		let flushTimer: number | undefined;
		let disposed = false;
		const pending = new Set<string>();

		/** `all`: after a (re)connect we may have missed events for any ticket, so refresh every detail view. */
		const flush = (all = false) => {
			window.clearTimeout(flushTimer);
			flushTimer = undefined;
			const ids = [...pending];
			pending.clear();
			void qc.invalidateQueries({ queryKey: keys.tickets });
			void qc.invalidateQueries({ queryKey: keys.review });
			void qc.invalidateQueries({ queryKey: keys.metrics });
			if (all) void qc.invalidateQueries({ queryKey: keys.ticketAll });
			else for (const id of ids) void qc.invalidateQueries({ queryKey: keys.ticket(id) });
		};

		const connect = () => {
			if (disposed) return;
			setStatus("connecting");
			es = new EventSource(`${API_URL}/v1/stream`, { withCredentials: true });
			es.addEventListener("ready", () => {
				retry = 0;
				setStatus("live");
				// We may have missed events while disconnected.
				flush(true);
			});
			es.addEventListener("open", () => setStatus("live"));
			es.addEventListener("ticket", (e) => {
				const evt = parseTicketEvent((e as MessageEvent<string>).data);
				if (!evt) return;
				pending.add(evt.ticket_id);
				flushTimer ??= window.setTimeout(flush, 250);
			});
			es.addEventListener("error", () => {
				if (!es || es.readyState === EventSource.CLOSED) {
					setStatus("offline");
					es?.close();
					const delay = Math.min(30_000, 1000 * 2 ** retry++);
					retryTimer = window.setTimeout(connect, delay);
				} else {
					setStatus("connecting");
				}
			});
		};

		connect();
		return () => {
			disposed = true;
			es?.close();
			window.clearTimeout(retryTimer);
			window.clearTimeout(flushTimer);
		};
	}, [qc, enabled]);

	return <LiveContext.Provider value={status}>{children}</LiveContext.Provider>;
}

export const useLiveStatus = () => useContext(LiveContext);
