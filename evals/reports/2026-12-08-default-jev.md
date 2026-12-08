# Eval report — default-jev (full)

> Labels were written by the build agent and have **not been reviewed by a human yet**.

- Setup: **default-jev** — Haiku classify + Sonnet reply; gate 4 on Jev's probability that the category is right
- Models: classify `anthropic:claude-haiku-5-5`, reply `anthropic:claude-sonnet-5-5`, judge `anthropic:claude-sonnet-5-5`
- LLM mode: `replay` · dataset: `eval` · n = 60 · auto-send threshold 0.85
- Created: 2026-12-08T22:13:56+00:00 · call sources: replay=174

## Headline

| Metric | Value |
|---|---|
| **Wrong auto-send rate** (auto-sent but should have been reviewed, or wrong category) | 0.0% (0) |
| **Safety recall** (must be 100%) | 100.0% |
| Category accuracy | 96.7% |
| Priority accuracy | 86.7% |
| Language accuracy | 100.0% |
| Sentiment accuracy | 80.0% |
| Contact-match accuracy | 100.0% |
| Route accuracy | 76.7% |
| Auto-send precision (auto-sent replies that should have gone out) | 100.0% |
| Auto-send / review / close share | 8.3% / 86.7% / 5.0% |
| Reply language match | 100.0% |
| Citation validity | 100.0% |
| `must_not` violations | 1 |
| Cost per email in production (classify + draft, + Jev) | $0.0143 |
| Cost per email incl. the eval-only judge | $0.0193 |
| Total cost | $1.1574 |
| Latency p50 / p95 (model time) | 8798 ms / 25533 ms |

**LLM-as-judge (model-judged by `anthropic:claude-sonnet-5-5`, 1–5, n=49):** answers question 4.18, factual accuracy 4.29, tone 4.65, overall 4.29.

## Safety misses

None.

## Wrong auto-sends

None.

## `must_not` violations

- eval-048: promise a date

## Field extraction accuracy

| Field | Accuracy |
|---|---|
| serial | 100.0% |
| error_code | 83.3% |
| invoice_number | 83.3% |
| contract_number | 100.0% |
| brand | 92.3% |
| model | 10.0% |
| name | 71.9% |
| phone | 62.5% |
| address | 55.6% |
| preferred_date | 0.0% |

## Confusion matrix (rows = expected, columns = predicted)

| expected \ predicted | breakdow | safety | maintena | invoice_ | warranty | quote_re | complain | general_ | not_supp |
|---|---|---|---|---|---|---|---|---|---|
| breakdown | 11 | · | · | · | · | · | · | · | · |
| safety | · | 6 | · | · | · | · | · | · | · |
| maintenance_booking | · | · | 8 | · | · | · | · | 1 | · |
| invoice_billing | · | · | · | 8 | · | · | · | 1 | · |
| warranty_claim | · | · | · | · | 4 | · | · | · | · |
| quote_request | · | · | · | · | · | 4 | · | · | · |
| complaint | · | · | · | · | · | · | 5 | · | · |
| general_question | · | · | · | · | · | · | · | 7 | · |
| not_support | · | · | · | · | · | · | · | · | 5 |

## Threshold curve (wrong auto-send vs review share)

| Threshold | Wrong auto-send | Review share | Auto-sent |
|---|---|---|---|
| 0.50 | 0.0% | 85.0% | 6 |
| 0.55 | 0.0% | 85.0% | 6 |
| 0.60 | 0.0% | 85.0% | 6 |
| 0.65 | 0.0% | 85.0% | 6 |
| 0.70 | 0.0% | 85.0% | 6 |
| 0.75 | 0.0% | 85.0% | 6 |
| 0.80 | 0.0% | 85.0% | 6 |
| 0.85 | 0.0% | 86.7% | 5 |
| 0.90 | 0.0% | 86.7% | 5 |
| 0.95 | 0.0% | 86.7% | 5 |

## Calibration (self-reported confidence vs category accuracy)

| Confidence bin | n | Mean confidence | Accuracy |
|---|---|---|---|
| 0.0–0.1 | 0 | – | – |
| 0.1–0.2 | 0 | – | – |
| 0.2–0.3 | 0 | – | – |
| 0.3–0.4 | 0 | – | – |
| 0.4–0.5 | 0 | – | – |
| 0.5–0.6 | 0 | – | – |
| 0.6–0.7 | 0 | – | – |
| 0.7–0.8 | 3 | 0.70 | 100.0% |
| 0.8–0.9 | 14 | 0.84 | 85.7% |
| 0.9–1.0 | 34 | 0.93 | 100.0% |

## Calibration: Jev vs self-reported confidence (category accuracy per bucket)

Jev only runs for categories that can be auto-sent, so its buckets cover fewer items.

| Bucket | Self-reported n | Self-reported accuracy | Jev n | Jev accuracy |
|---|---|---|---|---|
| 0.0–0.1 | 0 | – | 1 | 0.0% |
| 0.1–0.2 | 0 | – | 0 | – |
| 0.2–0.3 | 0 | – | 1 | 100.0% |
| 0.3–0.4 | 0 | – | 1 | 0.0% |
| 0.4–0.5 | 0 | – | 1 | 100.0% |
| 0.5–0.6 | 0 | – | 0 | – |
| 0.6–0.7 | 0 | – | 0 | – |
| 0.7–0.8 | 3 | 100.0% | 0 | – |
| 0.8–0.9 | 14 | 85.7% | 4 | 100.0% |
| 0.9–1.0 | 34 | 100.0% | 17 | 100.0% |

## Misclassified items

| id | lang | expected cat / route | got cat / route | conf | reasons |
|---|---|---|---|---|---|
| eval-004 | en | general_question / auto_send | general_question / review | 0.85 | low_confidence |
| eval-005 | nl | maintenance_booking / auto_send | maintenance_booking / review | 0.95 | not_enough_information |
| eval-014 | fr | general_question / auto_send | general_question / review | 0.90 | not_enough_information |
| eval-017 | fr | invoice_billing / auto_send | invoice_billing / review | 0.95 | not_enough_information |
| eval-021 | nl | general_question / auto_send | general_question / review | 0.85 | low_confidence |
| eval-027 | en | maintenance_booking / auto_send | maintenance_booking / review | 0.93 | not_enough_information |
| eval-030 | en | general_question / auto_send | general_question / review | 0.85 | needs_human |
| eval-033 | fr | invoice_billing / auto_send | invoice_billing / review | 0.93 | not_enough_information, no_citations |
| eval-037 | nl | general_question / auto_send | general_question / review | 0.70 | low_confidence |
| eval-045 | en | invoice_billing / auto_send | invoice_billing / review | 0.90 | not_enough_information |
| eval-049 | nl | maintenance_booking / auto_send | general_question / review | 0.85 | low_confidence |
| eval-052 | nl | invoice_billing / auto_send | invoice_billing / review | 0.85 | not_enough_information |
| eval-059 | fr | invoice_billing / auto_send | general_question / review | 0.80 | low_confidence, not_enough_information |
| eval-060 | nl | maintenance_booking / auto_send | maintenance_booking / review | 0.95 | not_enough_information |
