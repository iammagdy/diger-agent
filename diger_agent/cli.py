"""CLI: python -m diger_agent.cli "اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس"

Writes diger_agent_result.csv next to the printed report (use --no-file to skip).
"""

from __future__ import annotations

import argparse
import sys

from .core import format_result, run_job
from .llm import LLMError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="diger-agent", description="Hire Diger Agent to collect Arabic research data.")
    parser.add_argument("request", help="Data request, in Arabic or English")
    parser.add_argument("--no-file", action="store_true", help="Do not write the CSV file")
    parser.add_argument("--out", default="diger_agent_result.csv", help="CSV output path")
    args = parser.parse_args(argv)

    try:
        result = run_job(args.request)
    except LLMError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    print(format_result(result))
    if not args.no_file and result["rows"]:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            f.write(result["csv"])
        print(f"\nSaved: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
