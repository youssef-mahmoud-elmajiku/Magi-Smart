"""Web search and readable webpage extraction running inside Ubuntu WSL2."""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
}


def _decode_ddg_url(href: str) -> str:
    if "duckduckgo.com/l/?" in href or href.startswith("/l/?"):
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    return href


def _decode_bing_url(href: str) -> str:
    if "bing.com/ck/a" not in href:
        return href
    parsed = urlparse(href)
    qs = parse_qs(parsed.query)
    raw_u = (qs.get("u") or [""])[0]
    if raw_u.startswith("a1") and len(raw_u) > 2:
        b64 = raw_u[2:]
        pad = "=" * ((4 - len(b64) % 4) % 4)
        try:
            decoded = base64.urlsafe_b64decode(b64 + pad).decode("utf-8", errors="ignore")
            if decoded.startswith(("http://", "https://")):
                return decoded
        except Exception:
            pass
    return href


def _parse_ddg_html(html: str, max_results: int) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict[str, str]] = []
    for item in soup.select(".result"):
        title_el = item.select_one(".result__a")
        snippet_el = item.select_one(".result__snippet")
        if not title_el:
            continue
        href = _decode_ddg_url(str(title_el.get("href") or ""))
        results.append(
            {
                "title": title_el.get_text(" ", strip=True),
                "url": href,
                "snippet": snippet_el.get_text(" ", strip=True) if snippet_el else "",
            }
        )
        if len(results) >= max_results:
            break
    return results


def _parse_bing_html(html: str, max_results: int) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict[str, str]] = []
    for item in soup.select("li.b_algo"):
        title_el = item.select_one("h2 a")
        if not title_el:
            continue
        snippet_el = item.select_one(".b_caption p") or item.select_one("p")
        href = _decode_bing_url(str(title_el.get("href") or ""))
        title = title_el.get_text(" ", strip=True)
        if not title or not href:
            continue
        results.append(
            {
                "title": title,
                "url": href,
                "snippet": snippet_el.get_text(" ", strip=True) if snippet_el else "",
            }
        )
        if len(results) >= max_results:
            break
    return results


async def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search the web via DuckDuckGo HTML or Bing fallback and return clean snippets."""
    clean_query = (query or "").strip()
    if not clean_query:
        return {"ok": False, "error": "Empty search query."}

    errors: list[str] = []
    try:
        async with httpx.AsyncClient(
            timeout=12.0, follow_redirects=True, headers=_HEADERS
        ) as client:
            # 1. Try Bing first when real HTTP client supports .get (reliable for Arabic & English)
            if hasattr(client, "get"):
                try:
                    resp_bing = await client.get(
                        "https://www.bing.com/search",
                        params={"q": clean_query, "setlang": "ar"},
                    )
                    if resp_bing.status_code == 200:
                        bing_results = _parse_bing_html(resp_bing.text, max_results)
                        if bing_results:
                            return {
                                "ok": True,
                                "query": clean_query,
                                "engine": "bing",
                                "results": bing_results,
                            }
                except Exception as exc:
                    errors.append(f"bing: {exc}")

            # 2. Fallback to DuckDuckGo HTML endpoint
            if hasattr(client, "post"):
                try:
                    resp = await client.post(
                        "https://html.duckduckgo.com/html/",
                        data={"q": clean_query},
                    )
                    if resp.status_code == 200:
                        ddg_results = _parse_ddg_html(resp.text, max_results)
                        if ddg_results:
                            return {
                                "ok": True,
                                "query": clean_query,
                                "engine": "duckduckgo",
                                "results": ddg_results,
                            }
                except Exception as exc:
                    errors.append(f"ddg: {exc}")
    except Exception as exc:
        return {"ok": False, "error": f"Web search request failed: {exc}"}

    if errors:
        return {"ok": False, "error": "; ".join(errors)}
    return {"ok": True, "query": clean_query, "results": []}


async def fetch_webpage(url: str, max_chars: int = 8000) -> dict[str, Any]:
    """Fetch a webpage and strip boilerplate into clean readable text."""
    clean_url = (url or "").strip()
    if not clean_url.startswith(("http://", "https://")):
        clean_url = f"https://{clean_url}"

    try:
        async with httpx.AsyncClient(
            timeout=15.0, follow_redirects=True, headers=_HEADERS
        ) as client:
            resp = await client.get(clean_url)
            resp.raise_for_status()
    except Exception as exc:
        return {"ok": False, "error": f"Failed to fetch webpage: {exc}", "url": clean_url}

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        tag.decompose()

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    lines = [
        line.strip()
        for line in soup.get_text("\n").splitlines()
        if len(line.strip()) > 1
    ]
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[truncated]"

    return {
        "ok": True,
        "url": str(resp.url),
        "title": title,
        "content": text,
    }
