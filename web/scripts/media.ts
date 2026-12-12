/** Capture a real review and local delivery. Requires a fresh, seeded demo stack and ffmpeg. */
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Locator, type Page, test } from "@playwright/test";
import { API, demoSubject, ticketStatus } from "../e2e/helpers";

const MEDIA = resolve(import.meta.dirname, "../../media");
const TMP = resolve(import.meta.dirname, "../media-tmp/walkthrough");
const MAILPIT = "http://localhost:8125/api/v1";
const reply = `Hi Emma,

Since E05 has appeared three times this week, a technician should check the connection between the two units.

Is this the Noordwind NW-AQ6 we have on file? Please confirm the model and serial number on the rating plate so we can pass the right details to our service team.

Kind regards,
The Calora team`;

type Shot = { label: string; caption: string; images: Buffer[]; seconds: number; before?: Buffer };

async function capture(panel: Locator) {
	return panel.screenshot({ animations: "disabled", caret: "hide" });
}

async function still(page: Page, name: string) {
	await page.screenshot({ path: resolve(MEDIA, `${name}.png`), animations: "disabled", scale: "css" });
}

// Keep captions outside the app. Use lossless crops of the actual panels at twice CSS resolution.
async function render(page: Page, ticket: number, shots: Shot[]) {
	const font = readFileSync(
		resolve(
			import.meta.dirname,
			"../node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2",
		),
	).toString("base64");
	const list: string[] = [];
	let duration = 0;
	for (const [index, shot] of shots.entries()) {
		const frames = shot.before ? [{ images: [shot.before], seconds: 1.5 }, shot] : [shot];
		for (const frame of frames) {
			await page.setContent(`<!doctype html><style>
			@font-face { font-family: Inter; src:url(data:font/woff2;base64,${font}); font-weight:100 900 }
			* { box-sizing:border-box }
			body { margin:0; padding:46px 68px; color:#f4f8ff; background:radial-gradient(ellipse at 85% 105%,#133743,#111927 65%); font-family:Inter }
			header,footer { display:flex; align-items:center; justify-content:space-between; color:#b5c3d6; font-size:23px; font-weight:500 }
			b { color:#64e3c2; font-weight:650; letter-spacing:2px; text-transform:uppercase; font-size:22px }
			h1 { margin:22px 0 30px; letter-spacing:-1.6px; font-size:45px; font-weight:630 }
			main { height:610px; display:flex; gap:20px; flex-direction:column; align-items:center; justify-content:center }
			img { max-width:100%; min-height:0; object-fit:contain; filter:drop-shadow(0 10px 20px #0003) }
			footer { margin-top:30px; font-size:21px }
			span { display:flex; gap:9px }
			i { width:68px; height:6px; border-radius:4px; background:#344354 }
			i.active { background:#64e3c2 }
		</style>
		<header><b>0${index + 1} &nbsp; / &nbsp; ${shot.label}</b>Calora &nbsp; / &nbsp; T-${ticket} &nbsp; · &nbsp; Emma Clarke</header>
		<h1>${shot.caption}</h1>
		<main>${frame.images.map((image) => `<img src="data:image/png;base64,${image.toString("base64")}">`).join("")}</main>
		<footer>Fictional email &nbsp; · &nbsp; Recorded model outputs &nbsp; · &nbsp; Local delivery
		<span>${shots.map((_, i) => `<i class="${i <= index ? "active" : ""}"></i>`).join("")}</span></footer>`);
			await page.evaluate(() => document.fonts.ready);
			const file = `scene-${index}${frame === shot ? "" : "-edit"}.png`;
			await page.screenshot({ path: resolve(TMP, file) });
			duration += frame.seconds;
			list.push(`file '${file}'`, `duration ${frame.seconds}`);
		}
	}
	list.push(`file 'scene-${shots.length - 1}.png'`);
	writeFileSync(resolve(TMP, "shots.txt"), list.join("\n"));
	const input = ["-y", "-loglevel", "error", "-f", "concat", "-i", "shots.txt", "-t", String(duration)];
	execFileSync(
		"ffmpeg",
		[
			...input,
			"-vf",
			"fps=24",
			"-c:v",
			"libx264",
			"-crf",
			"15",
			"-pix_fmt",
			"yuv420p",
			"-movflags",
			"+faststart",
			resolve(MEDIA, "demo.mp4"),
		],
		{ cwd: TMP },
	);
	const gif =
		"fps=2,scale=1080:-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle";
	execFileSync("ffmpeg", [...input, "-vf", gif, "-loop", "0", resolve(MEDIA, "demo.gif")], { cwd: TMP });
}

