"""Core job pipeline: Arabic request -> plan -> search -> fetch -> extract -> table.

The job a user hires Diger Agent to do:
  "اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس"
  -> structured rows, every row citing its public source URL,
     delivered as a markdown table + CSV, with an honest coverage note.
"""

from __future__ import annotations

import csv
import io
import json
import re

from . import sources
from .llm import LLMClient, LLMError

PLAN_SYSTEM = """You are the PLAN step of Diger Agent, an Arabic research-data collection agent.
Given a user's data request (usually in Arabic), reply with ONLY a JSON object:
{"queries": ["...", "..."], "fields": ["field1", "field2"], "max_rows": 15}
- queries: 2-4 Wikipedia search queries (Arabic first; add English if useful).
- fields: 3-6 short English snake_case column names for the requested data.
  Always include "name" as the first field when collecting entities.
- max_rows: how many rows the user wants (default 15, max 30).
No prose, JSON only."""

EXTRACT_SYSTEM = """You are the EXTRACT step of Diger Agent, an Arabic research-data collection agent.
You receive source documents (public web pages) and a list of fields.
Reply with ONLY a JSON object: {"rows": [ {field: value, ..., "source_url": "..."} ]}
Rules:
- Extract ONLY facts explicitly present in the source text. Never invent or guess.
- Every row MUST include "source_url" copied exactly from the document it came from.
- Use null for a field the source does not state.
- Keep values in the language of the source (Arabic names stay Arabic).
- One row per distinct entity; do not duplicate entities across documents.
No prose, JSON only."""


def plan_request(llm: LLMClient, request: str) -> dict:
    plan = llm.chat_json(PLAN_SYSTEM, f"User request:\n{request}")
    queries = [q for q in plan.get("queries", []) if isinstance(q, str) and q.strip()]
    fields = [f for f in plan.get("fields", []) if isinstance(f, str) and f.strip()]
    if not queries:
        queries = [request]
    if not fields:
        fields = ["name"]
    try:
        max_rows = int(plan.get("max_rows", 15))
    except (TypeError, ValueError):
        max_rows = 15
    return {"queries": queries[:4], "fields": fields[:6], "max_rows": max(1, min(max_rows, 30))}


def collect_documents(plan: dict, max_docs: int = 6) -> list[dict]:
    """Search Wikipedia (ar then en) and fetch article text for top hits."""
    seen_urls: set[str] = set()
    docs: list[dict] = []
    for query in plan["queries"]:
        for lang in ("ar", "en"):
            try:
                hits = sources.wikipedia_search(query, lang=lang, limit=4)
            except Exception:
                continue
            for hit in hits:
                if hit["url"] in seen_urls or len(docs) >= max_docs:
                    continue
                seen_urls.add(hit["url"])
                try:
                    text = sources.wikipedia_text(hit["title"], lang=lang)
                except Exception:
                    text = ""
                if len(text) < 200:  # too thin to extract from; try full page
                    try:
                        text = sources.fetch_url_text(hit["url"])
                    except Exception:
                        text = text or hit["snippet"]
                if text:
                    docs.append({"title": hit["title"], "url": hit["url"], "text": text})
            if len(docs) >= max_docs:
                break
        if len(docs) >= max_docs:
            break
    return docs


def extract_rows(llm: LLMClient, request: str, plan: dict, docs: list[dict]) -> list[dict]:
    if not docs:
        return []
    doc_blob = "\n\n".join(
        f"=== DOCUMENT {i+1}: {d['title']}\nURL: {d['url']}\n{d['text'][:9000]}"
        for i, d in enumerate(docs)
    )
    user = (
        f"User request:\n{request}\n\n"
        f"Fields: {json.dumps(plan['fields'])}\n"
        f"Maximum rows: {plan['max_rows']}\n\n"
        f"Source documents:\n{doc_blob}"
    )
    result = llm.chat_json(EXTRACT_SYSTEM, user, max_tokens=4096)
    rows = result.get("rows", []) if isinstance(result, dict) else []
    clean: list[dict] = []
    seen_names: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get(plan["fields"][0]) or "").strip()
        key = re.sub(r"\s+", " ", name.lower())
        if not name or key in seen_names:
            continue
        seen_names.add(key)
        clean.append({f: row.get(f) for f in plan["fields"]} | {"source_url": row.get("source_url")})
        if len(clean) >= plan["max_rows"]:
            break
    return clean


