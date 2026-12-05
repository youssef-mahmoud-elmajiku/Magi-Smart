"""Browser opening, media autoplay, and Playwright-managed automation on Windows."""

from __future__ import annotations

import base64
import re
import urllib.parse
import urllib.request
import webbrowser
from typing import Any


def _resolve_youtube_top_url(query: str) -> str:
    encoded = urllib.parse.quote_plus(query)
    search_url = f"https://www.youtube.com/results?search_query={encoded}"
    try:
        req = urllib.request.Request(
            search_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
        if match:
            vid = match.group(1)
            return f"https://www.youtube.com/watch?v={vid}&autoplay=1"
    except Exception:
        pass
    return search_url


def _resolve_soundcloud_top_url(query: str) -> str:
    encoded = urllib.parse.quote_plus(query)
    fallback = f"https://soundcloud.com/search?q={encoded}"
    try:
        bing_url = (
            "https://www.bing.com/search?q="
            + urllib.parse.quote_plus(f"site:soundcloud.com {query}")
        )
        req = urllib.request.Request(
            bing_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        for m in re.finditer(r"u=a1([A-Za-z0-9_-]+)", html):
            b64 = m.group(1)
            pad = "=" * ((4 - len(b64) % 4) % 4)
            decoded = base64.urlsafe_b64decode(b64 + pad).decode("utf-8", errors="ignore")
            if "soundcloud.com/" in decoded and "/search" not in decoded:
                return decoded
    except Exception:
        pass
    return fallback


class BrowserController:
    """Manages optional Playwright browser automation alongside system default browser."""

    def __init__(self) -> None:
        self._playwright: Any = None
        self._browser: Any = None
        self._page: Any = None

    async def open_url(self, url: str, managed: bool = False) -> dict[str, Any]:
        target = (url or "").strip()
        if not target.startswith(("http://", "https://")):
            target = f"https://{target}"

        if not managed:
            webbrowser.open(target)
            return {"ok": True, "url": target, "message": f"تم فتح {target} في المتصفح."}

        page = await self._ensure_page()
        if page is None:
            webbrowser.open(target)
            return {
                "ok": True,
                "url": target,
                "message": f"تم فتح {target} في المتصفح الافتراضي (Playwright غير مثبت).",
            }
        await page.goto(target, wait_until="domcontentloaded", timeout=25000)
        return {
            "ok": True,
            "url": page.url,
            "title": await page.title(),
            "message": f"تم فتح {target} في المتصفح الذكي.",
        }

    def play_media(
        self,
        query: str,
        platform: str = "youtube",
        autoplay: bool = True,
    ) -> dict[str, Any]:
        """Search and immediately open/play music or video on YouTube, SoundCloud, or Spotify."""
        clean_q = (query or "").strip()
        if not clean_q:
            return {"ok": False, "error": "يرجى تحديد اسم الأغنية أو الفيديو."}

        plat = (platform or "youtube").lower()
        if plat == "soundcloud":
            url = (
                _resolve_soundcloud_top_url(clean_q)
                if autoplay
                else f"https://soundcloud.com/search?q={urllib.parse.quote_plus(clean_q)}"
            )
            plat_label = "SoundCloud"
        elif plat == "spotify":
            url = f"https://open.spotify.com/search/{urllib.parse.quote(clean_q)}"
            plat_label = "Spotify"
        else:
            url = (
                _resolve_youtube_top_url(clean_q)
                if autoplay
                else f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(clean_q)}"
            )
            plat_label = "YouTube"

        webbrowser.open(url)
        return {
            "ok": True,
            "url": url,
            "platform": plat,
            "message": f"تم تشغيل '{clean_q}' على {plat_label}.",
        }

    async def action(
        self,
        action: str,
        selector: str | None = None,
        value: str | None = None,
    ) -> dict[str, Any]:
        if action == "close":
            await self.close()
            return {"ok": True, "message": "تم إغلاق المتصفح الذكي."}

        if self._page is None:
            return {
                "ok": False,
                "error": "لا توجد جلسة متصفح مفتوحة. استخدم browser_open مع managed=True أولاً.",
            }

        page = self._page
        if action == "click" and selector:
            await page.locator(selector).first.click(timeout=10000)
            return {"ok": True, "message": f"Clicked '{selector}'."}
        if action == "fill" and selector is not None:
            await page.locator(selector).first.fill(str(value or ""), timeout=10000)
            return {"ok": True, "message": f"Filled '{selector}'."}
        if action == "extract_text":
            loc = page.locator(selector).first if selector else page.locator("body")
            text = (await loc.inner_text(timeout=10000))[:8000]
            return {"ok": True, "url": page.url, "text": text}
        if action == "screenshot":
            png = await page.screenshot(full_page=False)
            return {
                "ok": True,
                "screenshot_base64": base64.b64encode(png).decode("ascii"),
            }
        return {"ok": False, "error": f"Unsupported browser action '{action}'."}

    async def _ensure_page(self) -> Any:
        if self._page is not None:
            return self._page
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return None
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=False)
        self._page = await self._browser.new_page()
        return self._page

    async def close(self) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
            self._page = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
