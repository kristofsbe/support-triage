/** Formatting helpers (pure; unit-tested). */

const pad = (n: number) => String(n).padStart(2, "0");

export interface SlaState {
	/** "none" when no deadline, "ok", "soon" (< 25% of a 2-minute window or < 30 s), "overdue". */
	tone: "none" | "ok" | "soon" | "overdue";
	label: string;
	/** Signed seconds remaining (negative when overdue). */
	seconds: number | null;
}

/** Compact duration: 45s, 3m 05s, 1h 02m, 2d 4h. */
export function formatDuration(totalSeconds: number): string {
	const s = Math.max(0, Math.floor(totalSeconds));
	if (s < 60) return `${s}s`;
	const m = Math.floor(s / 60);
	if (m < 60) return `${m}m ${pad(s % 60)}s`;
	const h = Math.floor(m / 60);
	if (h < 24) return `${h}h ${pad(m % 60)}m`;
	const d = Math.floor(h / 24);
	return `${d}d ${h % 24}h`;
}

/** Countdown to an SLA deadline. Closed/sent tickets should pass `null` for `dueAt`. */
export function slaState(dueAt: string | null | undefined, now: number): SlaState {
	if (!dueAt) return { tone: "none", label: "—", seconds: null };
	const seconds = Math.round((Date.parse(dueAt) - now) / 1000);
	if (seconds < 0) return { tone: "overdue", label: `-${formatDuration(-seconds)}`, seconds };
	return { tone: seconds <= 30 ? "soon" : "ok", label: formatDuration(seconds), seconds };
}

/** "just now", "12s ago", "5m ago", "3h ago", "2d ago", then a short date. */
export function relativeTime(iso: string | null | undefined, now: number): string {
	if (!iso) return "—";
	const t = Date.parse(iso);
	const s = Math.round((now - t) / 1000);
	if (s < -5) return `in ${formatDuration(-s)}`;
	if (s < 5) return "just now";
	if (s < 60) return `${s}s ago`;
	const m = Math.floor(s / 60);
	if (m < 60) return `${m}m ago`;
	const h = Math.floor(m / 60);
	if (h < 24) return `${h}h ago`;
	const d = Math.floor(h / 24);
	if (d < 7) return `${d}d ago`;
	return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
	if (!iso) return "—";
	return new Date(iso).toLocaleString("en-GB", {
		day: "numeric",
		month: "short",
		hour: "2-digit",
		minute: "2-digit",
		second: "2-digit",
	});
}

export function formatPct(v: number | null | undefined, digits = 0): string {
	if (v === null || v === undefined || Number.isNaN(v)) return "—";
	return `${(v * 100).toFixed(digits)}%`;
}

/** USD with enough precision for sub-cent LLM costs. */
export function formatUsd(v: number | null | undefined): string {
	if (v === null || v === undefined) return "—";
	if (v === 0) return "$0";
	if (Math.abs(v) < 0.01) return `$${v.toFixed(4)}`;
	return `$${v.toFixed(2)}`;
}

export function formatMs(v: number | null | undefined): string {
	if (v === null || v === undefined) return "—";
	if (v < 1000) return `${Math.round(v)} ms`;
	return `${(v / 1000).toFixed(v < 10_000 ? 1 : 0)} s`;
}

export function formatTokens(n: number | null | undefined): string {
	if (!n) return "0";
	return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

export function formatBytes(n: number | null | undefined): string {
	if (!n) return "0 B";
	if (n < 1024) return `${n} B`;
	if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
	return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const shortId = (id: string) => id.slice(0, 8);
