/**
 * `pnpm media` — records the demo walkthrough as a video + screenshots into the repo-root `media/` folder,
 * then converts the video to `media/demo.gif` with ffmpeg.
 *
 * Assumes the backend + worker are up in demo mode. It resets nothing: run
 * `cd backend && uv run python -m app.cli reset` first for a clean inbox.
 */
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { type BrowserContext, expect, type Page, test } from "@playwright/test";

const ROOT = resolve(import.meta.dirname, "..", "..");
const MEDIA = resolve(ROOT, "media");
const TMP = resolve(import.meta.dirname, "..", "media-tmp");
const API = (process.env.VITE_API_URL ?? "http://localhost:8100").replace(/\/$/, "");
const SIZE = { width: 1440, height: 900 };
const MAX_GIF_BYTES = 8 * 1024 * 1024;

/** A small caption card pinned bottom-left, so the GIF explains itself. */
async function caption(page: Page, text: string) {
	await page.evaluate((t) => {
		let el = document.getElementById("__media_caption");
		if (!el) {
			el = document.createElement("div");
			el.id = "__media_caption";
			Object.assign(el.style, {
				position: "fixed",
				left: "240px",
				bottom: "20px",
				zIndex: "9999",
				padding: "10px 16px",
				borderRadius: "10px",
				background: "rgba(17,17,20,0.92)",
				color: "white",
				font: "600 15px/1.4 'Inter Variable', system-ui, sans-serif",
				boxShadow: "0 8px 30px rgba(0,0,0,.35)",
				border: "1px solid rgba(255,255,255,.12)",
				pointerEvents: "none",
			});
			document.body.appendChild(el);
		}
		el.textContent = t;
	}, text);
}

async function shot(page: Page, name: string) {
	await page.evaluate(() => {
		const el = document.getElementById("__media_caption");
		if (el) el.style.display = "none";
	});
	await page.screenshot({ path: resolve(MEDIA, name) });
	await page.evaluate(() => {
		const el = document.getElementById("__media_caption");
		if (el) el.style.display = "block";
	});
}

/**
 * Lossless frame capture via the Chrome DevTools screencast (frames only arrive when the screen changes).
 * Playwright's own WebM is lossy, and its compression noise makes every GIF frame differ, so the GIF is
 * built from these PNG frames instead; the WebM is kept alongside as the video recording.
 */
async function startScreencast(context: BrowserContext, page: Page, dir: string) {
	mkdirSync(dir, { recursive: true });
	const cdp = await context.newCDPSession(page);
	const frames: { file: string; ts: number }[] = [];
	cdp.on("Page.screencastFrame", (f) => {
		const file = resolve(dir, `${String(frames.length).padStart(5, "0")}.png`);
		writeFileSync(file, Buffer.from(f.data, "base64"));
		frames.push({ file, ts: f.metadata.timestamp ?? Date.now() / 1000 });
		void cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => undefined);
	});
	await cdp.send("Page.startScreencast", { format: "png", maxWidth: SIZE.width, maxHeight: SIZE.height });
	return async () => {
		await cdp.send("Page.stopScreencast").catch(() => undefined);
		return frames;
	};
}

