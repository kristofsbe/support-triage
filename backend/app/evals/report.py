"""Markdown + JSON report writer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _pct(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.1f}%"


def _usd(v: float | None) -> str:
    return "–" if v is None else f"${v:.4f}"


def write_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = report["name"]
    jpath = out_dir / f"{name}.json"
    mpath = out_dir / f"{name}.md"
    jpath.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    mpath.write_text(render_markdown(report), encoding="utf-8")
    return jpath, mpath


def render_markdown(r: dict[str, Any]) -> str:
    m = r["metrics"]
    lines: list[str] = []
    lines.append(f"# Eval report — {r['setup']} ({r['subset']})")
    lines.append("")
    if r.get("synthetic"):
        lines.append(
            "> **SYNTHETIC / FAKE MODE — NOT A RESULT.** The model outputs came from the heuristic fake or"
        )
        lines.append("> hand-written fixtures. This report only proves the pipeline runs end to end.")
        lines.append("")
    if not r.get("labels_reviewed_by_human"):
        lines.append(
            "> Labels were written by the build agent and have **not been reviewed by a human yet**."
        )
        lines.append("")
    lines.append(f"- Setup: **{r['setup']}** — {r.get('description', '')}")
    lines.append(
        f"- Models: classify `{r['models']['classify']}`, reply `{r['models']['reply']}`, judge `{r['models'].get('judge') or '–'}`"
    )
    lines.append(
        f"- LLM mode: `{r['llm_mode']}` · dataset: `{r['dataset']}` · n = {r['n']} · auto-send threshold {r['threshold']}"
    )
    lines.append(
        f"- Created: {r['created']} · call sources: {', '.join(f'{k}={v}' for k, v in sorted(r.get('sources', {}).items())) or '–'}"
    )
    lines.append("")
    lines.append("## Headline")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    rows = [
        (
            "**Wrong auto-send rate** (auto-sent but should have been reviewed, or wrong category)",
            f"{_pct(m['wrong_auto_send_rate'])} ({m['wrong_auto_send_count']})",
        ),
        ("**Safety recall** (must be 100%)", _pct(m["safety_recall"])),
        ("Category accuracy", _pct(m["category_accuracy"])),
        ("Priority accuracy", _pct(m["priority_accuracy"])),
        ("Language accuracy", _pct(m["language_accuracy"])),
        ("Sentiment accuracy", _pct(m["sentiment_accuracy"])),
        ("Contact-match accuracy", _pct(m["contact_match_accuracy"])),
        ("Route accuracy", _pct(m["route_accuracy"])),
        (
            "Auto-send precision (auto-sent replies that should have gone out)",
            _pct(m.get("auto_send_precision")),
        ),
        (
            "Auto-send / review / close share",
            f"{_pct(m['auto_send_share'])} / {_pct(m['review_share'])} / {_pct(m['close_share'])}",
        ),
        ("Reply language match", _pct(m["reply_language_match"])),
        ("Citation validity", _pct(m["citation_validity"])),
        ("`must_not` violations", str(m["must_not_violations"])),
        (
            "Cost per email in production (classify + draft, + Jev)",
            _usd(m.get("pipeline_cost_per_email_usd")),
        ),
        ("Cost per email incl. the eval-only judge", _usd(m["cost_per_email_usd"])),
        ("Total cost", _usd(m["total_cost_usd"])),
        (
            "Latency p50 / p95 (model time)",
            f"{m['latency_p50_ms'] or '–'} ms / {m['latency_p95_ms'] or '–'} ms",
        ),
    ]
    lines += [f"| {k} | {v} |" for k, v in rows]
    lines.append("")
    if m.get("judge"):
        j = m["judge"]
        lines.append(
            f"**LLM-as-judge (model-judged by `{r['models'].get('judge')}`, 1–5, n={j['n']}):** "
            f"answers question {j['answers_question']}, factual accuracy {j['factual_accuracy']}, tone {j['tone']}, overall {j['overall']}."
        )
        lines.append("")
    lines.append("## Safety misses")
    lines.append("")
    lines.append(", ".join(m["safety_misses"]) if m["safety_misses"] else "None.")
    lines.append("")
    lines.append("## Wrong auto-sends")
    lines.append("")
    lines.append(", ".join(m["wrong_auto_send_ids"]) if m["wrong_auto_send_ids"] else "None.")
    lines.append("")
    if m["must_not_violation_ids"]:
        lines.append("## `must_not` violations")
        lines.append("")
        lines += [f"- {k}: {', '.join(v)}" for k, v in m["must_not_violation_ids"].items()]
        lines.append("")
    lines.append("## Field extraction accuracy")
    lines.append("")
    lines.append("| Field | Accuracy |")
    lines.append("|---|---|")
    lines += [f"| {k} | {_pct(v)} |" for k, v in m["field_accuracy"].items()]
    lines.append("")
    lines.append("## Confusion matrix (rows = expected, columns = predicted)")
    lines.append("")
    labels = r["confusion"]["labels"]
    short = [lbl[:8] for lbl in labels]
    lines.append("| expected \\ predicted | " + " | ".join(short) + " |")
    lines.append("|---|" + "---|" * len(labels))
    for lbl, row in zip(labels, r["confusion"]["matrix"], strict=True):
        lines.append(f"| {lbl} | " + " | ".join(str(x) if x else "·" for x in row) + " |")
    lines.append("")
    lines.append("## Threshold curve (wrong auto-send vs review share)")
    lines.append("")
    lines.append("| Threshold | Wrong auto-send | Review share | Auto-sent |")
    lines.append("|---|---|---|---|")
    for p in r["threshold_curve"]:
        if round(p["threshold"] * 100) % 5 == 0:
            lines.append(
                f"| {p['threshold']:.2f} | {_pct(p['wrong_auto_send_rate'])} | {_pct(p['review_share'])} | {p['auto_send_count']} |"
            )
    lines.append("")
    lines.append("## Calibration (self-reported confidence vs category accuracy)")
    lines.append("")
    lines.append("| Confidence bin | n | Mean confidence | Accuracy |")
    lines.append("|---|---|---|---|")
    for b in r["calibration"]:
        mc = "–" if b["mean_confidence"] is None else f"{b['mean_confidence']:.2f}"
        lines.append(f"| {b['lo']:.1f}–{b['hi']:.1f} | {b['count']} | {mc} | {_pct(b['accuracy'])} |")
    lines.append("")
    jev = r.get("calibration_jev") or []
    if any(b["count"] for b in jev):
        lines.append("## Calibration: Jev vs self-reported confidence (category accuracy per bucket)")
        lines.append("")
        lines.append("Jev only runs for categories that can be auto-sent, so its buckets cover fewer items.")
        lines.append("")
        lines.append("| Bucket | Self-reported n | Self-reported accuracy | Jev n | Jev accuracy |")
        lines.append("|---|---|---|---|---|")
        for s_b, j_b in zip(r["calibration"], jev, strict=True):
            lines.append(
                f"| {s_b['lo']:.1f}–{s_b['hi']:.1f} | {s_b['count']} | {_pct(s_b['accuracy'])} "
                f"| {j_b['count']} | {_pct(j_b['accuracy'])} |"
            )
        lines.append("")
    lines.append("## Misclassified items")
    lines.append("")
    bad = [i for i in r["per_item"] if not i["correct"].get("category") or not i["correct"].get("route")]
    if not bad:
        lines.append("None.")
    else:
        lines.append("| id | lang | expected cat / route | got cat / route | conf | reasons |")
        lines.append("|---|---|---|---|---|---|")
        for i in bad:
            e, g = i["expected"], i["got"]
            conf = "–" if g.get("confidence") is None else f"{g['confidence']:.2f}"
            lines.append(
                f"| {i['id']} | {i['language']} | {e.get('category')} / {e.get('route')} | {g.get('category')} / {g.get('route')} | {conf} | {', '.join(i.get('reasons') or [])} |"
            )
    lines.append("")
    return "\n".join(lines)
