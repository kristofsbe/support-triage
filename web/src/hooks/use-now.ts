import { useEffect, useState } from "react";

/** Current time in ms, re-rendering every `intervalMs` (client only; 0 during SSR). */
export function useNow(intervalMs = 1000): number {
	const [now, setNow] = useState(() => (typeof window === "undefined" ? 0 : Date.now()));
	useEffect(() => {
		setNow(Date.now());
		const id = window.setInterval(() => setNow(Date.now()), intervalMs);
		return () => window.clearInterval(id);
	}, [intervalMs]);
	return now;
}
