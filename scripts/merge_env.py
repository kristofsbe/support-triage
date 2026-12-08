"""Merge API keys from a shared env file into the repo's .env without printing them."""

from __future__ import annotations

import sys
from pathlib import Path

KEYS = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")


def parse(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    return out


def main(src: str, dst: str) -> int:
    s, d = Path(src).expanduser(), Path(dst)
    shared = parse(s)
    if not shared:
        print(f"no keys found in {s} (create it with ANTHROPIC_API_KEY=... and optionally OPENROUTER_API_KEY=...)")
        return 0
    lines = d.read_text(encoding="utf-8").splitlines() if d.exists() else []
    present = {ln.split("=", 1)[0].strip() for ln in lines if "=" in ln and not ln.lstrip().startswith("#")}
    changed = []
    for k in KEYS:
        if k in shared and shared[k]:
            if k in present:
                lines = [f"{k}={shared[k]}" if ln.split("=", 1)[0].strip() == k else ln for ln in lines]
            else:
                lines.append(f"{k}={shared[k]}")
            changed.append(k)
    d.write_text("\n".join(lines) + "\n", encoding="utf-8")
    d.chmod(0o600)
    print("merged into .env: " + (", ".join(changed) or "nothing"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
