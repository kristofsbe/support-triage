import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown, stripMarkdown } from "./markdown";

describe("Markdown", () => {
	it("renders headings, lists and bold without HTML injection", () => {
		const { container } = render(
			<Markdown source={"Intro with **bold**.\n## Steps\n- one\n- two\n\n<script>x</script>"} />,
		);
		expect(screen.getByRole("heading", { name: "Steps" })).toBeInTheDocument();
		expect(screen.getAllByRole("listitem")).toHaveLength(2);
		expect(container.querySelector("strong")?.textContent).toBe("bold");
		expect(container.querySelector("script")).toBeNull();
	});
	it("strips markers for snippets", () => {
		expect(stripMarkdown("## Title\n**E12** means `high pressure`")).toBe("Title E12 means high pressure");
	});
});
