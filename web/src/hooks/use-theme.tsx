import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";

export type ThemePreference = "light" | "dark" | "system";
const STORAGE_KEY = "triage-theme";

/** Runs before paint (inlined in <head>) so the first frame already has the right theme. */
export const themeInitScript = `(function(){try{var p=localStorage.getItem("${STORAGE_KEY}")||"system";var d=p==="dark"||(p==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d);}catch(e){}})();`;

interface ThemeContextValue {
	preference: ThemePreference;
	resolved: "light" | "dark";
	setPreference: (p: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function systemDark() {
	return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
	const [preference, setPref] = useState<ThemePreference>("system");
	const [resolved, setResolved] = useState<"light" | "dark">("light");

	useEffect(() => {
		const stored = localStorage.getItem(STORAGE_KEY) as ThemePreference | null;
		if (stored === "light" || stored === "dark" || stored === "system") setPref(stored);
	}, []);

	useEffect(() => {
		const mq = window.matchMedia("(prefers-color-scheme: dark)");
		const apply = () => {
			const dark = preference === "dark" || (preference === "system" && systemDark());
			document.documentElement.classList.toggle("dark", dark);
			setResolved(dark ? "dark" : "light");
		};
		apply();
		mq.addEventListener("change", apply);
		return () => mq.removeEventListener("change", apply);
	}, [preference]);

	const setPreference = useCallback((p: ThemePreference) => {
		localStorage.setItem(STORAGE_KEY, p);
		setPref(p);
	}, []);

	return (
		<ThemeContext.Provider value={{ preference, resolved, setPreference }}>{children}</ThemeContext.Provider>
	);
}

export function useTheme(): ThemeContextValue {
	const ctx = useContext(ThemeContext);
	if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
	return ctx;
}
