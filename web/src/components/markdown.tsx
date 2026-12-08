import type { ReactNode } from "react";

/** Inline `**bold**` and `` `code` `` → React nodes (no HTML injection). */
function inline(text: string, keyPrefix: string): ReactNode[] {
	const out: ReactNode[] = [];
	const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
	let last = 0;
	let i = 0;
	for (const m of text.matchAll(re)) {
		const idx = m.index ?? 0;
		if (idx > last) out.push(text.slice(last, idx));
		const tok = m[0];
		if (tok.startsWith("**")) out.push(<strong key={`${keyPrefix}-${i++}`}>{tok.slice(2, -2)}</strong>);
		else
			out.push(
				<code key={`${keyPrefix}-${i++}`} className="rounded bg-muted px-1 font-mono text-[0.85em]">
					{tok.slice(1, -1)}
				</code>,
			);
		last = idx + tok.length;
	}
	if (last < text.length) out.push(text.slice(last));
	return out;
}

/** Strip markdown markers for one-line snippets. */
export const stripMarkdown = (s: string) =>
	s
		.replace(/^#+\s*/gm, "")
		.replace(/\*\*([^*]+)\*\*/g, "$1")
		.replace(/`([^`]+)`/g, "$1")
		.replace(/^\s*[-*]\s+/gm, "• ")
		.replace(/\s+/g, " ")
		.trim();

/** Minimal markdown for KB articles: headings, bullet/numbered lists, paragraphs, bold, code. */
export function Markdown({ source }: { source: string }) {
	const blocks = source
		.replace(/^(#{1,4}\s.*)$/gm, "\n\n$1\n\n")
		.split(/\n{2,}/)
		.filter((b) => b.trim() !== "");
	return (
		<div className="space-y-3 text-sm leading-relaxed text-foreground/90">
			{blocks.map((block, bi) => {
				const key = `b${bi}`;
				const lines = block.split("\n").filter((l) => l.trim() !== "");
				const first = lines[0] ?? "";
				const heading = /^(#{1,4})\s+(.*)$/.exec(first);
				if (heading && lines.length === 1) {
					const level = heading[1]?.length ?? 2;
					return (
						<h3 key={key} className={level <= 2 ? "pt-2 text-sm font-semibold" : "pt-1 text-sm font-medium"}>
							{inline(heading[2] ?? "", key)}
						</h3>
					);
				}
				if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
					return (
						<ul key={key} className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
							{lines.map((l, li) => (
								// biome-ignore lint/suspicious/noArrayIndexKey: static content
								<li key={li}>{inline(l.replace(/^\s*[-*]\s+/, ""), `${key}-${li}`)}</li>
							))}
						</ul>
					);
				}
				if (lines.every((l) => /^\s*\d+[.)]\s+/.test(l))) {
					return (
						<ol key={key} className="list-decimal space-y-1 pl-5 marker:text-muted-foreground">
							{lines.map((l, li) => (
								// biome-ignore lint/suspicious/noArrayIndexKey: static content
								<li key={li}>{inline(l.replace(/^\s*\d+[.)]\s+/, ""), `${key}-${li}`)}</li>
							))}
						</ol>
					);
				}
				return (
					<p key={key} className="whitespace-pre-line">
						{inline(lines.join("\n").replace(/^#+\s*/, ""), key)}
					</p>
				);
			})}
		</div>
	);
}
