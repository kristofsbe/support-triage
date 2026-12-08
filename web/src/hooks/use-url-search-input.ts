import { useCallback, useEffect, useRef, useState } from "react";

/**
 * A search box mirrored into the URL. Typing updates local state and commits to the URL after `delay` ms;
 * when the URL changes from elsewhere (Back/Forward, a nav link, a reset button) the box follows it.
 * Navigation happens from the change handler, never from an effect, so the two can't fight.
 */
export function useUrlSearchInput(urlValue: string, commit: (value: string) => void, delay = 250) {
	const [value, setValue] = useState(urlValue);
	const committed = useRef(urlValue);
	const timer = useRef<number | undefined>(undefined);
	const commitRef = useRef(commit);
	useEffect(() => {
		commitRef.current = commit;
	});

	useEffect(() => {
		if (urlValue === committed.current) return;
		committed.current = urlValue;
		window.clearTimeout(timer.current);
		setValue(urlValue);
	}, [urlValue]);

	useEffect(() => () => window.clearTimeout(timer.current), []);

	const onChange = useCallback(
		(next: string) => {
			setValue(next);
			window.clearTimeout(timer.current);
			timer.current = window.setTimeout(() => {
				if (next === committed.current) return;
				committed.current = next;
				commitRef.current(next);
			}, delay);
		},
		[delay],
	);

	return [value, onChange] as const;
}
