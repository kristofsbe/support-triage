import { describe, expect, it } from "vitest";
import { parseTicketEvent } from "./use-live-updates";

describe("parseTicketEvent", () => {
	it("parses ticket events", () => {
		expect(parseTicketEvent('{"event":"ticket.step","ticket_id":"abc","node":"classify"}')).toEqual({
			event: "ticket.step",
			ticket_id: "abc",
			node: "classify",
		});
	});
	it("ignores malformed payloads", () => {
		expect(parseTicketEvent("not json")).toBeNull();
		expect(parseTicketEvent('{"ok":true}')).toBeNull();
	});
});
