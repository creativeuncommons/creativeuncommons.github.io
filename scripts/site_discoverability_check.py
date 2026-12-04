#!/usr/bin/env python3
"""Deterministic Agent Discoverability, Structured Data & SEO Gatekeeper.

Pure Python standard library enforcement script for CreativeUnCommons Software.
Runs locally and inside `.github/workflows/pages.yml` prior to every Pages deploy.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

CANONICAL_ORIGIN = "https://creativeuncommonssoftware.com"

PUBLIC_ROUTES: Dict[str, Tuple[str, Set[str]]] = {
    "index.html": ("/", {"Organization", "WebSite"}),
    "zerostack/index.html": ("/zerostack/", {"TechArticle", "SoftwareSourceCode"}),
    "apps/index.html": ("/apps/", {"ItemList", "MobileApplication"}),
    "apps/scanhaus/index.html": ("/apps/scanhaus/", {"MobileApplication"}),
    "apps/omnicam/index.html": ("/apps/omnicam/", {"MobileApplication"}),
    "support/index.html": ("/support/", {"ContactPage", "FAQPage"}),
    "privacy/index.html": ("/privacy/", {"WebPage"}),
}

REQUIRED_LLM_TERMS = (
    "ZeroStack",
    "ZeroMCP",
    "HyperGate",
    "ZeroLeak",
    "ZeroLoop",
    "AgentTrace",
    "ZeroGuard",
    "Scanhaus",
    "OmniCam",
    "MIT OR Apache-2.0",
    "HG-SEC-13",
    "ZLK-SEC-15",
    "ZG-SEC-21",
)

LEAK_RE = re.compile(r"/Users/|/home/|C:\\\\Users\\\\")
EXCLUDED_BRAND_RE = re.compile(r"healthspanner|gamestudio|game\s+studio", re.IGNORECASE)


class PageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang: str = ""
        self.in_title = False
        self.title_parts: List[str] = []
        self.meta_name: Dict[str, str] = {}
        self.meta_prop: Dict[str, str] = {}
        self.canonical: str = ""
        self.markdown_alternates: Set[str] = set()
        self.in_ld_json = False
        self.ld_json_blocks: List[str] = []
        self._ld_parts: List[str] = []
        self.headings: List[Tuple[int, str]] = []
        self._cur_heading_level: int = 0
        self._heading_parts: List[str] = []
        self.ids: Set[str] = set()
        self.links: List[Tuple[str, List[str]]] = []
        self._in_a = False
        self._cur_href = ""
        self._cur_a_parts: List[str] = []
        self.imgs: List[Dict[str, str]] = []
        self.assets: List[str] = []

    def handle_starttag(self, tag: str, attrs_list: List[Tuple[str, str | None]]) -> None:
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        t = tag.lower()
        if "id" in attrs and attrs["id"]:
            self.ids.add(attrs["id"])

        if t == "html":
            self.lang = attrs.get("lang", "")
        elif t == "title":
            self.in_title = True
        elif t == "meta":
            if attrs.get("name"):
                self.meta_name[attrs["name"].lower()] = attrs.get("content", "")
            if attrs.get("property"):
                self.meta_prop[attrs["property"].lower()] = attrs.get("content", "")
        elif t == "link":
            rels = {r.lower() for r in attrs.get("rel", "").split()}
            href = attrs.get("href", "")
            if "canonical" in rels:
                self.canonical = href
            if "alternate" in rels and attrs.get("type", "").lower() == "text/markdown":
                self.markdown_alternates.add(href)
            if "stylesheet" in rels or "icon" in rels:
                if href.startswith("/"):
                    self.assets.append(href)
        elif t == "script":
            src = attrs.get("src", "")
            if src.startswith("/"):
                self.assets.append(src)
            if attrs.get("type", "").lower() == "application/ld+json":
                self.in_ld_json = True
                self._ld_parts = []
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._cur_heading_level = int(t[1])
            self._heading_parts = []
        elif t == "a":
            self._in_a = True
            self._cur_href = attrs.get("href", "")
            self._cur_a_parts = [attrs.get("aria-label", "")]
        elif t == "img":
            self.imgs.append(attrs)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "script" and self.in_ld_json:
            self.in_ld_json = False
            self.ld_json_blocks.append("".join(self._ld_parts).strip())
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6") and self._cur_heading_level:
            self.headings.append((self._cur_heading_level, "".join(self._heading_parts).strip()))
            self._cur_heading_level = 0
        elif t == "a" and self._in_a:
            self._in_a = False
            self.links.append((self._cur_href, self._cur_a_parts))

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self.in_ld_json:
            self._ld_parts.append(data)
        if self._cur_heading_level:
            self._heading_parts.append(data)
        if self._in_a:
            self._cur_a_parts.append(data)

    @property
    def title(self) -> str:
        return " ".join("".join(self.title_parts).split())


def collect_schema_types(node: Any, out: Set[str]) -> None:
    if isinstance(node, dict):
        t = node.get("@type")
        if isinstance(t, str):
            out.add(t)
        elif isinstance(t, list):
            for item in t:
                if isinstance(item, str):
                    out.add(item)
        for v in node.values():
            collect_schema_types(v, out)
    elif isinstance(node, list):
        for item in node:
            collect_schema_types(item, out)


def check_site(root: Path, strict: bool = True) -> List[str]:
    errors: List[str] = []

    # 1. Root agent & crawler discovery files
    robots_p = root / "robots.txt"
    if not robots_p.exists():
        errors.append("Missing robots.txt")
    else:
        robots_txt = robots_p.read_text(encoding="utf-8")
        if f"Sitemap: {CANONICAL_ORIGIN}/sitemap.xml" not in robots_txt:
            errors.append("robots.txt missing canonical Sitemap directive")
        if re.search(r"(?mi)^Disallow:\s*/\s*$", robots_txt):
            errors.append("robots.txt blocks root crawling (`Disallow: /`)")
        for bot in ("Googlebot", "Applebot", "OAI-SearchBot", "PerplexityBot", "Claude-SearchBot"):
            if bot not in robots_txt:
                errors.append(f"robots.txt missing explicit entry for {bot}")

    sitemap_p = root / "sitemap.xml"
    expected_locs = {f"{CANONICAL_ORIGIN}{route}" for route, _ in PUBLIC_ROUTES.values()}
    if not sitemap_p.exists():
        errors.append("Missing sitemap.xml")
    else:
        try:
            tree = ET.fromstring(sitemap_p.read_text(encoding="utf-8"))
            ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            locs = {el.text.strip() for el in tree.findall("sm:url/sm:loc", ns) if el.text}
            if locs != expected_locs:
                errors.append(f"sitemap.xml URL mismatch: missing={sorted(expected_locs - locs)}, extra={sorted(locs - expected_locs)}")
        except ET.ParseError as exc:
            errors.append(f"sitemap.xml invalid XML: {exc}")

    for fn in ("llms.txt", "llms-full.txt"):
        lp = root / fn
        if not lp.exists():
            errors.append(f"Missing {fn}")
            continue
        ltxt = lp.read_text(encoding="utf-8")
        if len(ltxt.strip()) < 200:
            errors.append(f"{fn} is unexpectedly short")
        for term in REQUIRED_LLM_TERMS:
            if term not in ltxt:
                errors.append(f"{fn} missing required term: {term}")

    # 2. Scan public text assets for path leaks and excluded brands
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel_str = str(p.relative_to(root))
        if rel_str.startswith(("scripts/", ".git/", ".github/", "_site/")) or p.name == "DESIGN.md":
            continue
        if p.suffix.lower() not in (".html", ".css", ".js", ".xml", ".txt", ".svg"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if LEAK_RE.search(txt):
            errors.append(f"Path leak detected in {rel_str}")
        if EXCLUDED_BRAND_RE.search(txt):
            errors.append(f"Excluded brand reference detected in {rel_str}")

    # 3. Parse all public HTML pages & 404.html
    seen_titles: Dict[str, str] = {}
    seen_descs: Dict[str, str] = {}
    parsed_pages: Dict[str, PageInspector] = {}

    for rel_path, (route, req_types) in PUBLIC_ROUTES.items():
        hp = root / rel_path
        if not hp.exists():
            errors.append(f"Missing HTML route file: {rel_path}")
            continue
        ins = PageInspector()
        ins.feed(hp.read_text(encoding="utf-8"))
        parsed_pages[route] = ins

        if ins.lang != "en":
            errors.append(f"{rel_path}: <html lang> must be 'en', got {ins.lang!r}")
        if not (15 <= len(ins.title) <= 90):
            errors.append(f"{rel_path}: <title> length {len(ins.title)} outside 15..90 chars ({ins.title!r})")
        if ins.title in seen_titles:
            errors.append(f"{rel_path}: duplicate <title> matching {seen_titles[ins.title]}")
        seen_titles[ins.title] = rel_path

        desc = ins.meta_name.get("description", "").strip()
        if not (50 <= len(desc) <= 185):
            errors.append(f"{rel_path}: meta description length {len(desc)} outside 50..185 chars")
        if desc in seen_descs:
            errors.append(f"{rel_path}: duplicate meta description matching {seen_descs[desc]}")
        seen_descs[desc] = rel_path

        expected_canonical = f"{CANONICAL_ORIGIN}{route}"
        if ins.canonical != expected_canonical:
            errors.append(f"{rel_path}: canonical {ins.canonical!r} != {expected_canonical!r}")

        if "/llms.txt" not in ins.markdown_alternates or "/llms-full.txt" not in ins.markdown_alternates:
            errors.append(f"{rel_path}: missing <link rel='alternate' type='text/markdown'> for /llms.txt and /llms-full.txt")

        for og_key in ("og:site_name", "og:type", "og:title", "og:description", "og:url"):
            if not ins.meta_prop.get(og_key):
                errors.append(f"{rel_path}: missing Open Graph tag '{og_key}'")
        if ins.meta_prop.get("og:url") != expected_canonical:
            errors.append(f"{rel_path}: og:url must match canonical {expected_canonical}")
        for tw_key in ("twitter:card", "twitter:title", "twitter:description"):
            if not ins.meta_name.get(tw_key):
                errors.append(f"{rel_path}: missing Twitter tag '{tw_key}'")

        # JSON-LD verification
        if not ins.ld_json_blocks:
            errors.append(f"{rel_path}: missing <script type='application/ld+json'>")
        else:
            found_types: Set[str] = set()
            for idx, blk in enumerate(ins.ld_json_blocks):
                try:
                    data = json.loads(blk)
                except json.JSONDecodeError as exc:
                    errors.append(f"{rel_path}: invalid JSON-LD block #{idx+1}: {exc}")
                    continue
                if data.get("@context") != "https://schema.org":
                    errors.append(f"{rel_path}: JSON-LD @context must be https://schema.org")
                collect_schema_types(data, found_types)
            missing_types = req_types - found_types
            if missing_types:
                errors.append(f"{rel_path}: JSON-LD missing Schema.org @type(s): {sorted(missing_types)}")
            if route == "/zerostack/":
                raw_ld = "\n".join(ins.ld_json_blocks)
                for pkg in ("ZeroStack", "ZeroMCP", "HyperGate", "ZeroLeak", "ZeroLoop", "AgentTrace", "ZeroGuard"):
                    if f'"name": "{pkg}"' not in raw_ld:
                        errors.append(f"{rel_path}: JSON-LD missing SoftwareSourceCode entry for {pkg}")

        # Semantic heading outline
        h1_count = sum(1 for lvl, _ in ins.headings if lvl == 1)
        if h1_count != 1:
            errors.append(f"{rel_path}: expected 1 <h1>, found {h1_count}")
        prev = 0
        for lvl, _ in ins.headings:
            if prev and lvl > prev + 1:
                errors.append(f"{rel_path}: skipped heading level h{prev} -> h{lvl}")
            prev = lvl

        for img in ins.imgs:
            if "alt" not in img:
                errors.append(f"{rel_path}: <img> missing alt attribute")

    # 4. Internal link, asset & fragment integrity across all pages (including 404.html)
    p404 = root / "404.html"
    if not p404.exists():
        errors.append("Missing 404.html")
    else:
        ins404 = PageInspector()
        ins404.feed(p404.read_text(encoding="utf-8"))
        if ins404.meta_name.get("robots", "").lower() != "noindex, follow":
            errors.append("404.html must declare <meta name='robots' content='noindex, follow'>")
        parsed_pages["/404.html"] = ins404

    for route, ins in parsed_pages.items():
        for asset in ins.assets:
            if not (root / asset.lstrip("/")).exists():
                errors.append(f"{route}: missing referenced static asset {asset}")
        for href, text_parts in ins.links:
            if not " ".join(text_parts).strip():
                errors.append(f"{route}: link {href!r} has empty accessible name")
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            if href.startswith("#"):
                if href[1:] not in ins.ids:
                    errors.append(f"{route}: broken same-page fragment {href}")
                continue
            path_part, _, frag = href.partition("#")
            norm = path_part if path_part.endswith("/") else f"{path_part}/"
            if norm not in parsed_pages:
                errors.append(f"{route}: broken internal link {href!r}")
            elif frag and frag not in parsed_pages[norm].ids:
                errors.append(f"{route}: broken cross-page fragment {href!r}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate CreativeUnCommons Software agent discoverability & SEO rules.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent), help="Site root directory")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any violation")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    errors = check_site(root, strict=args.strict)

    print("=================================================================")
    print("  CREATIVEUNCOMMONS AGENT DISCOVERABILITY & SEO GATE")
    print("=================================================================")
    print(f"  Root:    {root}")
    print(f"  Routes:  {len(PUBLIC_ROUTES)} public pages + 404.html + llms.txt + llms-full.txt + sitemap.xml + robots.txt")
    if errors:
        print(f"  Verdict: FAIL ({len(errors)} violation(s))")
        for err in errors:
            print(f"    - {err}")
        return 1 if args.strict else 0

    print("  Verdict: PASS (0 violations — crawler, JSON-LD, canonical, OG, llms.txt & link integrity verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
