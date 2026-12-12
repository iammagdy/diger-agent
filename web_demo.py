"""Live-link web demo (stdlib only): a tiny page where anyone can hire
Diger Agent with an Arabic data request and get a sourced table + CSV.

Run:  python web_demo.py            # http://localhost:7860
Deploy free: Hugging Face Spaces (Docker/blank), Render free web service,
or any host that runs `python web_demo.py` with $PORT set. See DEPLOYMENT.md.
"""

from __future__ import annotations

import html
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from diger_agent.core import format_result, run_job
from diger_agent.llm import LLMError

PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Diger Agent — وكيل جمع البيانات البحثية بالعربي</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;line-height:1.7}}
textarea{{width:100%;height:5rem;font-size:1.05rem;padding:.6rem}}
button{{font-size:1.05rem;padding:.6rem 1.4rem;cursor:pointer}}
pre{{white-space:pre-wrap;background:#f6f6f6;padding:1rem;border-radius:8px;direction:rtl;text-align:right}}
small{{color:#555}}
</style></head><body>
<h1>Diger Agent</h1>
<p>وكيل ذكاء اصطناعي تستأجره لجمع بيانات بحثية بالعربي من مصادر عامة،
ويُسلّمها في جدول موثّق بالمصادر. جرّب طلباً مثل:
«اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس»</p>
<form method="post">
<textarea name="request" placeholder="اكتب طلب البيانات بالعربي...">{request}</textarea>
<br><button type="submit">اجمع البيانات</button>
</form>
{result}
<small>Built for Merry Shipmas — Fetch.ai ASI:One agent, Nebius open models, Luxor Agent Cloud.</small>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: str):
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(PAGE.format(request="", result=""))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        form = parse_qs(self.rfile.read(length).decode("utf-8"))
        request = (form.get("request") or [""])[0].strip()
        if not request:
            self._send(PAGE.format(request="", result="<p>اكتب طلباً أولاً.</p>"))
            return
        try:
            output = format_result(run_job(request))
        except LLMError as e:
            output = f"إعدادات النموذج غير مكتملة: {e}"
        except Exception as e:
            output = f"حصلت مشكلة أثناء الجمع: {e}"
        self._send(
            PAGE.format(
                request=html.escape(request),
                result=f"<h2>النتيجة</h2><pre>{html.escape(output)}</pre>",
            )
        )

    def log_message(self, *args):  # keep logs quiet
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    print(f"Diger Agent demo on http://0.0.0.0:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
