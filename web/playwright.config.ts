import { defineConfig, devices } from "@playwright/test";

const PORT = 3100;
const baseURL = `http://localhost:${PORT}`;

/**
 * `pnpm e2e`   — end-to-end tests against the running backend (http://localhost:8100).
 * `pnpm media` — records the demo video + screenshots into ../media (see scripts/media.ts).
 */
export default defineConfig({
	fullyParallel: false,
	workers: 1,
	forbidOnly: !!process.env.CI,
	retries: process.env.CI ? 1 : 0,
	reporter: [["list"]],
	use: { baseURL, trace: "retain-on-failure" },
	webServer: {
		command: "pnpm dev",
		url: baseURL,
		reuseExistingServer: true,
		timeout: 60_000,
	},
	projects: [
		{
			name: "e2e",
			testDir: "./e2e",
			timeout: 90_000,
			expect: { timeout: 30_000 },
			use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
		},
		{
			name: "media",
			testDir: "./scripts",
			testMatch: /media\.ts$/,
			timeout: 6 * 60_000,
			expect: { timeout: 60_000 },
			use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
		},
	],
});
