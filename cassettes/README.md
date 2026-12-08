# Cassettes

Recorded model outputs, keyed by `(model, prompt name + version, hash of the call's stable inputs)`, so the
demo and the evals run offline and deterministically without an API key (`LLM_MODE=replay`).

- Layout: `<prompt>/<key>.json` (`classify`, `draft_reply`, `verify_classification` for Jev, `judge` for the
  eval-only LLM judge).
- Written in `LLM_MODE=record` (`just record`, `just eval-all`); a record pass only pays for missing cassettes.
- In replay mode a missing cassette is an error: replay means exactly what was recorded. A new email needs a
  record pass (with keys) first.
- Changing a prompt's `version` changes its keys, so the old recordings are simply no longer used.
