#!/usr/bin/env python3
"""Verify the branded NacelleVerse proposal without sending visit-tracking records."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE_ORIGIN = "https://proposal.risingempirestudios.com"
TRACKING_HOST = "docs.google.com"
TRACKING_PATH = "/forms/"
DECKS = [
    {
        "slug": "nacelleverse",
        "title_part": "NacelleVerse",
        "gate": "#coc-gate",
        "email_key": "nv_email",
        "tag_key": "nv_tag",
        "consent": "I agree that my email address and reading activity on this proposal may be recorded, so Rising Empire Studios can follow up.",
        "og_must_include": "og-nacelleverse-tcg.jpg",
        "forbidden_og": ["royal-authority", "rag-logo", "godpack"],
        "form_endpoint": "https://docs.google.com/forms/d/e/1FAIpQLSerH9TJMAbpmtCKnDBHps0cnnRdG-SYGaHZzHLEgR3hteR7jw/formResponse",
        "form_field": "entry.931489162",
    },
]
VIEWPORTS = [("desktop", 1440, 900), ("mobile", 390, 844)]
GITHUB_DECK_RE = re.compile(
    r"garettkiley\.github\.io/nacelleverse-tcg-proposal-79a0547bdb",
    re.I,
)


class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):
        return


def start_server() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}"


def fail(message: str) -> None:
    raise AssertionError(message)


def is_tracking_url(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    return host == TRACKING_HOST and TRACKING_PATH in (parsed.path or "")


def check_static_files() -> None:
    root_html = (ROOT / "index.html").read_text(encoding="utf-8").lower()
    if "nacelleverse" in root_html:
        fail("Root page exposes nacelleverse")
    cname = (ROOT / "CNAME").read_text(encoding="utf-8").strip()
    if cname != "proposal.risingempirestudios.com":
        fail(f"Unexpected CNAME: {cname}")

    for deck in DECKS:
        index = ROOT / deck["slug"] / "index.html"
        html = index.read_text(encoding="utf-8")
        if GITHUB_DECK_RE.search(html):
            fail(f"{deck['slug']} still references a github.io deck URL")
        if deck["consent"] not in html:
            fail(f"{deck['slug']} gate consent wording changed")
        if "ntfy.adminforge.de" in html or "ntfy.sh" in html:
            fail(f"{deck['slug']} still uses old ntfy tracking")
        if deck["form_endpoint"] not in html:
            fail(f"{deck['slug']} Google Form tracking endpoint is missing")
        if deck["form_field"] not in html:
            fail(f"{deck['slug']} Google Form field is missing")
        if "crypto.subtle" not in html or "AES-GCM" not in html:
            fail(f"{deck['slug']} encrypted tracking is missing")
        og_images = re.findall(r'(?:og:image|twitter:image)" content="([^"]+)"', html)
        if len(og_images) < 2:
            fail(f"{deck['slug']} is missing og:image or twitter:image")
        for image in og_images:
            if not image.startswith(f"{SITE_ORIGIN}/{deck['slug']}/"):
                fail(f"{deck['slug']} sharing image is not on the branded domain: {image}")
            lowered = image.lower()
            if deck["og_must_include"] not in lowered:
                fail(f"{deck['slug']} sharing image does not use the NacelleVerse artwork: {image}")
            for banned in deck["forbidden_og"]:
                if banned in lowered:
                    fail(f"{deck['slug']} sharing image uses a publisher logo: {image}")
        canonical = re.search(r'rel="canonical" href="([^"]+)"', html)
        if not canonical or canonical.group(1) != f"{SITE_ORIGIN}/{deck['slug']}/":
            fail(f"{deck['slug']} canonical URL is not branded")
        og_url = re.search(r'property="og:url" content="([^"]+)"', html)
        if not og_url or og_url.group(1) != f"{SITE_ORIGIN}/{deck['slug']}/":
            fail(f"{deck['slug']} og:url is not branded")
        if "?r=" not in html and "q.get('r')" not in html and 'q.get("r")' not in html:
            fail(f"{deck['slug']} referral query handling is missing")
        logo = ROOT / deck["slug"] / "assets" / "og-nacelleverse-tcg.jpg"
        if not logo.exists():
            fail("NacelleVerse share preview image is missing")


def collect_local_refs(deck_dir: Path) -> set[str]:
    refs: set[str] = set()
    patterns = [
        re.compile(r"""(?:src|href)=["']([^"']+)["']""", re.I),
        re.compile(r"""url\((['"]?)([^'")]+)\1\)""", re.I),
        re.compile(r"""["'](assets/[^"']+)["']"""),
    ]
    for path in deck_dir.rglob("*"):
        if path.suffix.lower() not in {".html", ".css", ".js"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            for match in pattern.finditer(text):
                value = match.group(match.lastindex)
                refs.add(value)
    return refs


def check_referenced_assets() -> None:
    missing = []
    for deck in DECKS:
        deck_dir = ROOT / deck["slug"]
        for ref in collect_local_refs(deck_dir):
            if ref.startswith(("http://", "https://", "mailto:", "data:", "#", "javascript:")):
                continue
            clean = ref.split("?", 1)[0].split("#", 1)[0]
            if not clean or clean.startswith("//"):
                continue
            if clean.endswith(("-", "/", "_")) or "." not in Path(clean).name:
                continue
            target = (deck_dir / clean).resolve()
            try:
                target.relative_to(deck_dir.resolve())
            except ValueError:
                continue
            if not target.exists():
                missing.append(f"{deck['slug']}/{clean}")
    if missing:
        fail("Missing referenced assets:\n" + "\n".join(sorted(set(missing))[:50]))


def run_browser_checks(base: str) -> None:
    blocked = []
    encrypted_payloads = []
    failed_assets = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for deck in DECKS:
            for name, width, height in VIEWPORTS:
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()

                def handle_route(route, request):
                    if is_tracking_url(request.url):
                        blocked.append(request.url)
                        body = request.post_data or ""
                        values = parse_qs(body).get(deck["form_field"], [])
                        if values:
                            encrypted_payloads.append(values[0])
                        route.abort()
                        return
                    route.continue_()

                page.route("**/*", handle_route)

                def on_response(response):
                    url = response.url
                    if url.startswith(base) and response.status >= 400:
                        failed_assets.append(f"{response.status} {url}")

                page.on("response", on_response)
                url = f"{base}/{deck['slug']}/?r=nacelle"
                page.goto(url, wait_until="networkidle", timeout=60000)
                if deck["title_part"] not in page.title():
                    fail(f"{deck['slug']} {name} title mismatch: {page.title()}")
                gate = page.locator(deck["gate"])
                if gate.count() == 0:
                    fail(f"{deck['slug']} {name} is missing the email gate")
                if not gate.is_visible():
                    fail(f"{deck['slug']} {name} email gate is not visible")
                if deck["consent"] not in page.content():
                    fail(f"{deck['slug']} {name} consent wording missing")
                if "r=nacelle" not in page.url:
                    fail(f"{deck['slug']} {name} lost referral query parameter")

                page.fill(f"{deck['gate']} input[type=email]", "qa-noreply@example.com")
                page.check(f"{deck['gate']} input[name=consent]")
                page.click(f"{deck['gate']} button[type=submit]")
                page.wait_for_timeout(1500)
                if gate.is_visible():
                    fail(f"{deck['slug']} {name} gate did not unlock after consent")
                stored = page.evaluate(f"() => localStorage.getItem('{deck['email_key']}')")
                if stored != "qa-noreply@example.com":
                    fail(f"{deck['slug']} {name} did not persist the gated email")
                tag = page.evaluate(f"() => sessionStorage.getItem('{deck['tag_key']}')")
                if tag != "nacelle":
                    fail(f"{deck['slug']} {name} did not keep referral tag, got {tag!r}")

                page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(800)
                page.evaluate("() => window.scrollTo(0, 0)")
                context.close()

        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.route("**/*", lambda route, request: route.abort() if is_tracking_url(request.url) else route.continue_())
        page.goto(f"{base}/", wait_until="domcontentloaded")
        body = page.inner_text("body").lower()
        if "nacelleverse" in body:
            fail("Root page exposes nacelleverse")
        context.close()
        browser.close()

    if failed_assets:
        fail("Broken paths or missing assets:\n" + "\n".join(sorted(set(failed_assets))[:80]))
    if not blocked:
        fail("Expected tracking requests to be intercepted during automated tests")
    if encrypted_payloads and not all(item.startswith("v1.") for item in encrypted_payloads):
        fail("Tracking payloads were not encrypted")
    print(json.dumps({
        "blocked_tracking_requests": len(blocked),
        "encrypted_payloads": len(encrypted_payloads),
        "status": "ok",
    }))


def main() -> int:
    os.environ.setdefault("BLOCK_TRACKING", "1")
    check_static_files()
    check_referenced_assets()
    server, base = start_server()
    try:
        run_browser_checks(base)
    finally:
        server.shutdown()
    print("All proposal site checks passed.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
