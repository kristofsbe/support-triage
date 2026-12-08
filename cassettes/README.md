# Cassettes

Recorded model outputs, keyed by `(model, prompt name + version, hash of the call's stable inputs)`, so the
demo and the evals can run without an API key (`LLM_MODE=replay`).

- `recorded/` — real model outputs written in `LLM_MODE=record` (`just record`, `just eval-all`).
- `synthetic/` — **hand-written placeholders** for the 20 demo emails, used until real recordings exist.
  `synthetic/_fixtures/demo.json` is the source; `just synth-cassettes` rebuilds the cassette files from it.
  Reports and the UI flag anything replayed from here as synthetic.

Lookup order is `recorded` → `synthetic`. On a miss, replay mode falls back to the deterministic fake
(logged as `fake_fallback`) unless `--strict-replay` is set.