test("edit Emma's breakdown reply and verify local delivery", async ({ browser, request }) => {
	expect(new URL(API).hostname).toMatch(/^(localhost|127\.0\.0\.1)$/);
	expect(await (await request.get(`${API}/v1/policy`)).json()).toMatchObject({
		demo_mode: true,
		llm_mode: "replay",
		crm_backend: "postgres",
	});
	expect((await (await request.get(`${API}/v1/tickets`)).json()).total, "use an empty demo inbox").toBe(0);
	mkdirSync(TMP, { recursive: true });
	mkdirSync(MEDIA, { recursive: true });
	const page = await browser.newPage({
		viewport: { width: 1440, height: 900 },
		deviceScaleFactor: 2,
		colorScheme: "dark",
	});
	const shots: Shot[] = [];
	await page.goto("/");
	await expect(page.getByTestId("live-status")).toHaveText("Live");
	await expect(await request.post(`${API}/v1/demo/play?interval_s=0.5`)).toBeOK();
	await expect(page.getByTestId("ticket-row")).toHaveCount(20);
	await expect(page.locator('[data-status="processing"]')).toHaveCount(0);
	await expect(page.locator('[data-status="failed"]')).toHaveCount(0);
	await expect(page.locator('[data-status="escalated"]').first()).toBeVisible();
	await expect(page.locator('[data-status="auto_sent"]').first()).toBeVisible();
	const row = page.getByTestId("ticket-row").filter({ hasText: demoSubject("demo-03") });
	await row.hover();
	await still(page, "inbox");
	const id = await row.getAttribute("data-ticket-id");
	if (!id) throw new Error("Missing demo ticket");
	await row.click();
	await expect(page.getByTestId("ticket-page")).toHaveAttribute("data-status", "awaiting_review");
	await expect(page.getByTestId("crm-card")).toContainText("NW-AQ6");
	await still(page, "ticket");
	shots.push({
		label: "Incoming email",
		caption: "E05 has come back three times this week",
		seconds: 5,
		images: [await capture(page.getByTestId("email-panel"))],
	});
	const crm = await capture(page.getByTestId("crm-card"));
	await page.getByRole("link", { name: /^Review/ }).click();
	const item = page.locator(`[data-testid="review-item"][data-ticket-id="${id}"]`);
	await item.click();
	const preview = page.getByTestId("review-preview");
	await expect(preview).toContainText("Missing information");
	await expect(page.getByTestId("reply-textarea")).toHaveValue(/Hi Emma/);
	await still(page, "review");
	shots.push({
		label: "Review queue",
		caption: "Breakdowns always go to an agent",
		seconds: 5,
		images: [await capture(item), await capture(preview.locator("section").first())],
	});
	shots.push({
		label: "Customer record",
		caption: "The CRM lists a Noordwind NW-AQ6",
		seconds: 4,
		images: [crm],
	});
	const citation = page.getByTestId("citation-chip").filter({ hasText: "KB-EN-002" });
	await citation.hover();
	const editor = page.getByTestId("reply-textarea");
	await editor.evaluate((field: HTMLTextAreaElement) => {
		const phrase = "whether the heat pump is still heating normally between the errors";
		const start = field.value.indexOf(phrase);
		if (start < 0) throw new Error("Recorded draft changed");
		field.focus();
		field.setSelectionRange(start, start + phrase.length);
	});
	shots.push({
		label: "Model draft",
		caption: "The draft asks if the pump still heats. Emma said it does.",
		seconds: 6,
		images: [await capture(page.getByTestId("draft-editor"))],
	});
	await citation.click();
	const sheet = page.getByTestId("kb-sheet");
	await expect(sheet).toContainText("If E05 returns");
	await sheet.evaluate(async (el) => {
		await Promise.all(el.getAnimations().map((animation) => animation.finished));
	});
	await page.setViewportSize({ width: 1440, height: 600 });
	await sheet.getByText("If E05 returns").evaluate((el) => el.scrollIntoView({ block: "start" }));
	const bounds = await sheet.boundingBox();
	const paragraph = await sheet.locator("p").filter({ hasText: "If E05 returns" }).boundingBox();
	if (!bounds || !paragraph) throw new Error("Missing citation");
	const clip = { ...bounds, height: paragraph.y + paragraph.height - bounds.y + 10 };
	shots.push({
		label: "Check the citation",
		caption: "The service guide calls for a technician",
		seconds: 5,
		images: [await page.screenshot({ clip, animations: "disabled" })],
	});
	await page.keyboard.press("Escape");
	await page.setViewportSize({ width: 1440, height: 900 });
	await editor.fill(reply.slice(0, reply.indexOf("Is this")));
	const before = await capture(page.getByTestId("draft-editor"));
	await editor.fill(reply);
	await page.getByTestId("edit-send-button").hover();
	shots.push({
		label: "Agent edit",
		before,
		caption: "Ask Emma to confirm the model and serial number",
		seconds: 7,
		images: [await capture(page.getByTestId("draft-editor"))],
	});
	await page.getByTestId("edit-send-button").click();
	await expect.poll(() => ticketStatus(request, id)).toBe("sent");
	await page.setViewportSize({ width: 990, height: 900 });
	await page.goto(`/tickets/${id}`);
	await expect(page.getByTestId("ticket-page")).toContainText("CASE-");
	await expect(page.getByTestId("human-actions")).toContainText("Edit");
	const outbound = page.getByTestId("outbound-emails");
	await outbound.locator("summary").click();
	await expect(outbound).toContainText(reply);
	const detail = await (await request.get(`${API}/v1/tickets/${id}`)).json();
	const mail = await (await request.get(`${MAILPIT}/search?query=to:emma.clarke@mail.example`)).json();
	const message = `${MAILPIT}/message/${mail.messages[0].ID}`;
	const headers = await (await request.get(`${message}/headers`)).json();
	expect(headers["X-Calora-Ticket"]).toEqual([id]);
	const delivered = await (await request.get(message)).json();
	expect(delivered.Text.replaceAll("\r\n", "\n").trim()).toBe(reply);
	expect(delivered.Subject).toBe(`Re: ${detail.subject}`);
	shots.push({
		label: "Delivery",
		caption: `${detail.crm_case_ref} saved · Mailpit received the edit`,
		seconds: 6,
		images: [
			await capture(page.getByTestId("ticket-page").locator(":scope > div").first()),
			await capture(outbound),
		],
	});
	await page.setViewportSize({ width: 1440, height: 900 });
	await page.goto("/kb");
	await page.getByTestId("kb-search").fill("E05");
	await expect(page.getByTestId("kb-hit").first()).toContainText("E05");
	await still(page, "kb");
	await page.goto("/evals");
	await expect(page.getByTestId("comparison-table")).toBeVisible();
	await still(page, "evals");
	await page.close();
	const stage = await browser.newPage({ viewport: { width: 1440, height: 900 } });
	await render(stage, detail.number, shots);
	await stage.close();
});
