#!/usr/bin/env python3
"""Copy the published NacelleVerse pitch deck into this GitHub Pages site.

Reads the live GitHub Pages source repository (not a working tree), copies every
published asset, then rewrites github.io deck URLs to
proposal.risingempirestudios.com. The original source repository is never
modified. Email-gate markup and encrypted Google Form tracking are preserved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE_ORIGIN = "https://proposal.risingempirestudios.com"
USER_AGENT = "rising-empire-proposals-sync/1.0"

DECKS = [
    {
        "slug": "nacelleverse",
        "repo": "garettkiley/nacelleverse-tcg-proposal-79a0547bdb",
        "published": "https://garettkiley.github.io/nacelleverse-tcg-proposal-79a0547bdb/",
        "ip_name": "NacelleVerse",
        "og_image": "assets/og-nacelleverse-tcg.jpg",
        "logo": "assets/official/nacelleverse-wordmark-web.png",
        "og_title": "NacelleVerse: Trading Card Game Proposal",
        "og_description": "A NacelleVerse Trading Card Game concept proposal by Rising Empire Studios for The Nacelle Company.",
    },
]

SKIP_NAMES = {
    ".git",
    ".github",
    ".gitignore",
    "README.md",
    "readme.md",
    "scripts",
    "_src",
    "qa_renders",
    "qa-renders",
    ".DS_Store",
}

TEXT_SUFFIXES = {".html", ".htm", ".css", ".js", ".json", ".svg", ".txt", ".xml", ".webmanifest"}

GITHUB_HOST_RE = re.compile(
    r"https?://(?:www\.)?garettkiley\.github\.io/nacelleverse-tcg-proposal-79a0547bdb",
    re.IGNORECASE,
)

TRACKING_MARKERS = (
    "https://docs.google.com/forms/d/e/1FAIpQLSerH9TJMAbpmtCKnDBHps0cnnRdG-SYGaHZzHLEgR3hteR7jw/formResponse",
    "entry.931489162",
    "nv_email",
    "coc-gate",
)


def run(cmd: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def fetch_json(url: str) -> dict | list | None:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def pages_source(repo: str) -> tuple[str, str]:
    """Return (branch, path) for the published GitHub Pages source."""
    info = fetch_json(f"https://api.github.com/repos/{repo}/pages")
    if isinstance(info, dict) and info.get("source"):
        source = info["source"]
        branch = source.get("branch") or "main"
        path = source.get("path") or "/"
        return branch, path
    return "main", "/"


def published_fingerprint(url: str) -> dict:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return {
            "status": resp.status,
            "etag": headers.get("etag"),
            "last_modified": headers.get("last-modified"),
            "content_length": headers.get("content-length"),
        }


def clone_published_tree(repo: str, dest: Path) -> dict:
    branch, pages_path = pages_source(repo)
    clone_dir = dest / "repo"
    run(
        [
            "git",
            "clone",
            "--depth",
            "1",
            "--branch",
            branch,
            f"https://github.com/{repo}.git",
            str(clone_dir),
        ]
    )
    sha = run(["git", "rev-parse", "HEAD"], cwd=clone_dir)
    source_root = clone_dir if pages_path in ("/", "") else clone_dir / pages_path.lstrip("/")
    if not source_root.is_dir():
        raise RuntimeError(f"{repo} Pages path {pages_path!r} is missing")
    return {"branch": branch, "pages_path": pages_path, "sha": sha, "source_root": source_root}


def should_skip(path: Path, root: Path) -> bool:
    rel_parts = path.relative_to(root).parts
    return any(part in SKIP_NAMES or part.startswith(".git") for part in rel_parts)


def copy_site_files(source_root: Path, dest: Path) -> int:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    copied = 0
    for dirpath, dirnames, filenames in os.walk(source_root):
        current = Path(dirpath)
        dirnames[:] = [name for name in dirnames if name not in SKIP_NAMES and not name.startswith(".git")]
        rel_dir = current.relative_to(source_root)
        target_dir = dest / rel_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in filenames:
            src = current / name
            if should_skip(src, source_root):
                continue
            shutil.copy2(src, target_dir / name)
            copied += 1
    return copied


def deck_url_map() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for deck in DECKS:
        repo_name = deck["repo"].split("/", 1)[1]
        branded = f"{SITE_ORIGIN}/{deck['slug']}/"
        old_base = f"https://garettkiley.github.io/{repo_name}"
        pairs.extend(
            [
                (old_base + "/", branded),
                (old_base, branded.rstrip("/")),
                (old_base.replace("https://", "http://") + "/", branded),
                (old_base.replace("https://", "http://"), branded.rstrip("/")),
            ]
        )
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return pairs


def rewrite_text(text: str) -> str:
    for old, new in deck_url_map():
        text = text.replace(old, new)
    return text


def rewrite_tree(deck_dir: Path) -> int:
    changed = 0
    for path in deck_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        original = path.read_text(encoding="utf-8")
        updated = rewrite_text(original)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def ensure_meta(html: str, attr: str, key: str, value: str) -> str:
    pattern = re.compile(
        rf'<meta\s+[^>]*{attr}=["\']{re.escape(key)}["\'][^>]*>',
        re.IGNORECASE,
    )
    tag = f'<meta {attr}="{key}" content="{value}">'
    if pattern.search(html):
        return pattern.sub(tag, html, count=1)
    return html.replace("</title>", f"</title>\n{tag}", 1)


def ensure_link(html: str, rel: str, href: str) -> str:
    pattern = re.compile(rf'<link\s+[^>]*rel=["\']{re.escape(rel)}["\'][^>]*>', re.IGNORECASE)
    tag = f'<link rel="{rel}" href="{href}">'
    if pattern.search(html):
        return pattern.sub(tag, html, count=1)
    if "</title>" in html:
        return html.replace("</title>", f"</title>\n{tag}", 1)
    return html.replace("</head>", f"{tag}\n</head>", 1)


def existing_query(html: str, image_name: str) -> str:
    match = re.search(rf"{re.escape(image_name)}\?v=([0-9A-Za-z._-]+)", html)
    return f"?v={match.group(1)}" if match else ""


def ensure_sharing_tags(deck: dict, deck_dir: Path) -> None:
    index = deck_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    branded = f"{SITE_ORIGIN}/{deck['slug']}/"
    og_image_rel = deck["og_image"]
    og_image_path = deck_dir / og_image_rel
    if not og_image_path.exists():
        raise RuntimeError(f"{deck['slug']} is missing share image {og_image_rel}")
    query = existing_query(html, Path(og_image_rel).name) or "?v=7"
    og_image = f"{branded}{og_image_rel}{query}"
    html = rewrite_text(html)
    html = ensure_link(html, "canonical", branded)
    html = ensure_meta(html, "property", "og:type", "website")
    html = ensure_meta(html, "property", "og:url", branded)
    html = ensure_meta(html, "property", "og:title", deck["og_title"])
    html = ensure_meta(html, "property", "og:description", deck["og_description"])
    html = ensure_meta(html, "property", "og:image", og_image)
    html = ensure_meta(html, "property", "og:image:width", "1200")
    html = ensure_meta(html, "property", "og:image:height", "630")
    html = ensure_meta(html, "name", "twitter:card", "summary_large_image")
    html = ensure_meta(html, "name", "twitter:title", deck["og_title"])
    html = ensure_meta(html, "name", "twitter:description", deck["og_description"])
    html = ensure_meta(html, "name", "twitter:image", og_image)
    index.write_text(html, encoding="utf-8")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_sha256(deck_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in deck_dir.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(deck_dir)).encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_sha256(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def assert_tracking_preserved(deck_dir: Path) -> None:
    html = (deck_dir / "index.html").read_text(encoding="utf-8")
    if "ntfy.adminforge.de" in html or "ntfy.sh" in html:
        raise RuntimeError("Old ntfy tracking is present; expected the Google Form collector")
    missing = [marker for marker in TRACKING_MARKERS if marker not in html]
    if missing:
        raise RuntimeError(f"Email gate or encrypted tracking markers missing: {missing}")


def load_manifest() -> dict:
    path = ROOT / ".sync-manifest.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def comparable_records(records: list[dict]) -> list[dict]:
    skip = {"published_etag", "published_last_modified"}
    cleaned = []
    for record in records:
        cleaned.append({key: value for key, value in record.items() if key not in skip})
    return cleaned


def write_manifest(records: list[dict]) -> bool:
    """Write the manifest only when deck records changed. Returns True if written."""
    previous = load_manifest()
    if comparable_records(previous.get("decks", [])) == comparable_records(records):
        return False
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "site": SITE_ORIGIN,
        "decks": records,
    }
    path = ROOT / ".sync-manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return True


def sync_deck(deck: dict, work: Path) -> dict:
    published = published_fingerprint(deck["published"])
    if published["status"] != 200:
        raise RuntimeError(f"{deck['published']} returned {published['status']}")
    cloned = clone_published_tree(deck["repo"], work / deck["slug"])
    dest = ROOT / deck["slug"]
    copied = copy_site_files(cloned["source_root"], dest)
    rewritten = rewrite_tree(dest)
    ensure_sharing_tags(deck, dest)
    leftover = []
    for path in dest.rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8", errors="ignore")
            if GITHUB_HOST_RE.search(text):
                leftover.append(str(path.relative_to(ROOT)))
    if leftover:
        raise RuntimeError(f"GitHub Pages URLs remain in {deck['slug']}: {leftover}")
    assert_tracking_preserved(dest)
    index = dest / "index.html"
    return {
        "slug": deck["slug"],
        "repo": deck["repo"],
        "published": deck["published"],
        "pages_branch": cloned["branch"],
        "pages_path": cloned["pages_path"],
        "source_sha": cloned["sha"],
        "published_etag": published["etag"],
        "published_last_modified": published["last_modified"],
        "files_copied": copied,
        "text_files_rewritten": rewritten,
        "index_sha256": file_sha256(index),
        "tree_sha256": tree_sha256(dest),
        "og_image": f"{SITE_ORIGIN}/{deck['slug']}/{deck['og_image']}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=[deck["slug"] for deck in DECKS], action="append")
    args = parser.parse_args()
    selected = [deck for deck in DECKS if not args.only or deck["slug"] in args.only]
    records = []
    with tempfile.TemporaryDirectory(prefix="proposal-sync-") as tmp:
        work = Path(tmp)
        for deck in selected:
            print(f"Syncing {deck['slug']} from {deck['published']}", flush=True)
            records.append(sync_deck(deck, work))
    if not args.only:
        wrote = write_manifest(records)
    else:
        existing = load_manifest()
        by_slug = {item["slug"]: item for item in existing.get("decks", [])}
        for record in records:
            by_slug[record["slug"]] = record
        wrote = write_manifest([by_slug[deck["slug"]] for deck in DECKS if deck["slug"] in by_slug])
    print(json.dumps({"manifest_updated": wrote, "decks": records}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
