import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { EvalReport } from "#/api/types";
import sample from "#/test/fixtures/sample-eval-report.json";
import { CalibrationChart } from "./calibration-chart";
import { ComparisonTable } from "./comparison-table";
import { ConfusionMatrix } from "./confusion-matrix";
import { FieldAccuracyChart } from "./field-accuracy-chart";
import { ReportDetail } from "./report-detail";
import { ThresholdCurveChart } from "./threshold-curve-chart";

// Fixture is clearly-labelled SAMPLE data (synthetic: true) used only for these component tests.
const report = sample as unknown as EvalReport;

describe("sample fixture", () => {
	it("is marked as synthetic sample data", () => {
		expect(report.setup).toBe("SAMPLE");
		expect(report.synthetic).toBe(true);
		expect(report.description).toMatch(/not a real run/);
	});
});

describe("ComparisonTable", () => {
	it("shows one row per report with the synthetic badge", () => {
		render(<ComparisonTable reports={[report]} />);
		const row = screen.getByTestId("comparison-row");
		expect(within(row).getByText("SAMPLE")).toBeInTheDocument();
		expect(within(row).getByTestId("synthetic-badge")).toHaveTextContent(/not a result/i);
		expect(within(row).getByText("93.3%")).toBeInTheDocument();
		expect(within(row).getByText("$0.0040")).toBeInTheDocument();
		expect(within(row).getByText("2.1 s")).toBeInTheDocument();
	});
});

describe("ComparisonTable keyboard", () => {
	it("selects a row from a focusable button", async () => {
		const onSelect = vi.fn();
		render(<ComparisonTable reports={[report]} onSelect={onSelect} />);
		const btn = screen.getByRole("button", { name: "SAMPLE" });
		btn.focus();
		await userEvent.keyboard("{Enter}");
		expect(onSelect).toHaveBeenCalledWith(report.name);
	});
});

describe("ConfusionMatrix", () => {
	it("renders an n×n grid with the counts", () => {
		const { labels, matrix } = report.confusion ?? { labels: [], matrix: [] };
		render(<ConfusionMatrix labels={labels} matrix={matrix} />);
		const cells = screen.getAllByTestId("confusion-cell");
		expect(cells).toHaveLength(labels.length * labels.length);
		expect(cells[0]).toHaveTextContent(String(matrix[0]?.[0]));
		expect(cells[0]).toHaveAttribute(
			"title",
			expect.stringContaining("expected breakdown, predicted breakdown"),
		);
	});
	it("handles an empty matrix", () => {
		render(<ConfusionMatrix labels={[]} matrix={[]} />);
		expect(screen.getByText(/no confusion data/i)).toBeInTheDocument();
	});
});

describe("charts", () => {
	it("renders the per-field accuracy chart", () => {
		const { container } = render(<FieldAccuracyChart fields={report.metrics.field_accuracy ?? {}} />);
		expect(screen.getByTestId("field-accuracy-chart")).toBeInTheDocument();
		expect(container.querySelector("svg.recharts-surface")).not.toBeNull();
		expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8);
	});
	it("renders the threshold curve with both series", () => {
		const { container } = render(
			<ThresholdCurveChart points={report.threshold_curve ?? []} current={0.85} />,
		);
		expect(container.querySelectorAll(".recharts-line")).toHaveLength(2);
		expect(screen.getByText("Wrong auto-send rate")).toBeInTheDocument();
		expect(screen.getByText("Review share")).toBeInTheDocument();
	});
	it("renders calibration points for non-empty bins plus the diagonal", () => {
		const { container } = render(<CalibrationChart bins={report.calibration ?? []} />);
		const nonEmpty = (report.calibration ?? []).filter((b) => b.count > 0).length;
		expect(container.querySelectorAll(".recharts-scatter-symbol")).toHaveLength(nonEmpty);
		expect(container.querySelectorAll(".recharts-line")).toHaveLength(2);
	});
	it("shows empty states instead of blank charts", () => {
		render(<CalibrationChart bins={[]} />);
		render(<ThresholdCurveChart points={[]} />);
		expect(screen.getByText(/no calibration data/i)).toBeInTheDocument();
		expect(screen.getByText(/no threshold sweep/i)).toBeInTheDocument();
	});
});

describe("ReportDetail", () => {
	it("renders headline metrics, every chart and the synthetic badge", () => {
		render(<ReportDetail report={report} all={[report]} />);
		expect(screen.getByTestId("synthetic-badge")).toBeInTheDocument();
		expect(screen.getAllByText("Wrong auto-send rate").length).toBeGreaterThan(0);
		expect(screen.getByTestId("confusion-matrix")).toBeInTheDocument();
		expect(screen.getByTestId("field-accuracy-chart")).toBeInTheDocument();
		expect(screen.getByTestId("threshold-curve-chart")).toBeInTheDocument();
		expect(screen.getByTestId("calibration-chart")).toBeInTheDocument();
		expect(screen.getByTestId("cost-latency")).toHaveTextContent("$0.0040");
	});
});
