import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());

// Recharts' ResponsiveContainer measures its parent with ResizeObserver; jsdom has no layout, so report
// a fixed 600×300 box on observe.
class ResizeObserverStub {
	constructor(private readonly cb: ResizeObserverCallback) {}
	observe(target: Element) {
		const contentRect = { width: 600, height: 300, top: 0, left: 0, bottom: 300, right: 600, x: 0, y: 0 };
		this.cb([{ target, contentRect } as unknown as ResizeObserverEntry], this as unknown as ResizeObserver);
	}
	unobserve() {}
	disconnect() {}
}

// Give chart containers a size (jsdom has no layout); everything else (e.g. legends) stays 0 high.
const isChartBox = (el: HTMLElement) =>
	el.classList.contains("recharts-responsive-container") || el.dataset.slot === "chart";
for (const prop of ["clientWidth", "offsetWidth"] as const)
	Object.defineProperty(HTMLElement.prototype, prop, {
		configurable: true,
		get(this: HTMLElement) {
			return isChartBox(this) ? 600 : 0;
		},
	});
for (const prop of ["clientHeight", "offsetHeight"] as const)
	Object.defineProperty(HTMLElement.prototype, prop, {
		configurable: true,
		get(this: HTMLElement) {
			return isChartBox(this) ? 300 : 0;
		},
	});
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;

if (!window.matchMedia) {
	window.matchMedia = (query: string) =>
		({
			matches: false,
			media: query,
			onchange: null,
			addEventListener: () => {},
			removeEventListener: () => {},
			addListener: () => {},
			removeListener: () => {},
			dispatchEvent: () => false,
		}) as MediaQueryList;
}