function toGif(frames: { file: string; ts: number }[], out: string) {
	if (frames.length < 2) throw new Error("no screencast frames captured");
	// Faster playback for the long "emails arriving" stretch keeps the GIF short; retry smaller if too big.
	const attempts = [
		{ speed: 1.5, width: 1200, colors: 128 },
		{ speed: 1.8, width: 1200, colors: 96 },
		{ speed: 2.2, width: 1100, colors: 64 },
	];
	for (const a of attempts) {
		const list = resolve(TMP, "frames.txt");
		const lines: string[] = [];
		frames.forEach((f, i) => {
			const next = frames[i + 1]?.ts ?? f.ts + 2;
			lines.push(`file '${f.file}'`, `duration ${Math.max(0.01, (next - f.ts) / a.speed).toFixed(3)}`);
		});
		lines.push(`file '${frames.at(-1)?.file}'`);
		writeFileSync(list, `${lines.join("\n")}\n`);
		const vf = [
			"fps=12",
			`scale=${a.width}:-1:flags=lanczos`,
			`split[s0][s1];[s0]palettegen=max_colors=${a.colors}:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle`,
		].join(",");
		execFileSync("ffmpeg", [
			"-y",
			"-loglevel",
			"error",
			"-f",
			"concat",
			"-safe",
			"0",
			"-i",
			list,
			"-vf",
			vf,
			"-loop",
			"0",
			out,
		]);
		const size = statSync(out).size;
		console.log(
			`demo.gif: ${(size / 1024 / 1024).toFixed(1)} MB (speed ${a.speed}x, ${a.width}px, ${a.colors} colours)`,
		);
		if (size <= MAX_GIF_BYTES) return;
	}
}

