import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useUrlSearchInput } from "./use-url-search-input";

beforeEach(() => {
	vi.useFakeTimers();
});
afterEach(() => {
	vi.useRealTimers();
});

function setup(initial = "") {
	const commit = vi.fn();
	const hook = renderHook(({ url }) => useUrlSearchInput(url, commit, 250), {
		initialProps: { url: initial },
	});
	return { commit, hook };
}

describe("useUrlSearchInput", () => {
	it("debounces typing into a single commit", () => {
		const { commit, hook } = setup();
		act(() => hook.result.current[1]("b"));
		act(() => hook.result.current[1]("bo"));
		act(() => hook.result.current[1]("boiler"));
		expect(hook.result.current[0]).toBe("boiler");
		expect(commit).not.toHaveBeenCalled();
		act(() => vi.advanceTimersByTime(250));
		expect(commit).toHaveBeenCalledExactlyOnceWith("boiler");
	});

	it("keeps typing when the URL catches up with an earlier commit", () => {
		const { commit, hook } = setup();
		act(() => hook.result.current[1]("bo"));
		act(() => vi.advanceTimersByTime(250));
		act(() => hook.result.current[1]("boi"));
		hook.rerender({ url: "bo" }); // navigation for the first commit lands
		expect(hook.result.current[0]).toBe("boi");
		act(() => vi.advanceTimersByTime(250));
		expect(commit).toHaveBeenLastCalledWith("boi");
	});

	it("follows external URL changes without pushing the old value back", () => {
		const { commit, hook } = setup("boiler");
		hook.rerender({ url: "" }); // Back button / reset / sidebar link
		expect(hook.result.current[0]).toBe("");
		act(() => vi.advanceTimersByTime(1000));
		expect(commit).not.toHaveBeenCalled();
	});

	it("cancels a pending commit when the URL changes externally", () => {
		const { commit, hook } = setup("a");
		act(() => hook.result.current[1]("abc"));
		hook.rerender({ url: "" });
		act(() => vi.advanceTimersByTime(1000));
		expect(commit).not.toHaveBeenCalled();
		expect(hook.result.current[0]).toBe("");
	});
});