def rows_to_markdown(fields: list[str], rows: list[dict]) -> str:
    cols = fields + ["source_url"]
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    lines = [header, sep]
    for row in rows:
        cells = []
        for col in cols:
            value = row.get(col)
            cells.append("" if value is None else str(value).replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def rows_to_csv(fields: list[str], rows: list[dict]) -> str:
    cols = fields + ["source_url"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
    return buf.getvalue()


def run_job(request: str, llm: LLMClient | None = None, use_luxor: bool | None = None) -> dict:
    """Run one collection job end to end. Returns a result dict (see format_result)."""
    llm = llm or LLMClient()
    if not llm.configured:
        raise LLMError(
            "Diger Agent needs an LLM key: set NEBIUS_API_KEY (Nebius Token Factory, "
            "open models) or LLM_API_KEY/LLM_BASE_URL/LLM_MODEL."
        )
    plan = plan_request(llm, request)
    docs = collect_documents(plan)
    rows = extract_rows(llm, request, plan, docs)

    luxor_used = False
    if use_luxor is None:
        try:
            from .luxor_runner import luxor_configured

            use_luxor = luxor_configured()
        except Exception:
            use_luxor = False
    if use_luxor and rows:
        # Give the agent a computer: build the deliverable table/CSV inside a
        # disposable Luxor sandbox VM instead of on this host. Any sandbox
        # failure falls back to local tabulation — the job must still deliver.
        from .luxor_runner import tabulate_in_sandbox

        try:
            table_md, csv_text = tabulate_in_sandbox(plan["fields"], rows)
            luxor_used = True
        except Exception:
            table_md = rows_to_markdown(plan["fields"], rows)
            csv_text = rows_to_csv(plan["fields"], rows)
    else:
        table_md = rows_to_markdown(plan["fields"], rows)
        csv_text = rows_to_csv(plan["fields"], rows)

    return {
        "request": request,
        "plan": plan,
        "sources_checked": [{"title": d["title"], "url": d["url"]} for d in docs],
        "rows": rows,
        "table_markdown": table_md,
        "csv": csv_text,
        "llm": llm.describe(),
        "luxor_sandbox_used": luxor_used,
    }


def format_result(result: dict) -> str:
    """Human/chat-readable deliverable (Arabic-first, sources always shown)."""
    rows = result["rows"]
    lines = []
    if rows:
        lines.append(f"تم جمع {len(rows)} صف من مصادر عامة. كل صف موثّق بمصدره:")
        lines.append("")
        lines.append(result["table_markdown"])
        lines.append("")
        lines.append("CSV (انسخه في ملف .csv أو افتحه في Excel):")
        lines.append("```csv")
        lines.append(result["csv"].strip())
        lines.append("```")
    else:
        lines.append("لم أجد بيانات كافية في المصادر العامة لهذا الطلب. جرّب صياغة أدق أو نطاقاً أضيق.")
    lines.append("")
    lines.append(f"المصادر التي تم فحصها ({len(result['sources_checked'])}):")
    for src in result["sources_checked"]:
        lines.append(f"- {src['title']}: {src['url']}")
    lines.append("")
    lines.append(
        f"ملحوظة تغطية: النتائج مقيدة بما هو منشور في المصادر أعلاه وقت الجمع؛ "
        f"الخلايا الفارغة تعني أن المصدر لم يذكر القيمة. (LLM: {result['llm']}"
        + ("; tabulation ran in a Luxor sandbox VM" if result["luxor_sandbox_used"] else "")
        + ")"
    )
    return "\n".join(lines)
