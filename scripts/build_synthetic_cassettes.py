"""Turn the hand-written fixtures (cassettes/synthetic/_fixtures/*.json) into replayable cassettes.

Runs the 20 demo emails through the real triage workflow in fake mode; every model call that has a
fixture is written to cassettes/synthetic/<prompt>/<key>.json with the same key the live system uses.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `evals`
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from app.core.settings import get_settings  # noqa: E402
from app.crm.jsonfile import JsonCrm  # noqa: E402
from app.kb.search import MemoryKbSearch  # noqa: E402
from app.llm.gateway import LlmGateway  # noqa: E402
from evals.run import load_dataset, run_item  # noqa: E402
from evals.setups import SETUPS  # noqa: E402


async def main() -> int:
    from app.core.logging import configure_logging

    configure_logging()
    s = get_settings()
    root = s.cassette_dir / "synthetic"
    for sub in root.iterdir() if root.exists() else []:
        if sub.is_dir() and not sub.name.startswith("_"):
            shutil.rmtree(sub)
    gw = LlmGateway(s, mode="fake", fake_record_set="synthetic")
    if not gw.fixtures.entries:
        print("no fixtures found in cassettes/synthetic/_fixtures")
        return 1
    kb, crm = MemoryKbSearch(use_vectors=False), JsonCrm()
    recs = load_dataset("demo", "full")
    calls = []
    for rec in recs:
        item = await run_item(rec, SETUPS["default"], gw, kb, crm, s, judge=False, judge_model=s.judge_model)
        if item.error:
            print(f"{rec['id']}: {item.error}")
        calls += item.calls
    # keep only cassettes backed by a hand-written fixture (drop heuristic fakes)
    fixture_sources = sum(1 for c in calls if c.source == "fixture")
    for c in calls:
        if c.source != "fixture":
            p = root / c.prompt_name / f"{c.cassette_key}.json"
            p.unlink(missing_ok=True)
    print(f"{len(recs)} demo emails, {fixture_sources} fixture-backed cassettes written to {root}")
    missing = [c.cassette_key for c in calls if c.source != "fixture"]
    if missing:
        print(f"warning: {len(missing)} calls had no fixture (heuristic fake used, not written)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