test("record demo media", async ({ browser, request }) => {
	const settings = await (await request.get(`${API}/v1/settings`)).json();
	expect(settings.demo_mode, "backend must run with DEMO_MODE=true").toBe(true);

	mkdirSync(MEDIA, { recursive: true });
	rmSync(TMP, { recursive: true, force: true });
	const context = await browser.newContext({
		viewport: SIZE,
		colorScheme: "dark",
		recordVideo: { dir: TMP, size: SIZE },
	});
	const page = await context.newPage();
	// Pulsing status dots repaint every frame and bloat the GIF; freeze them for the recording.
	await page.addInitScript(() => {
		document.addEventListener("DOMContentLoaded", () => {
			const style = document.createElement("style");
			style.textContent = ".animate-pulse-dot{animation:none!important}";
			document.head.appendChild(style);
		});
	});

	// 1 — Inbox; press Play demo and watch emails arrive and get triaged live.
	await page.goto("/");
	await expect(page.getByTestId("live-status")).toHaveText(/Live/);
	const stopScreencast = await startScreencast(context, page, resolve(TMP, "frames"));
	await caption(page, "Calora support inbox — 20 customer emails (NL / FR / EN) are about to arrive");
	await page.waitForTimeout(2500);
	await page.getByTestId("play-demo").click();
	await caption(page, "Emails stream in and are triaged live: category, priority, language, route");
	const rows = page.getByTestId("ticket-row");
	await expect(rows.nth(5)).toBeVisible({ timeout: 60_000 });
	await expect(page.locator('[data-testid="status-chip"][data-status="auto_sent"]').first()).toBeVisible();
	await caption(page, "Safe, simple questions are auto-sent — everything else waits for a human");
	await expect(page.locator('[data-testid="status-chip"][data-status="escalated"]').first()).toBeVisible({
		timeout: 60_000,
	});
	await caption(
		page,
		"A gas-smell email is flagged as safety: instructions sent at once, escalated, SLA timer running",
	);
	await page.waitForTimeout(9000);
	await expect(rows)
		.toHaveCount(20, { timeout: 90_000 })
		.catch(() => undefined);
	await page.waitForTimeout(2000);
	await shot(page, "inbox.png");

	// 2 — The safety ticket.
	await page.locator('[data-testid="status-chip"][data-status="escalated"]').first().click();
	await expect(page.getByTestId("ai-panel")).toBeVisible();
	await caption(
		page,
		"Safety: rules + model agree, the fixed safety template went out, a human must follow up",
	);
	await page.waitForTimeout(3500);
	await page.getByTestId("workflow-timeline").scrollIntoViewIfNeeded();
	await caption(page, "Every workflow step is persisted: latency, tokens, cost — the review node is parked");
	await page.waitForTimeout(3500);

	// 3 — Review queue: approve the top item with the keyboard.
	await page.getByRole("link", { name: /^Review/ }).click();
	const items = page.getByTestId("review-item");
	await expect(items.first()).toBeVisible();
	await caption(
		page,
		"Review queue, sorted by SLA risk — j / k to move, a to approve, e to edit, r to reject",
	);
	await page.waitForTimeout(2500);
	await page.keyboard.press("j");
	await page.waitForTimeout(1000);
	await page.keyboard.press("j");
	await page.waitForTimeout(1000);
	// Approve a regular review item (safety escalations have no AI draft by design).
	const queue = await (await request.get(`${API}/v1/review`)).json();
	const target = queue.items.find((t: { status: string }) => t.status === "awaiting_review");
	expect(target, "need an awaiting_review ticket").toBeTruthy();
	const approvedId: string = target.id;
	await page.locator(`[data-testid="review-item"][data-ticket-id="${approvedId}"]`).click();
	await expect(page.getByTestId("reply-textarea")).not.toBeEmpty();
	await page.waitForTimeout(1500);
	await shot(page, "review.png");
	await caption(page, "The AI draft cites the knowledge base; the agent approves it with a single key");
	await page.waitForTimeout(2000);
	await page.keyboard.press("a");
	await expect(page.locator(`[data-testid="review-item"][data-ticket-id="${approvedId}"]`)).toHaveCount(0);
	await page.waitForTimeout(2000);

	// 4 — The approved ticket, now sent.
	await page.goto(`/tickets/${approvedId}`);
	await caption(page, "Approved → the worker resumes the workflow and sends the reply");
	await expect(page.getByTestId("ticket-page")).toHaveAttribute("data-status", "sent", { timeout: 60_000 });
	await page.waitForTimeout(3000);

	// A review ticket with draft, citations and CRM context for the static screenshot.
	const review = await (await request.get(`${API}/v1/review`)).json();
	const withDraft =
		review.items.find((t: { category: string }) => t.category !== "safety") ?? review.items[0];
	if (withDraft) {
		await page.goto(`/tickets/${withDraft.id}`);
		await expect(page.getByTestId("crm-card")).toBeVisible();
		await caption(
			page,
			"Ticket view: original email, AI analysis with reason codes, CRM context, editable draft",
		);
		await page.waitForTimeout(3500);
		await shot(page, "ticket.png");
		const chip = page.getByTestId("citation-chip").first();
		if (await chip.isVisible()) {
			await chip.scrollIntoViewIfNeeded();
			await chip.click();
			await expect(page.getByTestId("kb-sheet")).toBeVisible();
			await caption(page, "Citations open the knowledge-base article the reply is grounded in");
			await page.waitForTimeout(3000);
			await page.keyboard.press("Escape");
		}
	}

	// 5 — Knowledge base hybrid search.
	await page.getByRole("link", { name: "Knowledge base" }).click();
	await caption(page, "Hybrid retrieval: pgvector + Postgres full-text, merged with reciprocal rank fusion");
	await page.getByTestId("kb-search").pressSequentially("foutcode E12", { delay: 70 });
	await expect(page.getByTestId("kb-hit").first()).toBeVisible();
	await page.waitForTimeout(3000);
	await shot(page, "kb.png");

	// 6 — Evals.
	await page.getByRole("link", { name: "Evals" }).click();
	await expect(page.getByTestId("evals-empty").or(page.getByTestId("evals-page"))).toBeVisible();
	await caption(page, "Evals: model comparison, confusion matrix, threshold curve and calibration per setup");
	await page.waitForTimeout(3000);
	await shot(page, "evals.png");

	const frames = await stopScreencast();
	const video = page.video();
	await context.close();
	const videoPath = await video?.path();
	if (!videoPath) throw new Error("no video recorded");
	copyFileSync(videoPath, resolve(TMP, "demo.webm"));
	toGif(frames, resolve(MEDIA, "demo.gif"));
	rmSync(resolve(TMP, "frames"), { recursive: true, force: true });
	// media-tmp/demo.webm (git-ignored) is kept as the raw video recording.
});
