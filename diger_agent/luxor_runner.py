"""Optional Luxor Agent Cloud integration: give the agent a computer.

When LUXOR_API_KEY is set (and the `luxor-ai` SDK is installed), the
tabulation step runs inside a disposable Luxor sandbox VM: the agent writes
a small Python script, executes it on its own computer, and reads back the
markdown table + CSV. Fetching stays outside the sandbox because free-credit
sandboxes have a restricted network (package registries / model providers
only) until credits are purchased — see luxor.ai/docs/account/free-credits.

Without a key, everything runs locally; the agent still works end to end.
"""

from __future__ import annotations

import json
import os

_TABULATE_SCRIPT = r"""
import csv, io, json, sys
payload = json.loads(sys.stdin.read())
fields, rows = payload["fields"], payload["rows"]
cols = fields + ["source_url"]
lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
for row in rows:
    cells = ["" if row.get(c) is None else str(row.get(c)).replace("|", "\\|").replace("\n", " ") for c in cols]
    lines.append("| " + " | ".join(cells) + " |")
buf = io.StringIO()
w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
w.writeheader()
for row in rows:
    w.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
print(json.dumps({"table_markdown": "\n".join(lines), "csv": buf.getvalue()}, ensure_ascii=False))
"""


def luxor_configured() -> bool:
    return bool(os.environ.get("LUXOR_API_KEY"))


def tabulate_in_sandbox(fields: list[str], rows: list[dict]) -> tuple[str, str]:
    """Run tabulation in a Luxor sandbox VM. Raises on failure (caller may fall back)."""
    try:
        from luxor_ai import Sandbox
    except ImportError as e:
        raise RuntimeError(
            "LUXOR_API_KEY is set but the luxor-ai SDK is not installed "
            "(pip install luxor-ai)."
        ) from e

    payload = json.dumps({"fields": fields, "rows": rows}, ensure_ascii=False)
    with Sandbox.create(name="diger-agent-tabulate") as sb:
        sb.write_file("/tmp/tabulate.py", _TABULATE_SCRIPT)
        sb.write_file("/tmp/payload.json", payload)
        result = sb.exec(
            "bash", "-lc", "python3 /tmp/tabulate.py < /tmp/payload.json", timeout=120
        )
        if result.exit_code != 0:
            raise RuntimeError(f"Luxor sandbox tabulation failed: {result.stdout_text[:500]}")
        out = json.loads(result.stdout_text.strip().splitlines()[-1])
    return out["table_markdown"], out["csv"]
