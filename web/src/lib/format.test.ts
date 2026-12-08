import { describe, expect, it } from "vitest";
import { formatDuration, formatMs, formatPct, formatUsd, relativeTime, slaState } from "./format";

const NOW = Date.parse("2026-12-08T10:00:00Z");
const at = (s: number) => new Date(NOW + s * 1000).toISOString();

describe("formatDuration", () => {
	it.each([
		[0, "0s"],
		[45, "45s"],
		[65, "1m 05s"],
		[3599, "59m 59s"],
		[3720, "1h 02m"],
		[90000, "1d 1h"],
	])("%i s → %s", (s, expected) => expect(formatDuration(s)).toBe(expected));
});

describe("slaState", () => {
	it("is none without a deadline", () => {
		expect(slaState(null, NOW)).toEqual({ tone: "none", label: "—", seconds: null });
	});
	it("counts down while there is time", () => {
		expect(slaState(at(95), NOW)).toEqual({ tone: "ok", label: "1m 35s", seconds: 95 });
	});
	it("warns in the last 30 seconds", () => {
		expect(slaState(at(30), NOW).tone).toBe("soon");
		expect(slaState(at(31), NOW).tone).toBe("ok");
	});
	it("goes negative and red when overdue", () => {
		expect(slaState(at(-75), NOW)).toEqual({ tone: "overdue", label: "-1m 15s", seconds: -75 });
	});
});

describe("relativeTime", () => {
	it.each([
		[-2, "just now"],
		[-12, "12s ago"],
		[-300, "5m ago"],
		[-3 * 3600, "3h ago"],
		[-2 * 86400, "2d ago"],
		[120, "in 2m 00s"],
	])("offset %i s → %s", (s, expected) => expect(relativeTime(at(s), NOW)).toBe(expected));
	it("falls back to a date after a week", () => {
		expect(relativeTime(at(-10 * 86400), NOW)).toBe("28 Nov 2026");
	});
});

describe("number formatting", () => {
	it("formats percentages", () => {
		expect(formatPct(0.933, 1)).toBe("93.3%");
		expect(formatPct(null)).toBe("—");
	});
	it("keeps sub-cent costs readable", () => {
		expect(formatUsd(0.0042)).toBe("$0.0042");
		expect(formatUsd(1.5)).toBe("$1.50");
		expect(formatUsd(0)).toBe("$0");
	});
	it("formats latency", () => {
		expect(formatMs(850)).toBe("850 ms");
		expect(formatMs(2100)).toBe("2.1 s");
		expect(formatMs(12_400)).toBe("12 s");
	});
});
