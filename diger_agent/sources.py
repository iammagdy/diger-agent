"""Public-data sources (stdlib only, free, keyless).

v1 sources:
- Arabic + English Wikipedia search API and article text (official API).
- Generic public URL fetch (when the user supplies a link).

Every fetched document carries its source URL so extracted rows can cite it.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "DigerAgent/0.1 (Merry Shipmas hackathon; Arabic research-data agent)"


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def wikipedia_search(query: str, lang: str = "ar", limit: int = 5) -> list[dict]:
    """Search Wikipedia; returns [{title, url, snippet}]."""
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": str(limit),
        }
    )
    data = json.loads(_get(f"https://{lang}.wikipedia.org/w/api.php?{params}"))
    results = []
    for item in data.get("query", {}).get("search", []):
        title = item["title"]
        results.append(
            {
                "title": title,
                "url": f"https://{lang}.wikipedia.org/wiki/"
                + urllib.parse.quote(title.replace(" ", "_")),
                "snippet": re.sub(r"<[^>]+>", "", item.get("snippet", "")),
                "lang": lang,
            }
        )
    return results


def wikipedia_text(title: str, lang: str = "ar", max_chars: int = 12000) -> str:
    """Plain-text extract of a Wikipedia article (tables are flattened by the API)."""
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "extracts",
            "explaintext": "1",
            "titles": title,
            "format": "json",
        }
    )
    data = json.loads(_get(f"https://{lang}.wikipedia.org/w/api.php?{params}"))
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        text = page.get("extract", "") or ""
        return text[:max_chars]
    return ""


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
        if tag in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "br"):
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if not self._skip_depth:
            chunk = data.strip()
            if chunk:
                self.parts.append(chunk + " ")

    def text(self) -> str:
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return parser.text()


def fetch_url_text(url: str, max_chars: int = 12000) -> str:
    """Fetch a public web page and return readable text."""
    raw = _get(url)
    html = raw.decode("utf-8", "replace")
    return html_to_text(html)[:max_chars]
