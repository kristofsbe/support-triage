"""Merge API keys from a shared env file into the repo's .env without printing them."""

from __future__ import annotations

from pathlib import Path

KEYS = (
    "ANTHROPIC_API_KEY",
    "TYPESAFE_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    # live CRMs (shared conventions with the other demos: ECA `ai-demos`, Entra app `ai-demos-crm`)
    "SALESFORCE_INSTANCE_URL",
    "SALESFORCE_CLIENT_ID",
    "SALESFORCE_CLIENT_SECRET",
    "SALESFORCE_INTEGRATION_USERNAME",
    "DATAVERSE_URL",
    "DATAVERSE_ENV_NAME",
    "DATAVERSE_TENANT_ID",
    "DATAVERSE_CLIENT_ID",
    "DATAVERSE_CLIENT_SECRET",
)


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


def merge_env(src: str, dst: str) -> int:
    s, d = Path(src).expanduser(), Path(dst)
    shared = parse(s)
    if not shared:
        print(
            f"no keys found in {s} (create it with ANTHROPIC_API_KEY=...; optionally LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY)"
        )
        return 0
    lines = d.read_text(encoding="utf-8").splitlines() if d.exists() else []
    present = {ln.split("=", 1)[0].strip() for ln in lines if "=" in ln and not ln.lstrip().startswith("#")}
    changed = []
    for k in KEYS:
        if shared.get(k):
            if k in present:
                lines = [f"{k}={shared[k]}" if ln.split("=", 1)[0].strip() == k else ln for ln in lines]
            else:
                lines.append(f"{k}={shared[k]}")
            changed.append(k)
    d.write_text("\n".join(lines) + "\n", encoding="utf-8")
    d.chmod(0o600)
    print("merged into .env: " + (", ".join(changed) or "nothing"))
    return 0
